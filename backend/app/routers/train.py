"""Train: opening trainer, επαναλήψεις, puzzles, Woodpecker."""
import json
import sqlite3

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import explain, jobs, llm, openings, puzzles, srs
from ..auth import current_user
from ..db import all_, get_db, one, scalar

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- ανοίγματα

@router.get("/opening-names")
def opening_names(q: str = "", user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if not q.strip():
        return all_(conn, "SELECT id, eco, name, pgn, ply FROM opening_names WHERE ply<=4 ORDER BY eco LIMIT 60")
    return all_(conn, "SELECT id, eco, name, pgn, ply FROM opening_names WHERE name LIKE ? OR eco LIKE ? "
                      "ORDER BY ply, name LIMIT 60", (f"%{q}%", f"{q}%"))


@router.get("/openings")
def list_openings(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    items = all_(conn, "SELECT o.*, (SELECT COUNT(*) FROM opening_nodes n WHERE n.opening_id=o.id) nodes, "
                       "EXISTS(SELECT 1 FROM user_openings uo WHERE uo.opening_id=o.id AND uo.user_id=?) mine "
                       "FROM openings o ORDER BY mine DESC, o.name", (user["id"],))
    for o in items:
        if o["mine"]:
            o["due"] = len(srs.due_cards(conn, user["id"], "opening", 500, o["id"]))
            o["learned"] = scalar(conn, "SELECT COUNT(*) FROM review_cards c JOIN opening_nodes n ON n.id=CAST(c.ref AS INTEGER) "
                                        "WHERE c.user_id=? AND c.kind='opening' AND c.reps>0 AND n.opening_id=?",
                                  (user["id"], o["id"]))
            o["cards"] = scalar(conn, "SELECT COUNT(*) FROM opening_nodes WHERE opening_id=? AND is_user_move=1", (o["id"],))
    return items


class OpeningCreate(BaseModel):
    name: str | None = None
    color: str                         # white / black
    opening_name_id: int | None = None  # από τη λίστα ονομάτων
    moves: str | None = None           # ή δικές σου κινήσεις (SAN/PGN)
    pgn: str | None = None             # ή ολόκληρο PGN με παραλλαγές
    study_url: str | None = None       # ή Lichess study
    mode: str = "explorer"             # explorer / engine
    max_ply: int | None = None


def _parse_moves(text: str) -> list[str]:
    import io

    import chess.pgn

    g = chess.pgn.read_game(io.StringIO(text))
    if g is None:
        raise ValueError("invalid_moves")
    return [m.uci() for m in g.mainline_moves()]


@router.post("/openings")
def create_opening(body: OpeningCreate, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if body.color not in ("white", "black"):
        raise HTTPException(400, "bad_color")
    color = chess.WHITE if body.color == "white" else chess.BLACK
    if body.pgn or body.study_url:
        text = body.pgn or ""
        if body.study_url:
            try:
                text = openings.fetch_study(body.study_url)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(400, "study_fetch_failed") from e
        cur = conn.execute("INSERT INTO openings(name, color, source, status, created_by) VALUES(?,?,?,?,?)",
                           (body.name or "Repertoire", body.color, "study" if body.study_url else "pgn", "ready",
                            user["id"]))
        oid = cur.lastrowid
        n = openings.import_pgn_tree(conn, oid, text, color)
        if not n:
            conn.execute("DELETE FROM openings WHERE id=?", (oid,))
            raise HTTPException(400, "invalid_pgn")
        conn.execute("INSERT OR IGNORE INTO user_openings(user_id, opening_id) VALUES(?,?)", (user["id"], oid))
        openings.create_cards(conn, user["id"], oid)
        return {"id": oid, "nodes": n}
    eco, name, start = None, body.name, []
    if body.opening_name_id:
        on = one(conn, "SELECT * FROM opening_names WHERE id=?", (body.opening_name_id,))
        if not on:
            raise HTTPException(404, "opening_not_found")
        eco, name, start = on["eco"], name or on["name"], on["uci"].split()
    elif body.moves:
        try:
            start = _parse_moves(body.moves)
        except ValueError as e:
            raise HTTPException(400, "invalid_moves") from e
    cur = conn.execute(
        "INSERT INTO openings(name, eco, color, source, status, start_uci, created_by) VALUES(?,?,?,?,?,?,?)",
        (name or "Repertoire", eco, body.color, body.mode, "queued", " ".join(start), user["id"]))
    oid = cur.lastrowid
    conn.execute("INSERT OR IGNORE INTO user_openings(user_id, opening_id) VALUES(?,?)", (user["id"], oid))
    jid = jobs.enqueue(conn, "build_opening", {"opening_id": oid, "mode": body.mode, "max_ply": body.max_ply},
                       user["id"])
    return {"id": oid, "job_id": jid}


@router.get("/openings/{oid}")
def get_opening(oid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    o = one(conn, "SELECT * FROM openings WHERE id=?", (oid,))
    if not o:
        raise HTTPException(404, "not_found")
    o["nodes"] = openings.tree(conn, oid)
    o["mine"] = bool(one(conn, "SELECT 1 x FROM user_openings WHERE user_id=? AND opening_id=?", (user["id"], oid)))
    cards = all_(conn, "SELECT c.ref, c.reps, c.due, c.lapses FROM review_cards c JOIN opening_nodes n "
                       "ON n.id=CAST(c.ref AS INTEGER) WHERE c.user_id=? AND c.kind='opening' AND n.opening_id=?",
                 (user["id"], oid))
    o["cards"] = {c["ref"]: c for c in cards}
    o["deviations"] = all_(conn, "SELECT d.*, g.white, g.black, g.played_at FROM repertoire_deviations d "
                                 "JOIN games g ON g.id=d.game_id WHERE d.user_id=? AND d.opening_id=? "
                                 "ORDER BY d.id DESC LIMIT 20", (user["id"], oid))
    o["job"] = one(conn, "SELECT id, status, progress, message FROM jobs WHERE kind='build_opening' AND payload LIKE ? "
                         "ORDER BY id DESC LIMIT 1", (f'%"opening_id": {oid}}}%',))
    return o


@router.post("/openings/{oid}/subscribe")
def subscribe(oid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("INSERT OR IGNORE INTO user_openings(user_id, opening_id) VALUES(?,?)", (user["id"], oid))
    return {"cards": openings.create_cards(conn, user["id"], oid)}


@router.delete("/openings/{oid}/subscribe")
def unsubscribe(oid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM user_openings WHERE user_id=? AND opening_id=?", (user["id"], oid))
    conn.execute("DELETE FROM review_cards WHERE user_id=? AND kind='opening' AND CAST(ref AS INTEGER) IN "
                 "(SELECT id FROM opening_nodes WHERE opening_id=?)", (user["id"], oid))
    return {"ok": True}


@router.delete("/openings/{oid}")
def delete_opening(oid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    o = one(conn, "SELECT * FROM openings WHERE id=?", (oid,))
    if not o:
        raise HTTPException(404, "not_found")
    if o["created_by"] != user["id"] and not user["is_admin"]:
        raise HTTPException(403, "forbidden")
    conn.execute("DELETE FROM review_cards WHERE kind='opening' AND CAST(ref AS INTEGER) IN "
                 "(SELECT id FROM opening_nodes WHERE opening_id=?)", (oid,))
    conn.execute("DELETE FROM openings WHERE id=?", (oid,))
    return {"ok": True}


class NodeUpdate(BaseModel):
    comment: str | None = None
    explanation: str | None = None


@router.patch("/opening-nodes/{nid}")
def update_node(nid: int, body: NodeUpdate, user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    fields = body.model_dump(exclude_unset=True)
    if fields:
        conn.execute(f"UPDATE opening_nodes SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?",
                     list(fields.values()) + [nid])
    return {"ok": True}


@router.post("/opening-nodes/{nid}/explain")
def explain_node(nid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    """Εξήγηση της κίνησης του ρεπερτορίου. Παράγεται μία φορά και αποθηκεύεται (μπορείς να τη διορθώσεις)."""
    n = one(conn, "SELECT n.*, o.color, o.name FROM opening_nodes n JOIN openings o ON o.id=n.opening_id WHERE n.id=?",
            (nid,))
    if not n:
        raise HTTPException(404, "not_found")
    if n["explanation"]:
        return {"text": n["explanation"], "cached": True}
    try:
        res = explain.explain(conn, user, n["fen_before"] + " 0 1", n["move_uci"], "book",
                              played_by=f"the student's repertoire ({n['name']})" if n["is_user_move"]
                              else "the opponent")
    except llm.BudgetExceeded as e:
        raise HTTPException(402, "monthly_limit_reached") from e
    except llm.LLMUnavailable as e:
        raise HTTPException(503, "llm_unavailable") from e
    except llm.LLMError as e:
        raise HTTPException(502, "llm_error") from e
    conn.execute("UPDATE opening_nodes SET explanation=? WHERE id=?", (res["text"], nid))
    return res


class LearnedBody(BaseModel):
    node_ids: list[int]


@router.post("/openings/{oid}/learned")
def mark_learned(oid: int, body: LearnedBody, user: dict = Depends(current_user),
                 conn: sqlite3.Connection = Depends(get_db)):
    """Μετά το Learn, οι κινήσεις της γραμμής μπαίνουν στην επανάληψη από αύριο."""
    n = 0
    for nid in body.node_ids:
        c = one(conn, "SELECT id, reps FROM review_cards WHERE user_id=? AND kind='opening' AND ref=?",
                (user["id"], str(nid)))
        if c and c["reps"] == 0:
            srs.review(conn, c["id"], user["id"], True, None, rating=3)
            n += 1
    return {"learned": n}


# ---------------------------------------------------------------- επαναλήψεις (FSRS)

@router.get("/review/due")
def review_due(kind: str = "opening", opening_id: int | None = None, limit: int = 30,
               user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    cards = srs.due_cards(conn, user["id"], kind, limit, opening_id)
    for c in cards:
        if kind == "opening":
            n = one(conn, "SELECT n.move_san, n.comment, n.explanation, n.opening_id, o.name, o.color FROM opening_nodes n "
                          "JOIN openings o ON o.id=n.opening_id WHERE n.id=?", (int(c["ref"]),))
            c.update(n or {})
        else:
            p = one(conn, "SELECT * FROM puzzles WHERE id=?", (c["ref"],))
            if p:
                c["puzzle"] = puzzles.serialize(p)
    return cards


@router.get("/review/counts")
def review_counts(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return {k: srs.due_count(conn, user["id"], k) for k in ("opening", "blunder")}


class ReviewBody(BaseModel):
    correct: bool
    time_ms: int | None = None
    rating: int | None = None


@router.post("/review/{card_id}")
def review_card(card_id: int, body: ReviewBody, user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    try:
        return srs.review(conn, card_id, user["id"], body.correct, body.time_ms, body.rating)
    except KeyError as e:
        raise HTTPException(404, "not_found") from e


# ---------------------------------------------------------------- puzzles

@router.get("/puzzles/daily")
def daily(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    p = puzzles.daily_puzzle(conn, user["id"])
    if not p:
        raise HTTPException(404, "no_puzzles")
    p["streak"] = puzzles.streak(conn, user["id"])
    return p


@router.get("/puzzles/next")
def next_puzzle(theme: str | None = None, rating: int | None = None, user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    p = puzzles.next_puzzle(conn, user["id"], theme, rating)
    if not p:
        raise HTTPException(404, "no_puzzles")
    return p


@router.get("/puzzles/themes")
def puzzle_themes(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return puzzles.themes(conn)


@router.get("/puzzles/mine")
def my_puzzles(source: str | None = None, user: dict = Depends(current_user),
               conn: sqlite3.Connection = Depends(get_db)):
    where, params = "user_id=?", [user["id"]]
    if source:
        where += " AND source=?"
        params.append(source)
    rs = all_(conn, f"SELECT * FROM puzzles WHERE {where} ORDER BY game_id DESC, ply LIMIT 200", params)
    return [puzzles.serialize(r) for r in rs]


@router.get("/puzzles/rating")
def rating(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    r = puzzles.get_rating(conn, user["id"])
    hist = all_(conn, "SELECT rating, created_at FROM rating_history WHERE user_id=? AND kind='puzzle' "
                      "ORDER BY created_at DESC LIMIT 200", (user["id"],))
    return {"rating": round(r["rating"]), "rd": round(r["rd"]), "history": list(reversed(hist)),
            "streak": puzzles.streak(conn, user["id"]),
            "solved": scalar(conn, "SELECT COUNT(*) FROM attempts WHERE user_id=? AND kind IN ('puzzle','daily') "
                                   "AND correct=1", (user["id"],))}


@router.get("/puzzles/{pid}")
def get_puzzle(pid: str, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    p = one(conn, "SELECT * FROM puzzles WHERE id=? AND (user_id IS NULL OR user_id=?)", (pid, user["id"]))
    if not p:
        raise HTTPException(404, "not_found")
    return puzzles.serialize(p)


class CheckBody(BaseModel):
    fen: str
    move: str
    index: int = 0


@router.post("/puzzles/{pid}/check")
def check(pid: str, body: CheckBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    p = one(conn, "SELECT * FROM puzzles WHERE id=? AND (user_id IS NULL OR user_id=?)", (pid, user["id"]))
    if not p:
        raise HTTPException(404, "not_found")
    return puzzles.check_move(conn, p, body.fen, body.move, body.index)


class AttemptBody(BaseModel):
    correct: bool
    time_ms: int | None = None
    mode: str = "puzzle"   # puzzle / daily / woodpecker / blunder


@router.post("/puzzles/{pid}/attempt")
def attempt(pid: str, body: AttemptBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    p = one(conn, "SELECT * FROM puzzles WHERE id=? AND (user_id IS NULL OR user_id=?)", (pid, user["id"]))
    if not p:
        raise HTTPException(404, "not_found")
    if body.mode not in ("puzzle", "daily", "woodpecker", "blunder"):
        raise HTTPException(400, "bad_mode")
    return puzzles.record_attempt(conn, user["id"], p, body.correct, body.time_ms, body.mode)


# ---------------------------------------------------------------- Woodpecker

class WoodpeckerCreate(BaseModel):
    name: str = "Woodpecker"
    size: int = 300
    rating_min: int | None = None
    rating_max: int | None = None
    theme: str | None = None


@router.post("/woodpecker")
def wp_create(body: WoodpeckerCreate, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    r = int(puzzles.get_rating(conn, user["id"])["rating"])
    lo = body.rating_min or r - 300
    hi = body.rating_max or r + 100
    try:
        sid = puzzles.create_woodpecker(conn, user["id"], body.name, max(10, min(body.size, 1000)), lo, hi, body.theme)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": sid}


@router.get("/woodpecker")
def wp_list(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    sets = all_(conn, "SELECT id, name, puzzle_ids, created_at FROM woodpecker_sets WHERE user_id=? ORDER BY id DESC",
                (user["id"],))
    for s in sets:
        s["size"] = len(json.loads(s.pop("puzzle_ids")))
        s["cycles"] = all_(conn, "SELECT * FROM woodpecker_cycles WHERE set_id=? ORDER BY id", (s["id"],))
    return sets


@router.get("/woodpecker/{sid}")
def wp_get(sid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    s = one(conn, "SELECT * FROM woodpecker_sets WHERE id=? AND user_id=?", (sid, user["id"]))
    if not s:
        raise HTTPException(404, "not_found")
    s["puzzle_ids"] = json.loads(s["puzzle_ids"])
    s["cycles"] = all_(conn, "SELECT * FROM woodpecker_cycles WHERE set_id=? ORDER BY id", (sid,))
    cur = next((c for c in s["cycles"] if not c["finished_at"]), None)
    s["current"] = cur
    if cur and cur["position"] < len(s["puzzle_ids"]):
        s["puzzle"] = puzzles.serialize(one(conn, "SELECT * FROM puzzles WHERE id=?", (s["puzzle_ids"][cur["position"]],)))
    return s


@router.post("/woodpecker/{sid}/start")
def wp_start(sid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if not one(conn, "SELECT id FROM woodpecker_sets WHERE id=? AND user_id=?", (sid, user["id"])):
        raise HTTPException(404, "not_found")
    if not one(conn, "SELECT id FROM woodpecker_cycles WHERE set_id=? AND finished_at IS NULL", (sid,)):
        conn.execute("INSERT INTO woodpecker_cycles(set_id) VALUES(?)", (sid,))
    return wp_get(sid, user, conn)


class WpAnswer(BaseModel):
    correct: bool
    time_ms: int


@router.post("/woodpecker/{sid}/answer")
def wp_answer(sid: int, body: WpAnswer, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    s = one(conn, "SELECT * FROM woodpecker_sets WHERE id=? AND user_id=?", (sid, user["id"]))
    cyc = one(conn, "SELECT * FROM woodpecker_cycles WHERE set_id=? AND finished_at IS NULL", (sid,))
    if not s or not cyc:
        raise HTTPException(404, "not_found")
    ids = json.loads(s["puzzle_ids"])
    pid = ids[cyc["position"]]
    conn.execute("INSERT INTO attempts(user_id, kind, ref, correct, time_ms) VALUES(?,?,?,?,?)",
                 (user["id"], "woodpecker", pid, int(body.correct), body.time_ms))
    pos = cyc["position"] + 1
    conn.execute("UPDATE woodpecker_cycles SET position=?, solved=solved+1, correct=correct+?, time_ms=time_ms+?, "
                 "finished_at=CASE WHEN ?>=? THEN datetime('now') ELSE NULL END WHERE id=?",
                 (pos, int(body.correct), body.time_ms, pos, len(ids), cyc["id"]))
    return wp_get(sid, user, conn)
