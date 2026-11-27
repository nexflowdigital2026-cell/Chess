"""Stockfish μέσω python-chess, με cache αξιολογήσεων ανά θέση (EPD)."""
import logging
import sqlite3
import threading
from dataclasses import dataclass

import chess
import chess.engine

from . import config

log = logging.getLogger(__name__)

MATE_CP = 10000


def epd(board: chess.Board) -> str:
    return board.epd()


@dataclass
class Eval:
    cp: int | None
    mate: int | None
    pv1: list[str]
    cp2: int | None = None
    mate2: int | None = None
    pv2: list[str] | None = None
    depth: int | None = None
    nodes: int = 0

    @property
    def best(self) -> str | None:
        return self.pv1[0] if self.pv1 else None


def terminal_eval(board: chess.Board) -> Eval | None:
    """Αξιολόγηση θέσης που έχει τελειώσει (ματ / πατ / ισοπαλία)."""
    if board.is_checkmate():
        return Eval(cp=-MATE_CP if board.turn == chess.WHITE else MATE_CP, mate=None, pv1=[])
    if board.is_stalemate() or board.is_insufficient_material():
        return Eval(cp=0, mate=None, pv1=[])
    return None


def _score(info) -> tuple[int | None, int | None]:
    s = info["score"].white()
    if s.is_mate():
        return None, s.mate()
    return s.score(), None


class Engine:
    """Μία διεργασία Stockfish, ασφαλής για χρήση από πολλά νήματα (με lock)."""

    def __init__(self, threads: int, hash_mb: int, path: str | None = None):
        self.threads = threads
        self.hash_mb = hash_mb
        self.path = path or config.STOCKFISH_PATH
        self._engine: chess.engine.SimpleEngine | None = None
        self._lock = threading.Lock()

    def _get(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            self._engine = chess.engine.SimpleEngine.popen_uci(self.path)
            self._engine.configure({"Threads": self.threads, "Hash": self.hash_mb})
        return self._engine

    def _reset(self) -> None:
        try:
            if self._engine is not None:
                self._engine.quit()
        except Exception:  # noqa: BLE001
            pass
        self._engine = None

    def close(self) -> None:
        with self._lock:
            self._reset()

    def analyse(self, board: chess.Board, nodes: int, multipv: int = 2) -> Eval:
        term = terminal_eval(board)
        if term:
            return term
        with self._lock:
            for attempt in range(2):
                try:
                    eng = self._get()
                    if "UCI_LimitStrength" in eng.options:
                        eng.configure({"UCI_LimitStrength": False})
                    infos = eng.analyse(board, chess.engine.Limit(nodes=nodes), multipv=multipv)
                    break
                except (chess.engine.EngineTerminatedError, chess.engine.EngineError, BrokenPipeError):
                    log.exception("Stockfish crashed, restarting")
                    self._reset()
                    if attempt:
                        raise
        if isinstance(infos, dict):
            infos = [infos]
        cp, mate = _score(infos[0])
        ev = Eval(
            cp=cp,
            mate=mate,
            pv1=[m.uci() for m in infos[0].get("pv", [])],
            depth=infos[0].get("depth"),
            nodes=nodes,
        )
        if len(infos) > 1 and infos[1].get("pv"):
            ev.cp2, ev.mate2 = _score(infos[1])
            ev.pv2 = [m.uci() for m in infos[1]["pv"]]
        return ev

    def play(self, board: chess.Board, elo: int | None = None, movetime: float = 0.5,
             nodes: int | None = None) -> chess.Move:
        with self._lock:
            for attempt in range(2):
                try:
                    eng = self._get()
                    opts = {}
                    if "UCI_LimitStrength" in eng.options:
                        opts["UCI_LimitStrength"] = elo is not None
                        if elo is not None:
                            o = eng.options["UCI_Elo"]
                            opts["UCI_Elo"] = max(o.min or 0, min(o.max or 4000, int(elo)))
                    if opts:
                        eng.configure(opts)
                    limit = chess.engine.Limit(nodes=nodes) if nodes else chess.engine.Limit(time=movetime)
                    res = eng.play(board, limit)
                    return res.move
                except (chess.engine.EngineTerminatedError, chess.engine.EngineError, BrokenPipeError):
                    log.exception("Stockfish crashed, restarting")
                    self._reset()
                    if attempt:
                        raise
        raise RuntimeError("unreachable")


def cached_eval(conn: sqlite3.Connection, engine: Engine, board: chess.Board, nodes: int) -> Eval:
    """Αξιολόγηση από την cache, αλλιώς Stockfish. Κάθε θέση αναλύεται μία φορά."""
    term = terminal_eval(board)
    if term:
        return term
    key = epd(board)
    r = conn.execute("SELECT * FROM evals WHERE fen=? AND nodes>=?", (key, nodes)).fetchone()
    if r:
        return Eval(
            cp=r["cp"], mate=r["mate"], pv1=(r["pv1"] or "").split(),
            cp2=r["cp2"], mate2=r["mate2"], pv2=(r["pv2"] or "").split() or None,
            depth=r["depth"], nodes=r["nodes"],
        )
    ev = engine.analyse(board, nodes)
    conn.execute(
        "INSERT OR REPLACE INTO evals(fen, nodes, depth, cp, mate, pv1, cp2, mate2, pv2) VALUES(?,?,?,?,?,?,?,?,?)",
        (key, nodes, ev.depth, ev.cp, ev.mate, " ".join(ev.pv1), ev.cp2, ev.mate2,
         " ".join(ev.pv2) if ev.pv2 else None),
    )
    return ev


def pv_san(board: chess.Board, pv: list[str] | None, limit: int = 8) -> str:
    """Μετατρέπει μια γραμμή UCI σε SAN με αριθμούς κινήσεων."""
    if not pv:
        return ""
    b = board.copy(stack=False)
    out = []
    for i, u in enumerate(pv[:limit]):
        try:
            m = chess.Move.from_uci(u)
            if m not in b.legal_moves:
                break
            if b.turn == chess.WHITE:
                out.append(f"{b.fullmove_number}. {b.san(m)}")
            else:
                prefix = f"{b.fullmove_number}... " if i == 0 else ""
                out.append(prefix + b.san(m))
            b.push(m)
        except ValueError:
            break
    return " ".join(out)


_api_engine: Engine | None = None
_api_lock = threading.Lock()


def api_engine() -> Engine:
    """Μικρή μηχανή για το API (bots, γρήγορες αναλύσεις)."""
    global _api_engine
    with _api_lock:
        if _api_engine is None:
            _api_engine = Engine(config.API_THREADS, config.API_HASH_MB)
        return _api_engine
