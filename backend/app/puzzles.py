"""Puzzles: βάση του Lichess (CC0), puzzles από τα λάθη σου, rating με Glicko-2, Woodpecker."""
import csv
import hashlib
import io
import json
import logging
import sqlite3
from datetime import date

import chess

from . import config, glicko2, srs
from .analysis import white_win
from .engine import Engine, cached_eval

log = logging.getLogger(__name__)

PUZZLE_DB_URL = "https://database.lichess.org/lichess_db_puzzle.csv.zst"


# ---------------------------------------------------------------- εισαγωγή

def _rows_from_stream(stream) -> csv.DictReader:
    return csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8", newline=""))


def import_lichess(conn: sqlite3.Connection, source: str, limit: int = 500_000, min_popularity: int = 80,
                   min_plays: int = 300) -> int:
    """Φορτώνει υποσύνολο της βάσης puzzles. `source`: τοπικό .csv / .csv.zst ή URL."""
    import zstandard

    def opened():
        if source.startswith("http"):
            import httpx

            client = httpx.Client(timeout=None, follow_redirects=True, headers={"User-Agent": config.HTTP_USER_AGENT})
            r = client.send(client.build_request("GET", source), stream=True)
            r.raise_for_status()

            class _Raw(io.RawIOBase):
                def __init__(self):
                    self.client, self.resp = client, r  # κρατάμε ανοιχτή τη σύνδεση
                    self.it = r.iter_raw(1 << 16)
                    self.buf = b""

                def readable(self):
                    return True

                def readinto(self, b):
                    while not self.buf:
                        try:
                            self.buf = next(self.it)
                        except StopIteration:
                            return 0
                    n = min(len(b), len(self.buf))
                    b[:n] = self.buf[:n]
                    self.buf = self.buf[n:]
                    return n

            raw = io.BufferedReader(_Raw())
        else:
            raw = open(source, "rb")
        if source.endswith(".zst"):
            return zstandard.ZstdDecompressor().stream_reader(raw)
        return raw

    n = 0
    batch = []
    stream = opened()
    reader = _rows_from_stream(stream)
    for row in reader:
        try:
            if int(row["Popularity"]) < min_popularity or int(row["NbPlays"]) < min_plays:
                continue
        except (KeyError, ValueError):
            continue
        moves = row["Moves"].split()
        if len(moves) < 2:
            continue
        batch.append((row["PuzzleId"], row["FEN"], moves[0], " ".join(moves[1:]), int(row["Rating"]),
                      int(row["RatingDeviation"]), int(row["Popularity"]), int(row["NbPlays"]), row["Themes"],
                      row.get("OpeningTags", "") or ""))
        if len(batch) >= 5000:
            n += _flush(conn, batch)
            batch = []
            log.info("puzzles imported: %d", n)
        if n + len(batch) >= limit:
            break
    n += _flush(conn, batch)
    try:
        stream.close()
    except Exception:  # noqa: BLE001
        pass
    return n


def _flush(conn: sqlite3.Connection, batch: list) -> int:
    if not batch:
        return 0
    conn.execute("BEGIN IMMEDIATE")
    conn.executemany(
        "INSERT OR IGNORE INTO puzzles(id, fen, setup_uci, solution, rating, rating_dev, popularity, plays, themes,"
        " opening_tags, source) VALUES(?,?,?,?,?,?,?,?,?,?,'lichess')", batch)
    conn.execute("COMMIT")
    return len(batch)


# ---------------------------------------------------------------- από τις παρτίδες σου

def create_game_puzzles(conn: sqlite3.Connection, engine: Engine, game_id: int, nodes: int = 200_000) -> int:
    """Κάθε Blunder/Mistake γίνεται «βρες την καλύτερη», κάθε Miss «τιμώρησε το λάθος»."""
    g = conn.execute("SELECT user_id, user_color FROM games WHERE id=?", (game_id,)).fetchone()
    if not g:
        return 0
    rows = conn.execute(
        "SELECT * FROM moves WHERE game_id=? AND color=? AND (grade IN ('mistake','blunder') OR miss=1) "
        "AND best_uci IS NOT NULL", (game_id, g["user_color"])).fetchall()
    n = 0
    for m in rows:
        board = chess.Board(m["fen_before"])
        threat = None
        if not board.is_check():
            nb = board.copy(stack=False)
            nb.push(chess.Move.null())
            if nb.is_valid():
                try:
                    ev = cached_eval(conn, engine, nb, nodes)
                    threat = ev.best
                except Exception:  # noqa: BLE001
                    log.warning("threat analysis failed", exc_info=True)
        source = "miss" if m["miss"] else "blunder"
        # Εκτίμηση δυσκολίας από το πόσο κρυφή ήταν η κίνηση
        rating = 1300 + (300 if m["tactic"] not in (None, "hanging", "positional") else 0) + \
            (200 if m["grade"] == "mistake" else 0)
        pid = f"g{game_id}_{m['ply']}"
        cur = conn.execute(
            "INSERT OR REPLACE INTO puzzles(id, fen, setup_uci, solution, rating, themes, source, user_id, game_id,"
            " ply, threat_uci, played_uci) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, m["fen_before"], None, m["best_uci"], rating, m["tactic"] or "", source, g["user_id"], game_id,
             m["ply"], threat, m["uci"]))
        n += cur.rowcount
        srs.ensure_card(conn, g["user_id"], "blunder", pid, m["fen_before"], m["best_uci"])
    return n


# ---------------------------------------------------------------- σερβίρισμα

def serialize(p: dict | sqlite3.Row) -> dict:
    p = dict(p)
    return {
        "id": p["id"], "fen": p["fen"], "setup": p["setup_uci"], "solution": p["solution"].split(),
        "rating": p["rating"], "themes": [t for t in (p["themes"] or "").split() if t],
        "opening": (p.get("opening_tags") or "").replace("_", " "), "source": p["source"],
        "game_id": p.get("game_id"), "ply": p.get("ply"), "threat": p.get("threat_uci"),
        "played": p.get("played_uci"),
    }


def get_rating(conn: sqlite3.Connection, user_id: int, kind: str = "puzzle") -> dict:
    r = conn.execute("SELECT rating, rd, vol FROM ratings WHERE user_id=? AND kind=?", (user_id, kind)).fetchone()
    if r:
        return dict(r)
    return {"rating": 1500.0, "rd": 350.0, "vol": 0.06}


def next_puzzle(conn: sqlite3.Connection, user_id: int, theme: str | None = None,
                rating: int | None = None) -> dict | None:
    target = rating or int(get_rating(conn, user_id)["rating"])
    for width in (100, 250, 500, 2000):
        params: list = [target - width, target + width, user_id]
        where = ""
        if theme:
            where = " AND (' ' || themes || ' ') LIKE ?"
            params.append(f"% {theme} %")
        r = conn.execute(
            "SELECT * FROM puzzles WHERE source='lichess' AND rating BETWEEN ? AND ? AND id NOT IN "
            "(SELECT ref FROM attempts WHERE user_id=? AND kind IN ('puzzle','daily','woodpecker'))"
            f"{where} ORDER BY RANDOM() LIMIT 1", params).fetchone()
        if r:
            return serialize(r)
    return None


def daily_puzzle(conn: sqlite3.Connection, user_id: int) -> dict | None:
    today = date.today().isoformat()
    target = int(get_rating(conn, user_id)["rating"])
    lo, hi = target - 50, target + 250
    cnt = conn.execute("SELECT COUNT(*) FROM puzzles WHERE source='lichess' AND rating BETWEEN ? AND ? "
                       "AND popularity >= 90", (lo, hi)).fetchone()[0]
    if not cnt:
        return next_puzzle(conn, user_id)
    h = int(hashlib.sha1(f"{today}:{user_id}".encode()).hexdigest(), 16) % cnt
    r = conn.execute("SELECT * FROM puzzles WHERE source='lichess' AND rating BETWEEN ? AND ? AND popularity >= 90 "
                     "ORDER BY id LIMIT 1 OFFSET ?", (lo, hi, h)).fetchone()
    out = serialize(r)
    out["solved_today"] = bool(conn.execute(
        "SELECT 1 FROM attempts WHERE user_id=? AND kind='daily' AND date(created_at)=date('now') AND correct=1",
        (user_id,)).fetchone())
    return out


def streak(conn: sqlite3.Connection, user_id: int) -> int:
    days = [r[0] for r in conn.execute(
        "SELECT DISTINCT date(created_at) d FROM attempts WHERE user_id=? AND kind='daily' AND correct=1 "
        "ORDER BY d DESC", (user_id,))]
    if not days:
        return 0
    from datetime import date as _d, timedelta

    cur = _d.today()
    if days[0] != cur.isoformat():
        cur -= timedelta(days=1)
    n = 0
    for d in days:
        if d == cur.isoformat():
            n += 1
            cur -= timedelta(days=1)
        else:
            break
    return n


def check_move(conn: sqlite3.Connection, puzzle: dict, fen: str, uci: str, index: int) -> dict:
    """Ελέγχει μια κίνηση του λύτη. Δέχεται κάθε ματ, και στα δικά σου puzzles κάθε σχεδόν ίση κίνηση."""
    board = chess.Board(fen)
    try:
        move = board.parse_uci(uci)
    except ValueError:
        return {"correct": False}
    sol = puzzle["solution"].split()
    expected = sol[index] if index < len(sol) else None
    if uci == expected:
        return {"correct": True, "done": index + 1 >= len(sol), "reply": sol[index + 1] if index + 1 < len(sol) else None}
    b2 = board.copy(stack=False)
    b2.push(move)
    if b2.is_checkmate():
        return {"correct": True, "done": True, "reply": None}
    if puzzle["source"] in ("blunder", "miss") and expected:
        from .engine import api_engine

        eng = api_engine()
        ev_best = cached_eval(conn, eng, board, config.QUICK_NODES)
        ev_alt = cached_eval(conn, eng, b2, config.QUICK_NODES)
        wb, wa = white_win(ev_best.cp, ev_best.mate), white_win(ev_alt.cp, ev_alt.mate)
        if board.turn == chess.BLACK:
            wb, wa = 100 - wb, 100 - wa
        if wb - wa <= 3:
            return {"correct": True, "done": True, "reply": None, "alternative": True}
    return {"correct": False, "expected": expected}


def record_attempt(conn: sqlite3.Connection, user_id: int, puzzle: dict, correct: bool, time_ms: int | None,
                   mode: str) -> dict:
    first = not conn.execute("SELECT 1 FROM attempts WHERE user_id=? AND ref=? AND kind IN ('puzzle','daily','woodpecker')",
                             (user_id, puzzle["id"])).fetchone()
    conn.execute("INSERT INTO attempts(user_id, kind, ref, correct, time_ms) VALUES(?,?,?,?,?)",
                 (user_id, mode, puzzle["id"], int(correct), time_ms))
    out = {"rating_change": 0}
    if puzzle["source"] == "lichess" and first and mode in ("puzzle", "daily"):
        r = get_rating(conn, user_id)
        nr, nrd, nvol = glicko2.update(r["rating"], r["rd"], r["vol"], puzzle["rating"],
                                       puzzle.get("rating_dev") or 80, 1.0 if correct else 0.0)
        conn.execute(
            "INSERT INTO ratings(user_id, kind, rating, rd, vol, updated_at) VALUES(?,?,?,?,?,datetime('now')) "
            "ON CONFLICT(user_id, kind) DO UPDATE SET rating=excluded.rating, rd=excluded.rd, vol=excluded.vol, "
            "updated_at=excluded.updated_at", (user_id, "puzzle", nr, nrd, nvol))
        conn.execute("INSERT INTO rating_history(user_id, kind, rating) VALUES(?,?,?)", (user_id, "puzzle", nr))
        out = {"rating_change": round(nr - r["rating"]), "rating": round(nr)}
    if puzzle["source"] in ("blunder", "miss"):
        card = conn.execute("SELECT id FROM review_cards WHERE user_id=? AND kind='blunder' AND ref=?",
                            (user_id, puzzle["id"])).fetchone()
        if card and mode == "blunder":
            srs.review(conn, card[0], user_id, correct, time_ms)
    return out


def themes(conn: sqlite3.Connection) -> list[dict]:
    cached = conn.execute("SELECT value FROM settings WHERE key='puzzle_themes'").fetchone()
    if cached:
        return json.loads(cached[0])
    counts: dict[str, int] = {}
    for (t,) in conn.execute("SELECT themes FROM puzzles WHERE source='lichess' AND rowid % 20 = 0"):
        for x in t.split():
            counts[x] = counts.get(x, 0) + 1
    out = [{"theme": k, "count": v * 20} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
    if out:
        conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('puzzle_themes', ?)", (json.dumps(out),))
    return out


# ---------------------------------------------------------------- Woodpecker

def create_woodpecker(conn: sqlite3.Connection, user_id: int, name: str, size: int, lo: int, hi: int,
                      theme: str | None = None) -> int:
    params: list = [lo, hi]
    where = ""
    if theme:
        where = " AND (' ' || themes || ' ') LIKE ?"
        params.append(f"% {theme} %")
    ids = [r[0] for r in conn.execute(
        f"SELECT id FROM puzzles WHERE source='lichess' AND rating BETWEEN ? AND ?{where} ORDER BY RANDOM() LIMIT ?",
        params + [size])]
    if not ids:
        raise ValueError("no_puzzles")
    cur = conn.execute("INSERT INTO woodpecker_sets(user_id, name, puzzle_ids) VALUES(?,?,?)",
                       (user_id, name, json.dumps(ids)))
    return cur.lastrowid
