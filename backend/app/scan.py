"""Scan: αναγνώριση σκακιέρας από εικόνα (screenshot ή διάγραμμα βιβλίου) σε FEN, με μοντέλο vision."""
import base64
import json
import sqlite3

import chess

from . import config, llm

PROMPT = """Read the chess position in this image (a screenshot or a book diagram).
Return the piece placement rank by rank from rank 8 down to rank 1, and from file a to file h,
using FEN letters (K Q R B N P for White, k q r b n p for Black) and '.' for empty squares.
Decide the board orientation from coordinates or the position of the pieces: if the board is shown from
Black's side, flip it so that rank 8 comes first. If the image shows whose move it is (e.g. "White to play",
a move marker, a highlighted last move), report it; otherwise guess "w"."""

SCHEMA = {
    "type": "object",
    "properties": {
        "ranks": {"type": "array", "items": {"type": "string"},
                  "description": "8 strings of 8 chars each, rank 8 first"},
        "side_to_move": {"type": "string", "enum": ["w", "b"]},
        "flipped": {"type": "boolean", "description": "true if the image shows the board from Black's side"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["ranks", "side_to_move", "flipped", "confidence"],
    "additionalProperties": False,
}


def ranks_to_fen(ranks: list[str], stm: str) -> str:
    rows = []
    for r in ranks[:8]:
        r = (r + "........")[:8]
        out, empty = "", 0
        for ch in r:
            if ch in "KQRBNPkqrbnp":
                if empty:
                    out += str(empty)
                    empty = 0
                out += ch
            else:
                empty += 1
        if empty:
            out += str(empty)
        rows.append(out)
    while len(rows) < 8:
        rows.append("8")
    placement = "/".join(rows)
    board = chess.Board(f"{placement} {stm} - - 0 1")
    # Δικαιώματα ροκέ αν βασιλιάς και πύργοι είναι στη θέση τους
    rights = ""
    if board.piece_at(chess.E1) == chess.Piece(chess.KING, chess.WHITE):
        if board.piece_at(chess.H1) == chess.Piece(chess.ROOK, chess.WHITE):
            rights += "K"
        if board.piece_at(chess.A1) == chess.Piece(chess.ROOK, chess.WHITE):
            rights += "Q"
    if board.piece_at(chess.E8) == chess.Piece(chess.KING, chess.BLACK):
        if board.piece_at(chess.H8) == chess.Piece(chess.ROOK, chess.BLACK):
            rights += "k"
        if board.piece_at(chess.A8) == chess.Piece(chess.ROOK, chess.BLACK):
            rights += "q"
    return f"{placement} {stm} {rights or '-'} - 0 1"


def scan_image(conn: sqlite3.Connection, user: dict, data: bytes, media_type: str) -> dict:
    if media_type not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
        raise ValueError("unsupported_image")
    b64 = base64.standard_b64encode(data).decode()
    resp = llm.chat(
        conn, user, "scan", model=config.LLM_VISION_MODEL, max_tokens=4000, reasoning_effort="medium",
        response_format={"type": "json_schema", "json_schema": {"name": "board", "strict": True, "schema": SCHEMA}},
        messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{b64}"}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    text = llm.text_of(resp["message"])
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    parsed = json.loads(text)
    fen = ranks_to_fen(parsed["ranks"], parsed["side_to_move"])
    board = chess.Board(fen)
    return {"fen": fen, "valid": board.is_valid(), "confidence": parsed.get("confidence"),
            "status": str(board.status())}
