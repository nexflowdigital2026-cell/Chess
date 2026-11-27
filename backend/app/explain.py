"""Εξηγήσεις κινήσεων από το LLM. Το LLM δεν αξιολογεί: εξηγεί τα δεδομένα του Stockfish.

Κάθε εξήγηση αποθηκεύεται ανά (θέση, κίνηση, γλώσσα) και πληρώνεται μία φορά.
"""
import sqlite3

import chess

from . import config, llm
from .analysis import eval_white_win
from .engine import api_engine, cached_eval, pv_san

SYSTEM = """You are a friendly chess coach who explains single moves to club players.
You receive a position, the move that was played and data from the Stockfish engine.
Rules:
- Never invent moves, variations or evaluations. Only use the engine lines you are given.
- Do not contradict the engine's verdict (grade). Explain *why* it holds, in plain words:
  threats, hanging pieces, tactics, king safety, piece activity, pawn structure, plans.
- Write 2-3 short sentences, no headings, no lists, no move-by-move notation dumps.
  Mention at most one short line in SAN when it helps.
- Write in the requested language. Keep chess terms common for that language
  (e.g. in Greek: σαχ, ματ, πιόνι, αξιωματικός, ίππος, πύργος, βασίλισσα, βασιλιάς, ροκέ)."""

GRADE_WORDS = {
    "brilliant": "brilliant (a strong sacrifice)", "great": "great (the only good move)",
    "best": "the engine's best move", "excellent": "excellent", "good": "good", "book": "a known opening move",
    "inaccuracy": "an inaccuracy", "mistake": "a mistake", "blunder": "a blunder",
}


def _win_text(w: float) -> str:
    return f"{w:.0f}%"


def build_prompt(board: chess.Board, move: chess.Move, ev_before, ev_after, grade: str | None,
                 lang: str, played_by: str) -> str:
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    wb = eval_white_win(ev_before)
    wa = eval_white_win(ev_after)
    if mover == chess.BLACK:
        wb, wa = 100 - wb, 100 - wa
    best = ev_before.best
    lines = [
        f"Position (FEN): {board.fen()}",
        f"Side to move: {'White' if mover == chess.WHITE else 'Black'} ({played_by})",
        f"Move played: {board.san(move)}",
        f"Verdict: {GRADE_WORDS.get(grade or '', grade or 'n/a')}",
        f"Winning chances of the side that moved: {_win_text(wb)} before, {_win_text(wa)} after.",
    ]
    if best and best != move.uci():
        lines.append(f"Engine's best move instead: {board.san(chess.Move.from_uci(best))}")
        lines.append(f"Engine line after the best move: {pv_san(board, ev_before.pv1, 6)}")
    elif best == move.uci():
        lines.append("This was the engine's top choice.")
    if ev_after.pv1:
        lines.append(f"Engine's expected continuation after the move played: {pv_san(after, ev_after.pv1, 6)}")
    if ev_after.mate is not None:
        lines.append(f"Forced mate on the board after the move: mate in {abs(ev_after.mate)} for "
                     f"{'White' if ev_after.mate > 0 else 'Black'}.")
    if after.is_checkmate():
        lines.append("The move delivers checkmate.")
    lines.append(f"Explain this move in {llm.lang_name(lang)}.")
    return "\n".join(lines)


def get_cached(conn: sqlite3.Connection, fen: str, move_uci: str, lang: str) -> str | None:
    key = chess.Board(fen).epd()
    r = conn.execute("SELECT text FROM explanations WHERE fen=? AND move_uci=? AND lang=?",
                     (key, move_uci, lang)).fetchone()
    return r[0] if r else None


def explain(conn: sqlite3.Connection, user: dict, fen: str, move_uci: str, grade: str | None = None,
            lang: str | None = None, played_by: str = "the student") -> dict:
    lang = lang or user.get("lang") or "el"
    board = chess.Board(fen)
    move = chess.Move.from_uci(move_uci)
    if move not in board.legal_moves:
        raise ValueError("illegal_move")
    key = board.epd()
    cached = get_cached(conn, fen, move_uci, lang)
    if cached:
        return {"text": cached, "cached": True}
    eng = api_engine()
    ev_b = cached_eval(conn, eng, board, config.QUICK_NODES)
    after = board.copy(stack=False)
    after.push(move)
    ev_a = cached_eval(conn, eng, after, config.QUICK_NODES)
    prompt = build_prompt(board, move, ev_b, ev_a, grade, lang, played_by)
    resp = llm.chat(
        conn, user, "explain", model=config.LLM_EXPLAIN_MODEL, max_tokens=3000, reasoning_effort="low",
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
    )
    text = llm.text_of(resp["message"])
    if not text:
        raise RuntimeError("empty_explanation")
    conn.execute(
        "INSERT OR REPLACE INTO explanations(fen, move_uci, lang, text, model) VALUES(?,?,?,?,?)",
        (key, move_uci, lang, text, resp["model"]),
    )
    return {"text": text, "cached": False}


def save_edit(conn: sqlite3.Connection, fen: str, move_uci: str, lang: str, text: str) -> None:
    key = chess.Board(fen).epd()
    conn.execute(
        "INSERT INTO explanations(fen, move_uci, lang, text, model, edited) VALUES(?,?,?,?,?,1) "
        "ON CONFLICT(fen, move_uci, lang) DO UPDATE SET text=excluded.text, edited=1",
        (key, move_uci, lang, text, "user"),
    )
