"""Βοηθητικά για PGN: ανάγνωση κεφαλίδων και αποθήκευση παρτίδων."""
import hashlib
import io
import re
import sqlite3
from datetime import datetime

import chess
import chess.pgn


def read_game(pgn: str) -> chess.pgn.Game | None:
    return chess.pgn.read_game(io.StringIO(pgn))


def split_pgns(text: str) -> list[str]:
    """Χωρίζει ένα αρχείο με πολλές παρτίδες σε ξεχωριστά PGN."""
    out = []
    stream = io.StringIO(text)
    while True:
        g = chess.pgn.read_game(stream)
        if g is None:
            break
        if g.errors and not list(g.mainline_moves()):
            continue
        exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
        out.append(g.accept(exporter))
    return out


def parse_time_control(tc: str | None) -> tuple[int | None, int | None]:
    if not tc or tc in ("-", "?"):
        return None, None
    if "/" in tc:  # daily του chess.com: "1/86400"
        return None, None
    m = re.match(r"^(\d+)(?:\+(\d+))?$", tc)
    if not m:
        return None, None
    return int(m.group(1)), int(m.group(2) or 0)


def time_class(initial: int | None, inc: int | None, tc: str | None = None) -> str:
    if tc and "/" in tc:
        return "daily"
    if initial is None:
        return "classical" if not tc or tc == "-" else "daily"
    est = initial + 40 * (inc or 0)
    if est < 180:
        return "bullet"
    if est < 480:
        return "blitz"
    if est < 1500:
        return "rapid"
    return "classical"


def _date(h: chess.pgn.Headers) -> str | None:
    d = h.get("UTCDate") or h.get("Date")
    t = h.get("UTCTime") or h.get("StartTime") or "00:00:00"
    if not d or "?" in d:
        return None
    try:
        return datetime.strptime(f"{d} {t}", "%Y.%m.%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return d.replace(".", "-")


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v else None
    except ValueError:
        return None


def game_row(pgn: str, usernames: list[str], source: str, source_id: str | None = None,
             url: str | None = None, user_color: str | None = None) -> dict | None:
    g = read_game(pgn)
    if g is None:
        return None
    h = g.headers
    moves = list(g.mainline_moves())
    if not moves:
        return None
    names = [u.lower() for u in usernames if u]
    white, black = h.get("White", "?"), h.get("Black", "?")
    if not user_color:
        if white.lower() in names:
            user_color = "white"
        elif black.lower() in names:
            user_color = "black"
        else:
            user_color = "white"
    result = h.get("Result", "*")
    if result == "1/2-1/2":
        user_result = "draw"
    elif result in ("1-0", "0-1"):
        won = (result == "1-0") == (user_color == "white")
        user_result = "win" if won else "loss"
    else:
        user_result = None
    tc = h.get("TimeControl")
    initial, inc = parse_time_control(tc)
    if not source_id:
        source_id = hashlib.sha1(pgn.encode()).hexdigest()[:16]
    return {
        "source": source,
        "source_id": source_id,
        "url": url or h.get("Link") or (h.get("Site") if h.get("Site", "").startswith("http") else None),
        "pgn": pgn,
        "white": white,
        "black": black,
        "white_elo": _int(h.get("WhiteElo")),
        "black_elo": _int(h.get("BlackElo")),
        "user_color": user_color,
        "result": result,
        "user_result": user_result,
        "termination": h.get("Termination"),
        "time_control": tc,
        "time_class": time_class(initial, inc, tc),
        "initial_seconds": initial,
        "increment": inc,
        "eco": h.get("ECO"),
        "opening": h.get("Opening") or _opening_from_url(h.get("ECOUrl")),
        "played_at": _date(h),
        "ply_count": len(moves),
    }


def _opening_from_url(url: str | None) -> str | None:
    if not url:
        return None
    slug = url.rstrip("/").split("/")[-1]
    return slug.replace("-", " ")


def insert_game(conn: sqlite3.Connection, user_id: int, row: dict) -> int | None:
    """Αποθηκεύει την παρτίδα. Επιστρέφει το id αν είναι καινούργια, αλλιώς None."""
    cols = ["user_id"] + list(row.keys())
    cur = conn.execute(
        f"INSERT OR IGNORE INTO games({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
        [user_id] + list(row.values()),
    )
    return cur.lastrowid if cur.rowcount else None
