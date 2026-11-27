"""Ανάλυση παρτίδας: Stockfish → Win% → ακρίβεια → βαθμός κίνησης.

Τύποι από το Lichess (https://lichess.org/page/accuracy και τον κώδικα του lila).
"""
import math
import sqlite3
import statistics
from typing import Callable

import chess

from . import config, tactics
from .db import get_setting
from .engine import Engine, Eval, cached_eval, pv_san
from .pgn import read_game

GRADES = ["brilliant", "great", "best", "excellent", "good", "book", "inaccuracy", "mistake", "blunder"]

DEFAULT_THRESHOLDS = {
    "excellent": 2.0,   # απώλεια < 2%
    "good": 5.0,        # 2–5%
    "inaccuracy": 10.0,  # 5–10%
    "mistake": 20.0,    # 10–20%, ≥ 20% blunder
    "great_gap": 10.0,  # η 2η καλύτερη χάνει ≥ 10%
    "brilliant_max_before": 90.0,
    "book_max_ply": 30,
    "miss_loss": 10.0,
}


def win_pct(cp: float) -> float:
    cp = max(-1000.0, min(1000.0, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def white_win(cp: int | None, mate: int | None) -> float:
    if mate is not None:
        return 100.0 if mate > 0 else 0.0
    if cp is not None and abs(cp) >= 10000:  # ματ στη σκακιέρα
        return 100.0 if cp > 0 else 0.0
    return win_pct(cp or 0)


def eval_white_win(ev: Eval) -> float:
    return white_win(ev.cp, ev.mate)


def move_accuracy(win_before: float, win_after: float) -> float:
    """Ακρίβεια κίνησης από το Win% (POV του παίκτη που κινείται)."""
    if win_after >= win_before:
        return 100.0
    diff = win_before - win_after
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * diff) - 3.166924740191411
    return max(0.0, min(100.0, raw + 1))  # +1: bonus αβεβαιότητας όπως στο lila


def game_accuracy(white_wins: list[float], start_color: chess.Color = chess.WHITE) -> tuple[float | None, float | None]:
    """Ακρίβεια παρτίδας ανά χρώμα: μέσος όρος σταθμισμένου και αρμονικού μέσου (lila)."""
    n_moves = len(white_wins) - 1
    if n_moves < 1:
        return None, None
    window = max(2, min(8, n_moves // 10))
    wins = white_wins
    windows = [wins[:window]] * (window - 2)
    if len(wins) >= window:
        windows += [wins[i:i + window] for i in range(len(wins) - window + 1)]
    else:
        windows.append(wins)
    weights = [max(0.5, min(12.0, statistics.pstdev(w) if len(w) > 1 else 0.5)) for w in windows]

    per = {True: [], False: []}
    color = start_color
    for i in range(n_moves):
        before, after = wins[i], wins[i + 1]
        if color == chess.BLACK:
            before, after = 100 - before, 100 - after
        acc = move_accuracy(before, after)
        w = weights[i] if i < len(weights) else weights[-1]
        per[color].append((acc, w))
        color = not color

    def combine(items):
        if not items:
            return None
        wsum = sum(w for _, w in items)
        weighted = sum(a * w for a, w in items) / wsum if wsum else 0
        harmonic = len(items) / sum(1 / max(1.0, a) for a, _ in items)
        return round((weighted + harmonic) / 2, 1)

    return combine(per[True]), combine(per[False])


MATERIAL = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def phase_of(board: chess.Board, ply: int) -> str:
    mat = sum(len(board.pieces(pt, c)) * v for pt, v in MATERIAL.items() for c in (True, False))
    if mat <= 26:
        return "endgame"
    if ply <= 20:
        return "opening"
    return "middlegame"


def is_sacrifice(board: chess.Board, move: chess.Move) -> bool:
    """Η κίνηση αφήνει κομμάτι (όχι πιόνι) να παρθεί με κέρδος υλικού για τον αντίπαλο."""
    piece = board.piece_at(move.from_square)
    if not piece or piece.piece_type in (chess.PAWN, chess.KING) or move.promotion:
        return False
    captured = board.piece_at(move.to_square)
    gain = tactics.piece_value(captured) if captured else 0
    after = board.copy(stack=False)
    after.push(move)
    sq = move.to_square
    attackers = after.attackers(not piece.color, sq)
    if not attackers:
        return False
    v = tactics.piece_value(piece)
    defended = bool(after.attackers(piece.color, sq))
    cheapest = min(tactics.piece_value(after.piece_at(a)) for a in attackers)
    loses = (not defended and v - gain >= 2) or (cheapest < v and v - gain - cheapest >= 2)
    return loses


def grade_move(*, loss: float, is_best: bool, in_book: bool, ply: int, sacrifice: bool,
               win_before: float, win_after: float, second_gap: float | None,
               recapture: bool, th: dict) -> str:
    if in_book and ply <= th["book_max_ply"] and loss < th["good"]:
        return "book"
    good_enough = is_best or loss < th["excellent"]
    if good_enough and sacrifice and win_before < th["brilliant_max_before"] and win_after >= 50:
        return "brilliant"
    if (is_best and second_gap is not None and second_gap >= th["great_gap"] and not recapture
            and win_before < 97 and win_after >= 30):
        return "great"
    if is_best:
        return "best"
    if loss < th["excellent"]:
        return "excellent"
    if loss < th["good"]:
        return "good"
    if loss < th["inaccuracy"]:
        return "inaccuracy"
    if loss < th["mistake"]:
        return "mistake"
    return "blunder"


def thresholds(conn: sqlite3.Connection) -> dict:
    th = dict(DEFAULT_THRESHOLDS)
    th.update(get_setting(conn, "grade_thresholds", {}) or {})
    return th


def analyze_game(conn: sqlite3.Connection, engine: Engine, game_id: int, nodes: int | None = None,
                 progress: Callable[[float], None] | None = None) -> dict:
    nodes = nodes or config.ANALYSIS_NODES
    g = conn.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    if not g:
        raise ValueError("game not found")
    game = read_game(g["pgn"])
    board = game.board()
    start_color = board.turn
    th = thresholds(conn)

    steps = []  # (board_before, move, clock)
    for node in game.mainline():
        steps.append((board.copy(), node.move, node.clock()))
        board.push(node.move)
    positions = [s[0] for s in steps] + [board.copy()]

    evals: list[Eval] = []
    total = len(positions)
    for i, pos in enumerate(positions):
        evals.append(cached_eval(conn, engine, pos, nodes))
        if progress:
            progress((i + 1) / total)

    # Θέσεις βιβλίου
    epds = [p.epd() for p in positions[1: th["book_max_ply"] + 1]]
    book = set()
    if epds:
        q = f"SELECT epd FROM opening_names WHERE epd IN ({','.join('?' * len(epds))})"
        book = {r[0] for r in conn.execute(q, epds)}

    white_wins = [eval_white_win(e) for e in evals]
    rows = []
    last_clock = {chess.WHITE: g["initial_seconds"], chess.BLACK: g["initial_seconds"]}
    prev_loss = None
    for i, (before, move, clock) in enumerate(steps):
        ply = i + 1 if start_color == chess.WHITE else i + 2
        mover = before.turn
        ev_b, ev_a = evals[i], evals[i + 1]
        wb_w, wa_w = white_wins[i], white_wins[i + 1]
        wb, wa = (wb_w, wa_w) if mover == chess.WHITE else (100 - wb_w, 100 - wa_w)
        is_best = ev_b.best == move.uci()
        loss = 0.0 if is_best else max(0.0, wb - wa)
        second_gap = None
        if ev_b.pv2:
            w2 = white_win(ev_b.cp2, ev_b.mate2)
            w2 = w2 if mover == chess.WHITE else 100 - w2
            second_gap = wb - w2
        prev_move = steps[i - 1][1] if i > 0 else None
        recapture = bool(prev_move and before.is_capture(move) and move.to_square == prev_move.to_square
                         and steps[i - 1][0].is_capture(prev_move))
        after = positions[i + 1]
        grade = grade_move(
            loss=loss, is_best=is_best, in_book=after.epd() in book, ply=ply,
            sacrifice=is_sacrifice(before, move), win_before=wb, win_after=wa,
            second_gap=second_gap, recapture=recapture, th=th,
        )
        if len(list(before.legal_moves)) == 1 and grade in ("great", "brilliant"):
            grade = "best"
        miss = int(prev_loss is not None and prev_loss >= th["miss_loss"] and loss >= th["miss_loss"])
        tactic = None
        if grade in ("mistake", "blunder") or miss:
            tactic = tactics.classify_mistake(before, move, ev_b.best, ev_a.best, ev_b.mate, ev_a.mate)
        spent = None
        if clock is not None:
            lc = last_clock[mover]
            if lc is not None:
                spent = max(0.0, lc - clock + (g["increment"] or 0))
            last_clock[mover] = clock
        rows.append({
            "game_id": game_id, "ply": ply, "color": "white" if mover == chess.WHITE else "black",
            "san": before.san(move), "uci": move.uci(), "fen_before": before.fen(), "fen_after": after.fen(),
            "clock": clock, "time_spent": spent,
            "cp_before": ev_b.cp, "mate_before": ev_b.mate, "cp_after": ev_a.cp, "mate_after": ev_a.mate,
            "win_before": round(wb, 2), "win_after": round(wa, 2), "win_loss": round(loss, 2),
            "accuracy": round(move_accuracy(wb, wa), 1), "grade": grade, "is_best": int(is_best),
            "best_uci": ev_b.best,
            "best_san": before.san(chess.Move.from_uci(ev_b.best)) if ev_b.best else None,
            "best_line": pv_san(before, ev_b.pv1), "reply_line": pv_san(after, ev_a.pv1, 6),
            "miss": miss, "turning_point": 0, "phase": phase_of(before, ply), "tactic": tactic,
        })
        prev_loss = loss

    # Κρίσιμες στιγμές: οι 3 μεγαλύτερες αλλαγές Win%
    swings = sorted(range(len(rows)), key=lambda k: -abs(white_wins[k + 1] - white_wins[k]))
    for k in swings[:3]:
        if abs(white_wins[k + 1] - white_wins[k]) >= 10:
            rows[k]["turning_point"] = 1

    acc_w, acc_b = game_accuracy(white_wins, start_color)
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM moves WHERE game_id=?", (game_id,))
        if rows:
            cols = list(rows[0].keys())
            conn.executemany(
                f"INSERT INTO moves({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                [list(r.values()) for r in rows],
            )
        conn.execute(
            "UPDATE games SET accuracy_white=?, accuracy_black=?, analysis_status='done', analyzed_at=datetime('now') WHERE id=?",
            (acc_w, acc_b, game_id),
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return {"accuracy_white": acc_w, "accuracy_black": acc_b, "moves": len(rows)}
