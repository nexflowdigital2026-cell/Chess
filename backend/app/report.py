"""Player report: Overview, Blunders, Clock, Tactics, Conversion, Openings."""
import sqlite3
from collections import Counter, defaultdict

import chess

ERR = ("mistake", "blunder")


def _games(conn: sqlite3.Connection, user_id: int, time_class: str | None, limit: int) -> list[dict]:
    params: list = [user_id]
    where = ""
    if time_class:
        where = " AND time_class=?"
        params.append(time_class)
    return [dict(r) for r in conn.execute(
        f"SELECT * FROM games WHERE user_id=? AND analysis_status='done'{where} ORDER BY played_at DESC LIMIT ?",
        params + [limit])]


def _avg(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def build(conn: sqlite3.Connection, user_id: int, time_class: str | None = None, limit: int = 100) -> dict:
    games = _games(conn, user_id, time_class, limit)
    if not games:
        return {"games": 0}
    ids = [g["id"] for g in games]
    gmap = {g["id"]: g for g in games}
    q = f"SELECT * FROM moves WHERE game_id IN ({','.join('?' * len(ids))}) ORDER BY game_id, ply"
    all_moves = [dict(r) for r in conn.execute(q, ids)]
    by_game: dict[int, list[dict]] = defaultdict(list)
    for m in all_moves:
        by_game[m["game_id"]].append(m)
    mine = [m for m in all_moves if m["color"] == gmap[m["game_id"]]["user_color"]]

    return {
        "games": len(games),
        "overview": _overview(games, mine),
        "blunders": _blunders(games, mine, by_game),
        "clock": _clock(games, mine, gmap),
        "tactics": _tactics(conn, user_id, mine),
        "conversion": _conversion(games, by_game),
        "openings": _openings(games, by_game),
    }


def _user_acc(g: dict) -> float | None:
    return g["accuracy_white"] if g["user_color"] == "white" else g["accuracy_black"]


def _overview(games: list[dict], mine: list[dict]) -> dict:
    res = Counter(g["user_result"] for g in games)
    phases = {}
    for ph in ("opening", "middlegame", "endgame"):
        ms = [m for m in mine if m["phase"] == ph]
        phases[ph] = {"accuracy": _avg(m["accuracy"] for m in ms), "moves": len(ms),
                      "errors_per_100": round(100 * sum(m["grade"] in ERR for m in ms) / len(ms), 1) if ms else None}
    grades = Counter(m["grade"] for m in mine)
    n = len(games)
    trend = [{"game_id": g["id"], "date": g["played_at"], "accuracy": _user_acc(g),
              "rating": g["white_elo"] if g["user_color"] == "white" else g["black_elo"],
              "result": g["user_result"]} for g in reversed(games)]
    return {
        "wins": res.get("win", 0), "draws": res.get("draw", 0), "losses": res.get("loss", 0),
        "accuracy": _avg(_user_acc(g) for g in games),
        "phases": phases,
        "grades_per_game": {k: round(v / n, 2) for k, v in grades.items()},
        "trend": trend,
    }


def _blunders(games: list[dict], mine: list[dict], by_game: dict) -> dict:
    heat = [0] * 64
    lost_piece = [0] * 64
    pieces = Counter()
    for m in mine:
        if m["grade"] not in ERR:
            continue
        nxt = next((x for x in by_game[m["game_id"]] if x["ply"] == m["ply"] + 1), None)
        if nxt and nxt["best_uci"]:
            # Το τετράγωνο όπου χτυπάει η «τιμωρία»: εκεί δεν είδες την απειλή
            try:
                mv = chess.Move.from_uci(nxt["best_uci"])
                heat[mv.to_square] += 1
            except ValueError:
                pass
        try:
            mv = chess.Move.from_uci(m["uci"])
            lost_piece[mv.to_square] += 1
        except ValueError:
            pass
        p = m["san"][0] if m["san"][0] in "KQRBN" else "P"
        if m["san"].startswith("O-O"):
            p = "K"
        pieces[p] += 1
    n = len(games)
    return {
        "blunders_per_game": round(sum(m["grade"] == "blunder" for m in mine) / n, 2),
        "mistakes_per_game": round(sum(m["grade"] == "mistake" for m in mine) / n, 2),
        "misses_per_game": round(sum(bool(m["miss"]) for m in mine) / n, 2),
        "heatmap": heat,             # δείκτης = τετράγωνο python-chess (a1=0 ... h8=63)
        "moved_from_heatmap": lost_piece,
        "by_piece": dict(pieces),
        "worst": sorted(
            [{"game_id": m["game_id"], "ply": m["ply"], "san": m["san"], "loss": m["win_loss"], "best": m["best_san"]}
             for m in mine if m["grade"] == "blunder"], key=lambda x: -(x["loss"] or 0))[:10],
    }


CLOCK_BUCKETS = [(">50%", 0.5, 9), ("25–50%", 0.25, 0.5), ("10–25%", 0.10, 0.25), ("<10%", 0, 0.10)]
SPENT_BUCKETS = [("<2s", 0, 2), ("2–10s", 2, 10), ("10–30s", 10, 30), (">30s", 30, 1e9)]


def _bucket_stats(ms: list[dict]) -> dict:
    return {"moves": len(ms), "accuracy": _avg(m["accuracy"] for m in ms),
            "errors_per_100": round(100 * sum(m["grade"] in ERR for m in ms) / len(ms), 1) if ms else None}


def _clock(games: list[dict], mine: list[dict], gmap: dict) -> dict:
    with_clock = [m for m in mine if m["clock"] is not None and gmap[m["game_id"]]["initial_seconds"]]
    if not with_clock:
        return {"available": False}
    remaining = []
    for label, lo, hi in CLOCK_BUCKETS:
        ms = [m for m in with_clock if lo <= m["clock"] / gmap[m["game_id"]]["initial_seconds"] < hi]
        remaining.append({"bucket": label, **_bucket_stats(ms)})
    spent = []
    for label, lo, hi in SPENT_BUCKETS:
        ms = [m for m in with_clock if m["time_spent"] is not None and lo <= m["time_spent"] < hi]
        spent.append({"bucket": label, **_bucket_stats(ms)})
    timeouts = sum(1 for g in games if (g["termination"] or "").lower().find("time") >= 0 and g["user_result"] == "loss")
    low = [m for m in with_clock if m["clock"] < 30]
    return {
        "available": True,
        "by_remaining": remaining,
        "by_time_spent": spent,
        "timeout_losses": timeouts,
        "under_30s": _bucket_stats(low),
        "avg_time_per_move": _avg(m["time_spent"] for m in with_clock),
    }


def _tactics(conn: sqlite3.Connection, user_id: int, mine: list[dict]) -> dict:
    errs = Counter(m["tactic"] for m in mine if (m["grade"] in ERR or m["miss"]) and m["tactic"])
    missed = Counter(m["tactic"] for m in mine if m["miss"] and m["tactic"])
    # Επιδόσεις στα puzzles του Lichess ανά θέμα
    perf: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for themes, correct in conn.execute(
            "SELECT p.themes, a.correct FROM attempts a JOIN puzzles p ON p.id = a.ref "
            "WHERE a.user_id=? AND a.kind IN ('puzzle','daily','woodpecker') AND p.source='lichess'", (user_id,)):
        for t in themes.split():
            perf[t][0] += 1
            perf[t][1] += correct or 0
    puzzle_perf = sorted(
        [{"theme": t, "attempts": a, "success": round(100 * c / a)} for t, (a, c) in perf.items() if a >= 3],
        key=lambda x: x["success"])
    return {"in_your_errors": dict(errs.most_common()), "missed_chances": dict(missed.most_common()),
            "puzzle_themes": puzzle_perf[:15]}


def _conversion(games: list[dict], by_game: dict) -> dict:
    winning, won, losing, saved = 0, 0, 0, 0
    failed = []
    for g in games:
        ms = [m for m in by_game[g["id"]] if m["color"] == g["user_color"]]
        if not ms:
            continue
        best = max(m["win_before"] or 0 for m in ms)
        worst = min(m["win_before"] if m["win_before"] is not None else 100 for m in ms)
        if best >= 80:
            winning += 1
            if g["user_result"] == "win":
                won += 1
            else:
                first = next(m for m in ms if (m["win_before"] or 0) >= 80)
                failed.append({"game_id": g["id"], "ply": first["ply"], "result": g["user_result"],
                               "date": g["played_at"]})
        if worst <= 20:
            losing += 1
            if g["user_result"] in ("win", "draw"):
                saved += 1
    return {
        "winning_games": winning, "converted": won,
        "conversion_rate": round(100 * won / winning) if winning else None,
        "losing_games": losing, "saved": saved,
        "save_rate": round(100 * saved / losing) if losing else None,
        "failed": failed[:20],
    }


def _family(name: str | None) -> str:
    if not name:
        return "?"
    return name.split(":")[0].strip()


def _openings(games: list[dict], by_game: dict) -> dict:
    stats: dict[tuple, dict] = {}
    for g in games:
        key = (_family(g["opening"]), g["user_color"])
        s = stats.setdefault(key, {"opening": key[0], "color": key[1], "games": 0, "points": 0.0, "acc": [],
                                   "exit": [], "you_left": 0, "eco": g["eco"]})
        s["games"] += 1
        s["points"] += {"win": 1, "draw": 0.5}.get(g["user_result"], 0)
        s["acc"].append(_user_acc(g))
        ms = by_game[g["id"]]
        exit_m = next((m for m in ms if m["grade"] != "book"), None)
        if exit_m:
            s["exit"].append((exit_m["ply"] + 1) // 2)
            if exit_m["color"] == g["user_color"]:
                s["you_left"] += 1
    out = []
    for s in stats.values():
        out.append({"opening": s["opening"], "color": s["color"], "eco": s["eco"], "games": s["games"],
                    "score": round(100 * s["points"] / s["games"]), "accuracy": _avg(s["acc"]),
                    "book_exit_move": _avg(s["exit"]),
                    "you_left_book_pct": round(100 * s["you_left"] / s["games"]) if s["games"] else None})
    out.sort(key=lambda x: -x["games"])
    return {"list": out[:30]}


def weaknesses(rep: dict) -> list[str]:
    """Τα χειρότερα κεφάλαια, για το ημερήσιο πλάνο και τον coach."""
    if not rep.get("games"):
        return []
    w = []
    ov = rep["overview"]["phases"]
    accs = {k: v["accuracy"] for k, v in ov.items() if v["accuracy"] is not None and v["moves"] >= 20}
    if accs:
        w.append(f"phase:{min(accs, key=accs.get)}")
    if rep["blunders"]["blunders_per_game"] >= 0.8:
        w.append("blunders")
    conv = rep["conversion"]["conversion_rate"]
    if conv is not None and conv < 75:
        w.append("conversion")
    clk = rep["clock"]
    if clk.get("available"):
        low = clk["under_30s"]
        if low["errors_per_100"] and low["errors_per_100"] > 15:
            w.append("clock")
    tac = rep["tactics"]["in_your_errors"]
    tac = {k: v for k, v in tac.items() if k != "positional"}
    if tac:
        w.append(f"tactic:{max(tac, key=tac.get)}")
    return w
