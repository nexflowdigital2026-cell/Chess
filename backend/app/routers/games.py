"""Παρτίδες: sync, εισαγωγή, λίστα, ανάλυση, εξηγήσεις."""
import sqlite3

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import explain, jobs, llm, sync
from ..auth import current_user
from ..db import all_, get_db, one, scalar

router = APIRouter(prefix="/api")


class SyncBody(BaseModel):
    source: str  # chesscom / lichess


@router.post("/games/sync")
def sync_games(body: SyncBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    field = {"chesscom": "chesscom_username", "lichess": "lichess_username"}.get(body.source)
    if not field:
        raise HTTPException(400, "bad_source")
    if not user[field]:
        raise HTTPException(400, "username_missing")
    jid = jobs.enqueue(conn, "sync", {"source": body.source}, user["id"], priority=8)
    return {"job_id": jid}


class ImportBody(BaseModel):
    text: str
    analyze: bool = True


@router.post("/games/import")
def import_games(body: ImportBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    try:
        ids = sync.import_text(conn, user, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    if body.analyze:
        jobs.enqueue_analysis(conn, user["id"], ids, priority=9)
    return {"game_ids": ids}


@router.get("/games")
def list_games(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db),
               result: str | None = None, color: str | None = None, time_class: str | None = None,
               q: str | None = None, offset: int = 0, limit: int = 30):
    where, params = ["user_id=?"], [user["id"]]
    for col, val in (("user_result", result), ("user_color", color), ("time_class", time_class)):
        if val:
            where.append(f"{col}=?")
            params.append(val)
    if q:
        where.append("(opening LIKE ? OR white LIKE ? OR black LIKE ? OR eco LIKE ?)")
        params += [f"%{q}%"] * 4
    w = " AND ".join(where)
    items = all_(conn, f"SELECT id, source, url, white, black, white_elo, black_elo, user_color, result, user_result, "
                       f"time_class, time_control, eco, opening, played_at, accuracy_white, accuracy_black, "
                       f"analysis_status, ply_count FROM games WHERE {w} "
                       f"ORDER BY played_at DESC, id DESC LIMIT ? OFFSET ?", params + [min(limit, 100), offset])
    total = scalar(conn, f"SELECT COUNT(*) FROM games WHERE {w}", params)
    return {"items": items, "total": total}


@router.get("/games/{gid}")
def get_game(gid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    g = one(conn, "SELECT * FROM games WHERE id=? AND user_id=?", (gid, user["id"]))
    if not g:
        raise HTTPException(404, "not_found")
    g["moves"] = all_(conn, "SELECT * FROM moves WHERE game_id=? ORDER BY ply", (gid,))
    lang = user["lang"]
    for m in g["moves"]:
        m["explanation"] = explain.get_cached(conn, m["fen_before"], m["uci"], lang)
    counts = {}
    for m in g["moves"]:
        counts.setdefault(m["color"], {}).setdefault(m["grade"], 0)
        counts[m["color"]][m["grade"]] += 1
    g["grade_counts"] = counts
    g["job"] = one(conn, "SELECT id, status, progress FROM jobs WHERE kind='analyze' AND payload=? "
                         "ORDER BY id DESC LIMIT 1", (f'{{"game_id": {gid}}}',))
    if g["moves"]:
        from ..openings import name_for_position

        epds = [chess.Board(m["fen_after"]).epd() for m in g["moves"][:30]]
        g["book_name"] = name_for_position(conn, epds)
    return g


@router.post("/games/{gid}/analyze")
def analyze(gid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if not one(conn, "SELECT id FROM games WHERE id=? AND user_id=?", (gid, user["id"])):
        raise HTTPException(404, "not_found")
    conn.execute("UPDATE games SET analysis_status='none' WHERE id=?", (gid,))
    return {"job_id": jobs.enqueue(conn, "analyze", {"game_id": gid}, user["id"], priority=9)}


@router.post("/games/analyze-all")
def analyze_all(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    ids = [r["id"] for r in all_(conn, "SELECT id FROM games WHERE user_id=? AND analysis_status IN ('none','error') "
                                       "ORDER BY played_at DESC", (user["id"],))]
    jobs.enqueue_analysis(conn, user["id"], ids, priority=1)
    return {"queued": len(ids)}


@router.delete("/games/{gid}")
def delete_game(gid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM games WHERE id=? AND user_id=?", (gid, user["id"]))
    return {"ok": True}


@router.get("/jobs")
def my_jobs(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return {
        "active": all_(conn, "SELECT id, kind, payload, status, progress, message, created_at FROM jobs "
                             "WHERE user_id=? AND status IN ('queued','running') ORDER BY priority DESC, id LIMIT 20",
                       (user["id"],)),
        "queued": scalar(conn, "SELECT COUNT(*) FROM jobs WHERE user_id=? AND status='queued'", (user["id"],)),
        "recent": all_(conn, "SELECT id, kind, payload, status, message, finished_at FROM jobs WHERE user_id=? "
                             "AND status IN ('done','error') ORDER BY id DESC LIMIT 10", (user["id"],)),
    }


@router.get("/jobs/{jid}")
def job(jid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    j = one(conn, "SELECT * FROM jobs WHERE id=? AND (user_id=? OR user_id IS NULL)", (jid, user["id"]))
    if not j:
        raise HTTPException(404, "not_found")
    return j


class ExplainBody(BaseModel):
    game_id: int | None = None
    ply: int | None = None
    fen: str | None = None
    move: str | None = None
    lang: str | None = None


def _llm_call(fn):
    try:
        return fn()
    except llm.BudgetExceeded as e:
        raise HTTPException(402, "monthly_limit_reached") from e
    except llm.LLMUnavailable as e:
        raise HTTPException(503, "llm_unavailable") from e
    except llm.LLMError as e:
        raise HTTPException(502, "llm_error") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/explain")
def explain_move(body: ExplainBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    grade, fen, move, played_by = None, body.fen, body.move, "the student"
    if body.game_id is not None and body.ply is not None:
        m = one(conn, "SELECT m.*, g.user_color FROM moves m JOIN games g ON g.id=m.game_id "
                      "WHERE m.game_id=? AND m.ply=? AND g.user_id=?", (body.game_id, body.ply, user["id"]))
        if not m:
            raise HTTPException(404, "not_found")
        fen, move, grade = m["fen_before"], m["uci"], m["grade"]
        played_by = "the student" if m["color"] == m["user_color"] else "the student's opponent"
    if not fen or not move:
        raise HTTPException(400, "fen_and_move_required")
    try:
        board = chess.Board(fen)
        mv = board.parse_uci(move) if len(move) in (4, 5) and move[1].isdigit() else board.parse_san(move)
    except ValueError as e:
        raise HTTPException(400, "illegal_move") from e
    return _llm_call(lambda: explain.explain(conn, user, fen, mv.uci(), grade, body.lang, played_by))


class ExplainEdit(BaseModel):
    fen: str
    move: str
    text: str
    lang: str | None = None


@router.put("/explain")
def edit_explanation(body: ExplainEdit, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    explain.save_edit(conn, body.fen, body.move, body.lang or user["lang"], body.text.strip())
    return {"ok": True}


@router.post("/games/{gid}/explain-key-moves")
def explain_key(gid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    """Εξηγήσεις για όλες τις σημαντικές κινήσεις σου (λάθη, brilliant/great, κρίσιμες στιγμές)."""
    g = one(conn, "SELECT * FROM games WHERE id=? AND user_id=?", (gid, user["id"]))
    if not g:
        raise HTTPException(404, "not_found")
    ms = all_(conn, "SELECT * FROM moves WHERE game_id=? AND color=? AND (grade IN "
                    "('brilliant','great','mistake','blunder') OR miss=1 OR turning_point=1) ORDER BY ply",
              (gid, g["user_color"]))
    out = {}
    for m in ms[:15]:
        res = _llm_call(lambda m=m: explain.explain(conn, user, m["fen_before"], m["uci"], m["grade"]))
        out[m["ply"]] = res["text"]
    return out
