"""Opening trainer: ονόματα ανοιγμάτων, δέντρα ρεπερτορίου, έλεγχος παρτίδων.

Οι θέσεις των κόμβων αποθηκεύονται ως EPD, ώστε οι μεταθέσεις (transpositions)
να οδηγούν στον ίδιο κόμβο.
"""
import io
import json
import logging
import re
import sqlite3
import time
from typing import Callable

import chess
import chess.pgn
import httpx

from . import config, srs
from .engine import Engine, cached_eval
from .pgn import split_pgns

log = logging.getLogger(__name__)

OPENINGS_TSV = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"


def board_from_epd(e: str) -> chess.Board:
    return chess.Board(e + " 0 1") if len(e.split()) == 4 else chess.Board(e)


# ---------------------------------------------------------------- ονόματα ανοιγμάτων

def import_opening_names(conn: sqlite3.Connection, tsv_texts: list[str]) -> int:
    rows = []
    for text in tsv_texts:
        for line in text.splitlines():
            parts = line.split("\t")
            if len(parts) < 3 or parts[0] == "eco":
                continue
            eco, name, pgn = parts[0], parts[1], parts[2]
            g = chess.pgn.read_game(io.StringIO(pgn))
            if g is None:
                continue
            b = g.board()
            ucis = []
            for m in g.mainline_moves():
                ucis.append(m.uci())
                b.push(m)
            rows.append((eco, name, pgn, " ".join(ucis), b.epd(), len(ucis)))
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM opening_names")
    conn.executemany("INSERT INTO opening_names(eco, name, pgn, uci, epd, ply) VALUES(?,?,?,?,?,?)", rows)
    conn.execute("COMMIT")
    return len(rows)


def download_opening_names(conn: sqlite3.Connection) -> int:
    texts = []
    with httpx.Client(timeout=60, headers={"User-Agent": config.HTTP_USER_AGENT}) as c:
        for part in "abcde":
            r = c.get(OPENINGS_TSV.format(part))
            r.raise_for_status()
            texts.append(r.text)
    return import_opening_names(conn, texts)


def name_for_position(conn: sqlite3.Connection, epds: list[str]) -> dict | None:
    """Το πιο βαθύ όνομα ανοίγματος που περνάει μια σειρά θέσεων."""
    if not epds:
        return None
    q = f"SELECT eco, name, ply FROM opening_names WHERE epd IN ({','.join('?' * len(epds))}) ORDER BY ply DESC LIMIT 1"
    r = conn.execute(q, epds).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- explorer του Lichess

def explorer(conn: sqlite3.Connection, board: chess.Board, db: str = "masters") -> dict | None:
    key = f"{db}:{board.epd()}"
    r = conn.execute("SELECT data FROM explorer_cache WHERE fen=?", (key,)).fetchone()
    if r:
        return json.loads(r[0])
    if db == "masters":
        url = "https://explorer.lichess.ovh/masters"
        params = {"fen": board.fen(), "moves": 12, "topGames": 0}
    else:
        url = "https://explorer.lichess.ovh/lichess"
        params = {"fen": board.fen(), "moves": 12, "topGames": 0, "recentGames": 0, "variant": "standard",
                  "ratings": "2000,2200,2500", "speeds": "blitz,rapid,classical"}
    headers = {"User-Agent": config.HTTP_USER_AGENT}
    if config.LICHESS_TOKEN:
        headers["Authorization"] = f"Bearer {config.LICHESS_TOKEN}"
    for attempt in range(3):
        try:
            resp = httpx.get(url, params=params, headers=headers, timeout=30)
        except httpx.HTTPError:
            log.warning("explorer request failed", exc_info=True)
            return None
        if resp.status_code == 429:
            time.sleep(60)
            continue
        if resp.status_code != 200:
            log.warning("explorer %s → %s", url, resp.status_code)
            return None
        data = resp.json()
        conn.execute("INSERT OR REPLACE INTO explorer_cache(fen, data) VALUES(?,?)", (key, json.dumps(data)))
        time.sleep(0.3)
        return data
    return None


def _total(m: dict) -> int:
    return int(m.get("white", 0)) + int(m.get("draws", 0)) + int(m.get("black", 0))


def explorer_moves(conn: sqlite3.Connection, board: chess.Board) -> tuple[list[dict], int]:
    """Κινήσεις από masters, ή από τη βάση Lichess 2000+ όταν οι masters είναι λίγοι."""
    best: tuple[list[dict], int] = ([], 0)
    for db in ("masters", "lichess"):
        data = explorer(conn, board, db)
        if not data:
            continue
        moves = [{"uci": m["uci"], "san": m["san"], "games": _total(m)} for m in data.get("moves", [])]
        total = sum(m["games"] for m in moves)
        if total > best[1]:
            best = (moves, total)
        if total >= config.OPENING_MIN_GAMES:
            break
    return best


def _legal(board: chess.Board, uci: str | None) -> chess.Move | None:
    """Ελέγχει την κίνηση. Το parse_uci μετατρέπει και το ροκέ e1h1 του explorer σε e1g1."""
    if not uci:
        return None
    try:
        return board.parse_uci(uci)
    except ValueError:
        return None


def _cp(cp: int | None, mate: int | None, color: chess.Color) -> float:
    if mate is not None:
        v = 10000 - abs(mate)
        cp = v if mate > 0 else -v
    cp = cp or 0
    return cp if color == chess.WHITE else -cp


def _mover_cp(ev, color: chess.Color) -> float:
    return _cp(ev.cp, ev.mate, color)


def choose_user_move(conn: sqlite3.Connection, engine: Engine, board: chess.Board,
                     candidates: list[dict], nodes: int) -> tuple[chess.Move | None, int | None]:
    """Η δημοφιλέστερη κίνηση που ο Stockfish δεν τη βγάζει χειρότερη από 0,3 πιόνι."""
    ev = cached_eval(conn, engine, board, nodes)
    best_cp = _mover_cp(ev, board.turn)
    for c in sorted(candidates, key=lambda m: -m["games"])[:5]:
        m = _legal(board, c["uci"])
        if not m:
            continue
        after = board.copy(stack=False)
        after.push(m)
        ev2 = cached_eval(conn, engine, after, nodes)
        if best_cp - _mover_cp(ev2, board.turn) <= config.OPENING_MAX_CP_LOSS:
            return m, c["games"]
    if ev.best:
        return chess.Move.from_uci(ev.best), None
    return None, None


def opponent_replies(candidates: list[dict], total: int, coverage: float) -> list[dict]:
    out, acc = [], 0
    for c in sorted(candidates, key=lambda m: -m["games"]):
        if acc >= coverage * total or len(out) >= 4:
            break
        if total and c["games"] / total < 0.03:
            break
        out.append(c)
        acc += c["games"]
    return out


def _insert_node(conn: sqlite3.Connection, opening_id: int, parent_id: int | None, ply: int,
                 board: chess.Board, move: chess.Move, is_user: bool, frequency: float | None = None,
                 games: int | None = None, comment: str | None = None) -> tuple[int | None, bool]:
    after = board.copy(stack=False)
    after.push(move)
    cur = conn.execute(
        "INSERT OR IGNORE INTO opening_nodes(opening_id, parent_id, ply, fen_before, fen_after, move_uci, move_san,"
        " is_user_move, frequency, games, comment) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (opening_id, parent_id, ply, board.epd(), after.epd(), move.uci(), board.san(move), int(is_user),
         frequency, games, comment or None),
    )
    if cur.rowcount:
        return cur.lastrowid, True
    r = conn.execute("SELECT id FROM opening_nodes WHERE opening_id=? AND fen_before=? AND move_uci=?",
                     (opening_id, board.epd(), move.uci())).fetchone()
    return (r[0] if r else None), False


def _pos_seen(conn: sqlite3.Connection, opening_id: int, epd: str) -> bool:
    return conn.execute("SELECT 1 FROM opening_nodes WHERE opening_id=? AND fen_before=? LIMIT 1",
                        (opening_id, epd)).fetchone() is not None


def build_tree(conn: sqlite3.Connection, engine: Engine, opening_id: int, payload: dict,
               progress: Callable[[float], None] | None = None) -> int:
    """Χτίζει το δέντρο: για τις κινήσεις σου μία απάντηση, για του αντιπάλου όλες τις συνηθισμένες."""
    op = dict(conn.execute("SELECT * FROM openings WHERE id=?", (opening_id,)).fetchone())
    user_color = chess.WHITE if op["color"] == "white" else chess.BLACK
    max_ply = int(payload.get("max_ply") or config.OPENING_MAX_PLY)
    max_nodes = int(payload.get("max_nodes") or config.OPENING_MAX_NODES)
    use_explorer = payload.get("mode", "explorer") == "explorer"
    nodes_limit = int(payload.get("engine_nodes") or 300_000)
    conn.execute("UPDATE openings SET status='building' WHERE id=?", (opening_id,))

    board = chess.Board()
    parent = None
    for ply, u in enumerate(op["start_uci"].split(), start=1):
        m = chess.Move.from_uci(u)
        parent, _ = _insert_node(conn, opening_id, parent, ply, board, m, board.turn == user_color)
        board.push(m)
    conn.execute("UPDATE openings SET root_epd=? WHERE id=?", (board.epd(), opening_id))

    queue = [(board, parent, board.ply())]
    count = conn.execute("SELECT COUNT(*) FROM opening_nodes WHERE opening_id=?", (opening_id,)).fetchone()[0]
    used_engine_only = not use_explorer
    while queue and count < max_nodes:
        b, pid, ply = queue.pop(0)
        if ply >= max_ply or b.is_game_over():
            continue
        cands, total = explorer_moves(conn, b) if use_explorer else ([], 0)
        if b.turn == user_color:
            if cands and total >= 20:
                m, games = choose_user_move(conn, engine, b, cands, nodes_limit)
            else:
                used_engine_only = True
                ev = cached_eval(conn, engine, b, nodes_limit)
                m, games = (chess.Move.from_uci(ev.best), None) if ev.best else (None, None)
            if not m:
                continue
            nid, new = _insert_node(conn, opening_id, pid, ply + 1, b, m, True, None, games)
            nb = b.copy(stack=False)
            nb.push(m)
            if new:
                count += 1
                if not _pos_seen(conn, opening_id, nb.epd()):
                    queue.append((nb, nid, ply + 1))
        else:
            if cands and total >= config.OPENING_MIN_GAMES:
                replies = opponent_replies(cands, total, float(payload.get("coverage") or config.OPENING_COVERAGE))
                items = [(r["uci"], r["games"] / total, r["games"]) for r in replies]
            elif not use_explorer or (not cands and ply < 8):
                used_engine_only = True
                ev = cached_eval(conn, engine, b, nodes_limit)
                items = [(ev.best, None, None)] if ev.best else []
                if ev.pv2 and ev.best:
                    gap = _mover_cp(ev, b.turn) - _cp(ev.cp2, ev.mate2, b.turn)
                    if gap <= 60:
                        items.append((ev.pv2[0], None, None))
            else:
                items = []  # τέλος θεωρίας: λίγες παρτίδες
            for uci, freq, games in items:
                m = _legal(b, uci)
                if not m:
                    continue
                nid, new = _insert_node(conn, opening_id, pid, ply + 1, b, m, False, freq, games)
                nb = b.copy(stack=False)
                nb.push(m)
                if new:
                    count += 1
                    if not _pos_seen(conn, opening_id, nb.epd()):
                        queue.append((nb, nid, ply + 1))
        if progress:
            progress(min(0.99, count / max_nodes))
    src = "engine" if not use_explorer else ("explorer+engine" if used_engine_only else "explorer")
    conn.execute("UPDATE openings SET status='ready', source=?, message=? WHERE id=?",
                 (src, f"{count} nodes", opening_id))
    # Κάρτες επανάληψης για όσους έχουν το άνοιγμα στη λίστα τους
    for r in conn.execute("SELECT user_id FROM user_openings WHERE opening_id=?", (opening_id,)).fetchall():
        create_cards(conn, r[0], opening_id)
    if progress:
        progress(1.0)
    return count


# ---------------------------------------------------------------- εισαγωγή PGN / Lichess study

def import_pgn_tree(conn: sqlite3.Connection, opening_id: int, text: str, user_color: chess.Color) -> int:
    """Εισάγει δέντρο από PGN με παραλλαγές και σχόλια. Για τις δικές σου κινήσεις κρατάει την πρώτη."""
    count = 0
    root_epd = None

    def walk(node: chess.pgn.GameNode, parent_id: int | None, board: chess.Board):
        nonlocal count, root_epd
        variations = node.variations
        if board.turn == user_color:
            variations = variations[:1]
        for var in variations:
            m = var.move
            if m not in board.legal_moves:
                continue
            nid, new = _insert_node(conn, opening_id, parent_id, board.ply() + 1, board, m,
                                    board.turn == user_color, comment=(var.comment or "").strip() or None)
            if new:
                count += 1
            nb = board.copy(stack=False)
            nb.push(m)
            if root_epd is None:
                root_epd = nb.epd()
            walk(var, nid, nb)

    for pgn in split_pgns(text):
        g = chess.pgn.read_game(io.StringIO(pgn))
        if g is None:
            continue
        walk(g, None, g.board())
    conn.execute("UPDATE openings SET root_epd=COALESCE(root_epd, ?), status='ready', message=? WHERE id=?",
                 (root_epd, f"{count} nodes", opening_id))
    return count


STUDY_RE = re.compile(r"lichess\.org/study/([A-Za-z0-9]{8})")


def fetch_study(url_or_id: str) -> str:
    m = STUDY_RE.search(url_or_id)
    sid = m.group(1) if m else url_or_id.strip()
    headers = {"User-Agent": config.HTTP_USER_AGENT}
    if config.LICHESS_TOKEN:
        headers["Authorization"] = f"Bearer {config.LICHESS_TOKEN}"
    r = httpx.get(f"https://lichess.org/api/study/{sid}.pgn", headers=headers, timeout=60,
                  params={"comments": "true", "variations": "true", "clocks": "false"})
    r.raise_for_status()
    return r.text


# ---------------------------------------------------------------- κάρτες επανάληψης

def create_cards(conn: sqlite3.Connection, user_id: int, opening_id: int) -> int:
    nodes = conn.execute(
        "SELECT id, fen_before, move_uci FROM opening_nodes WHERE opening_id=? AND is_user_move=1", (opening_id,)
    ).fetchall()
    n = 0
    for nd in nodes:
        n += srs.ensure_card(conn, user_id, "opening", str(nd["id"]), nd["fen_before"] + " 0 1", nd["move_uci"])
    return n


def tree(conn: sqlite3.Connection, opening_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT id, parent_id, ply, fen_before, fen_after, move_uci, move_san, is_user_move, frequency, games,"
        " comment, explanation FROM opening_nodes WHERE opening_id=? ORDER BY ply, COALESCE(frequency,1) DESC, id",
        (opening_id,))]


# ---------------------------------------------------------------- έλεγχος παρτίδων

def check_game(conn: sqlite3.Connection, game_id: int) -> list[dict]:
    """Όταν σε μια παρτίδα βγεις από το ρεπερτόριο, η θέση μπαίνει αμέσως στην επανάληψη."""
    g = conn.execute("SELECT id, user_id, user_color FROM games WHERE id=?", (game_id,)).fetchone()
    if not g:
        return []
    moves = conn.execute("SELECT ply, color, san, uci, fen_before FROM moves WHERE game_id=? ORDER BY ply",
                         (game_id,)).fetchall()
    if not moves:
        return []
    reps = conn.execute(
        "SELECT o.* FROM user_openings uo JOIN openings o ON o.id = uo.opening_id "
        "WHERE uo.user_id=? AND o.color=? AND o.status='ready'", (g["user_id"], g["user_color"])
    ).fetchall()
    out = []
    epds = [board_from_epd(m["fen_before"]).epd() for m in moves]
    last = board_from_epd(moves[-1]["fen_before"])
    last.push_uci(moves[-1]["uci"])
    all_positions = set(epds) | {last.epd()}
    for op in reps:
        root = op["root_epd"]
        if root and root not in all_positions:
            continue  # η παρτίδα δεν πέρασε από τη ρίζα του ρεπερτορίου (άλλο άνοιγμα)
        inside = root is None
        for m, e in zip(moves, epds):
            if not inside:
                if e == root:
                    inside = True
                else:
                    continue
            nodes = conn.execute(
                "SELECT id, move_uci, move_san, is_user_move FROM opening_nodes WHERE opening_id=? AND fen_before=?",
                (op["id"], e)).fetchall()
            if not nodes:
                break  # τέλος του ρεπερτορίου
            if any(n["move_uci"] == m["uci"] for n in nodes):
                continue
            user_turn = m["color"] == g["user_color"]
            expected = nodes[0] if user_turn else None
            dev = {"opening_id": op["id"], "ply": m["ply"], "who": "user" if user_turn else "opponent",
                   "played_san": m["san"], "expected_san": expected["move_san"] if expected else None,
                   "node_id": expected["id"] if expected else None}
            conn.execute(
                "INSERT OR REPLACE INTO repertoire_deviations(user_id, opening_id, game_id, ply, who, played_san,"
                " expected_san, node_id) VALUES(?,?,?,?,?,?,?,?)",
                (g["user_id"], op["id"], game_id, dev["ply"], dev["who"], dev["played_san"],
                 dev["expected_san"], dev["node_id"]),
            )
            if user_turn and expected:
                srs.ensure_card(conn, g["user_id"], "opening", str(expected["id"]), e + " 0 1", expected["move_uci"])
                srs.make_due_now(conn, g["user_id"], "opening", str(expected["id"]))
            out.append(dev)
            break
    return out
