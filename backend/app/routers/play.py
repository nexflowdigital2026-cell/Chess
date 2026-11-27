"""Sparring, Conversion Trainer, μηχανή, report, πλάνο, coach, scan, brain games, αρχική."""
import sqlite3

import chess
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

from .. import coach, config, llm, plan, puzzles, scan, srs
from .. import report as report_mod
from ..analysis import eval_white_win
from ..auth import current_user
from ..db import all_, get_db, one, scalar
from ..engine import api_engine, cached_eval, pv_san

router = APIRouter(prefix="/api")

# Σκάλα bots: Stockfish με UCI_LimitStrength / UCI_Elo (από ~1320)
BOTS = [
    {"id": "pawn", "elo": 1320, "name": "Pawn"},
    {"id": "knight", "elo": 1500, "name": "Knight"},
    {"id": "bishop", "elo": 1700, "name": "Bishop"},
    {"id": "rook", "elo": 1900, "name": "Rook"},
    {"id": "queen", "elo": 2100, "name": "Queen"},
    {"id": "king", "elo": 2400, "name": "King"},
    {"id": "gm", "elo": 2700, "name": "Grandmaster"},
    {"id": "engine", "elo": None, "name": "Stockfish"},
]


def _board(fen: str) -> chess.Board:
    try:
        b = chess.Board(fen)
    except ValueError as e:
        raise HTTPException(400, "invalid_fen") from e
    if not b.is_valid():
        raise HTTPException(400, "invalid_position")
    return b


# ---------------------------------------------------------------- μηχανή

class EvalBody(BaseModel):
    fen: str
    nodes: int | None = None


@router.post("/engine/eval")
def engine_eval(body: EvalBody, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    b = _board(body.fen)
    nodes = min(body.nodes or config.QUICK_NODES, 3_000_000)
    ev = cached_eval(conn, api_engine(), b, nodes)
    w = eval_white_win(ev)
    return {"cp": ev.cp, "mate": ev.mate, "win_white": round(w, 1), "best": ev.best,
            "best_san": b.san(chess.Move.from_uci(ev.best)) if ev.best else None,
            "line": pv_san(b, ev.pv1, 10), "line2": pv_san(b, ev.pv2, 8) if ev.pv2 else None,
            "pv": ev.pv1[:10]}


class MoveBody(BaseModel):
    fen: str
    elo: int | None = None
    movetime: float = 0.4


@router.post("/engine/move")
def engine_move(body: MoveBody, user: dict = Depends(current_user)):
    b = _board(body.fen)
    if b.is_game_over():
        raise HTTPException(400, "game_over")
    m = api_engine().play(b, elo=body.elo, movetime=max(0.05, min(body.movetime, 3.0)))
    return {"uci": m.uci(), "san": b.san(m)}


# ---------------------------------------------------------------- sparring

@router.get("/sparring/bots")
def bots(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    out = []
    for bot in BOTS:
        rec = one(conn, "SELECT SUM(result='win') w, SUM(result='draw') d, SUM(result IN ('loss','resigned')) l "
                        "FROM sparring_games WHERE user_id=? AND kind='bot' AND bot_elo IS ?", (user["id"], bot["elo"]))
        out.append({**bot, "wins": rec["w"] or 0, "draws": rec["d"] or 0, "losses": rec["l"] or 0})
    return out


class SparringSave(BaseModel):
    kind: str = "bot"           # bot / conversion / opening / from_game
    bot_elo: int | None = None
    start_fen: str = chess.STARTING_FEN
    user_color: str = "white"
    pgn: str = ""
    result: str                 # win / loss / draw / resigned
    ref: str | None = None


@router.post("/sparring/games")
def save_sparring(body: SparringSave, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    cur = conn.execute("INSERT INTO sparring_games(user_id, kind, bot_elo, start_fen, user_color, pgn, result, ref) "
                       "VALUES(?,?,?,?,?,?,?,?)", (user["id"], body.kind, body.bot_elo, body.start_fen,
                                                   body.user_color, body.pgn, body.result, body.ref))
    kind = "conversion" if body.kind == "conversion" else "sparring"
    conn.execute("INSERT INTO attempts(user_id, kind, ref, correct) VALUES(?,?,?,?)",
                 (user["id"], kind, body.ref or str(cur.lastrowid), int(body.result == "win")))
    return {"id": cur.lastrowid}


@router.get("/conversion/positions")
def conversion_positions(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    """Θέσεις με Win% ≥ 80% από παρτίδες που δεν κέρδισες. Τις ξαναπαίζεις μέχρι να κερδίσεις."""
    rs = all_(conn,
              "SELECT m.game_id, MIN(m.ply) ply FROM moves m JOIN games g ON g.id=m.game_id "
              "WHERE g.user_id=? AND m.color=g.user_color AND m.win_before>=80 AND g.user_result!='win' "
              "GROUP BY m.game_id ORDER BY g.played_at DESC LIMIT 60", (user["id"],))
    out = []
    for r in rs:
        m = one(conn, "SELECT m.fen_before, m.win_before, m.ply, g.user_color, g.white, g.black, g.played_at, "
                      "g.user_result, g.opening FROM moves m JOIN games g ON g.id=m.game_id WHERE m.game_id=? AND m.ply=?",
                (r["game_id"], r["ply"]))
        ref = f"{r['game_id']}:{r['ply']}"
        stats = one(conn, "SELECT COUNT(*) n, SUM(result='win') w FROM sparring_games WHERE user_id=? AND "
                          "kind='conversion' AND ref=?", (user["id"], ref))
        out.append({**m, "game_id": r["game_id"], "ref": ref, "tries": stats["n"], "converted": bool(stats["w"])})
    return out


# ---------------------------------------------------------------- report & πλάνο

@router.get("/report")
def get_report(time_class: str | None = None, limit: int = 100, user: dict = Depends(current_user),
               conn: sqlite3.Connection = Depends(get_db)):
    rep = report_mod.build(conn, user["id"], time_class or None, max(10, min(limit, 500)))
    rep["weaknesses"] = report_mod.weaknesses(rep)
    return rep


@router.get("/plan/today")
def plan_today(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return plan.today(conn, user["id"])


@router.post("/plan/regenerate")
def plan_regen(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM daily_plans WHERE user_id=? AND day=date('now')", (user["id"],))
    return plan.today(conn, user["id"])


@router.get("/home")
def home(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    uid = user["id"]
    last = all_(conn, "SELECT id, white, black, user_color, user_result, opening, played_at, accuracy_white, "
                      "accuracy_black, analysis_status, time_class FROM games WHERE user_id=? "
                      "ORDER BY played_at DESC LIMIT 5", (uid,))
    r = puzzles.get_rating(conn, uid)
    return {
        "recent_games": last,
        "puzzle_rating": round(r["rating"]),
        "streak": puzzles.streak(conn, uid),
        "due": {k: srs.due_count(conn, uid, k) for k in ("opening", "blunder")},
        "plan": plan.today(conn, uid),
        "games_total": scalar(conn, "SELECT COUNT(*) FROM games WHERE user_id=?", (uid,)),
        "games_analyzed": scalar(conn, "SELECT COUNT(*) FROM games WHERE user_id=? AND analysis_status='done'", (uid,)),
        "queue": scalar(conn, "SELECT COUNT(*) FROM jobs WHERE user_id=? AND status IN ('queued','running')", (uid,)),
        "has_puzzles": bool(scalar(conn, "SELECT 1 FROM puzzles WHERE source='lichess' LIMIT 1")),
    }


# ---------------------------------------------------------------- coach

@router.get("/coach/conversations")
def conversations(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return all_(conn, "SELECT * FROM coach_conversations WHERE user_id=? ORDER BY id DESC LIMIT 50", (user["id"],))


@router.post("/coach/conversations")
def new_conversation(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    cur = conn.execute("INSERT INTO coach_conversations(user_id) VALUES(?)", (user["id"],))
    return {"id": cur.lastrowid}


@router.delete("/coach/conversations/{cid}")
def delete_conversation(cid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM coach_conversations WHERE id=? AND user_id=?", (cid, user["id"]))
    return {"ok": True}


@router.get("/coach/conversations/{cid}/messages")
def messages(cid: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if not one(conn, "SELECT id FROM coach_conversations WHERE id=? AND user_id=?", (cid, user["id"])):
        raise HTTPException(404, "not_found")
    return all_(conn, "SELECT id, role, text, game_id, fen, created_at FROM coach_messages WHERE conversation_id=? "
                      "ORDER BY id", (cid,))


class CoachMessage(BaseModel):
    text: str
    game_id: int | None = None
    fen: str | None = None


@router.post("/coach/conversations/{cid}/messages")
def send_message(cid: int, body: CoachMessage, user: dict = Depends(current_user),
                 conn: sqlite3.Connection = Depends(get_db)):
    if not one(conn, "SELECT id FROM coach_conversations WHERE id=? AND user_id=?", (cid, user["id"])):
        raise HTTPException(404, "not_found")
    if not body.text.strip():
        raise HTTPException(400, "empty")
    try:
        text = coach.reply(conn, user, cid, body.text.strip()[:4000], body.game_id, body.fen)
    except llm.BudgetExceeded as e:
        raise HTTPException(402, "monthly_limit_reached") from e
    except llm.LLMUnavailable as e:
        raise HTTPException(503, "llm_unavailable") from e
    except llm.LLMError as e:
        raise HTTPException(502, "llm_error") from e
    return {"role": "assistant", "text": text}


# ---------------------------------------------------------------- scan

@router.post("/scan")
async def scan_board(file: UploadFile = File(...), user: dict = Depends(current_user),
                     conn: sqlite3.Connection = Depends(get_db)):
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "too_large")
    try:
        return scan.scan_image(conn, user, data, file.content_type or "image/png")
    except llm.BudgetExceeded as e:
        raise HTTPException(402, "monthly_limit_reached") from e
    except llm.LLMUnavailable as e:
        raise HTTPException(503, "llm_unavailable") from e
    except llm.LLMError as e:
        raise HTTPException(502, "llm_error") from e
    except (ValueError, KeyError) as e:
        raise HTTPException(422, "scan_failed") from e


# ---------------------------------------------------------------- brain games

BRAIN_GAMES = ("squares", "memory", "queens", "knight", "colors")


class BrainScore(BaseModel):
    game: str
    score: float
    time_ms: int | None = None
    level: int | None = None


@router.post("/brain/score")
def brain_score(body: BrainScore, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    if body.game not in BRAIN_GAMES:
        raise HTTPException(400, "bad_game")
    best = scalar(conn, "SELECT MAX(score) FROM attempts WHERE user_id=? AND kind=?", (user["id"], f"brain:{body.game}"))
    conn.execute("INSERT INTO attempts(user_id, kind, score, time_ms, extra) VALUES(?,?,?,?,?)",
                 (user["id"], f"brain:{body.game}", body.score, body.time_ms,
                  f'{{"level": {int(body.level or 0)}}}'))
    return {"best": max(best or 0, body.score), "new_best": best is None or body.score > best}


@router.get("/brain/stats")
def brain_stats(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    out = {}
    for g in BRAIN_GAMES:
        r = one(conn, "SELECT MAX(score) best, COUNT(*) plays, AVG(score) avg FROM attempts WHERE user_id=? AND kind=?",
                (user["id"], f"brain:{g}"))
        recent = [x["score"] for x in all_(conn, "SELECT score FROM attempts WHERE user_id=? AND kind=? "
                                                 "ORDER BY id DESC LIMIT 10", (user["id"], f"brain:{g}"))]
        out[g] = {**r, "recent": list(reversed(recent))}
    return out
