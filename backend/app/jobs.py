"""Ουρά εργασιών σε πίνακα της SQLite και ο worker που τις εκτελεί μία-μία."""
import json
import logging
import signal
import sqlite3
import time
import traceback

from . import config, db

log = logging.getLogger(__name__)

# Μεγαλύτερη προτεραιότητα εκτελείται πρώτη
PRIORITY = {"sync": 5, "build_opening": 6, "analyze": 1, "import_openings": 20, "import_puzzles": 0}


def enqueue(conn: sqlite3.Connection, kind: str, payload: dict, user_id: int | None = None,
            priority: int | None = None) -> int:
    p = json.dumps(payload, sort_keys=True)
    existing = conn.execute(
        "SELECT id FROM jobs WHERE kind=? AND payload=? AND status IN ('queued','running')", (kind, p)
    ).fetchone()
    if existing:
        if priority is not None:
            conn.execute("UPDATE jobs SET priority=MAX(priority, ?) WHERE id=?", (priority, existing[0]))
        return existing[0]
    cur = conn.execute(
        "INSERT INTO jobs(user_id, kind, payload, priority) VALUES(?,?,?,?)",
        (user_id, kind, p, PRIORITY.get(kind, 0) if priority is None else priority),
    )
    if kind == "analyze":
        conn.execute("UPDATE games SET analysis_status='queued' WHERE id=? AND analysis_status!='done'",
                     (payload["game_id"],))
    return cur.lastrowid


def enqueue_analysis(conn: sqlite3.Connection, user_id: int, game_ids: list[int], priority: int = 1) -> None:
    for gid in game_ids:
        enqueue(conn, "analyze", {"game_id": gid}, user_id, priority)


def claim(conn: sqlite3.Connection) -> dict | None:
    r = conn.execute(
        "UPDATE jobs SET status='running', started_at=datetime('now') WHERE id = ("
        " SELECT id FROM jobs WHERE status='queued' ORDER BY priority DESC, id LIMIT 1"
        ") RETURNING *"
    ).fetchone()
    return dict(r) if r else None


class Worker:
    def __init__(self, conn: sqlite3.Connection | None = None, engine=None):
        from .engine import Engine

        self.conn = conn or db.connect()
        self.engine = engine or Engine(config.WORKER_THREADS, config.WORKER_HASH_MB)
        self.running = True

    def _progress(self, job_id: int):
        last = [0.0]

        def cb(p: float):
            now = time.time()
            if now - last[0] > 1 or p >= 1:
                last[0] = now
                self.conn.execute("UPDATE jobs SET progress=? WHERE id=?", (round(p, 3), job_id))

        return cb

    def handle(self, job: dict) -> str | None:
        from . import analysis, openings, puzzles, sync

        payload = json.loads(job["payload"])
        kind = job["kind"]
        user = db.one(self.conn, "SELECT * FROM users WHERE id=?", (job["user_id"],)) if job["user_id"] else None
        if kind == "sync":
            src = payload["source"]
            fn = sync.sync_chesscom if src == "chesscom" else sync.sync_lichess
            ids = fn(self.conn, user, self._progress(job["id"]))
            if config.AUTO_ANALYZE and ids:
                # Οι νεότερες παρτίδες πρώτα
                newest = db.all_(self.conn, f"SELECT id FROM games WHERE id IN ({','.join('?' * len(ids))}) "
                                 "ORDER BY played_at DESC", ids)
                for n, r in enumerate(newest):
                    enqueue(self.conn, "analyze", {"game_id": r["id"]}, user["id"], 2 if n < 20 else 1)
            return f"{len(ids)} new games"
        if kind == "analyze":
            gid = payload["game_id"]
            g = db.one(self.conn, "SELECT id, analysis_status FROM games WHERE id=?", (gid,))
            if not g:
                return "game deleted"
            self.conn.execute("UPDATE games SET analysis_status='running' WHERE id=?", (gid,))
            try:
                res = analysis.analyze_game(self.conn, self.engine, gid, progress=self._progress(job["id"]))
            except Exception:
                self.conn.execute("UPDATE games SET analysis_status='error' WHERE id=?", (gid,))
                raise
            puzzles.create_game_puzzles(self.conn, self.engine, gid)
            openings.check_game(self.conn, gid)
            return f"accuracy {res['accuracy_white']} / {res['accuracy_black']}"
        if kind == "import_openings":
            from .openings import download_opening_names

            return f"{download_opening_names(self.conn)} opening names"
        if kind == "import_puzzles":
            n = puzzles.import_lichess(self.conn, payload.get("source") or puzzles.PUZZLE_DB_URL,
                                       int(payload.get("limit") or config.PUZZLE_LIMIT))
            self.conn.execute("DELETE FROM settings WHERE key='puzzle_themes'")
            return f"{n} puzzles"
        if kind == "build_opening":
            openings.build_tree(self.conn, self.engine, payload["opening_id"], payload,
                                progress=self._progress(job["id"]))
            return "ok"
        raise ValueError(f"unknown job kind {kind}")

    def bootstrap(self) -> None:
        """Πρώτη εκκίνηση: ονόματα ανοιγμάτων και βάση puzzles (ανοιχτά δεδομένα Lichess, CC0)."""
        if not db.scalar(self.conn, "SELECT 1 FROM opening_names LIMIT 1"):
            enqueue(self.conn, "import_openings", {}, None, priority=20)
        if config.AUTO_IMPORT_PUZZLES and not db.scalar(self.conn, "SELECT 1 FROM puzzles WHERE source='lichess' LIMIT 1"):
            enqueue(self.conn, "import_puzzles", {"limit": config.PUZZLE_LIMIT}, None, priority=0)

    def schedule_syncs(self) -> None:
        """Αυτόματο sync νέων παρτίδων (κάθε ώρα από προεπιλογή)."""
        users = db.all_(self.conn, "SELECT id, chesscom_username, lichess_username FROM users")
        for u in users:
            for src, field in (("chesscom", "chesscom_username"), ("lichess", "lichess_username")):
                if u[field]:
                    enqueue(self.conn, "sync", {"source": src}, u["id"])

    def run_once(self) -> bool:
        job = claim(self.conn)
        if not job:
            return False
        log.info("job %s %s %s", job["id"], job["kind"], job["payload"])
        try:
            msg = self.handle(job)
            self.conn.execute(
                "UPDATE jobs SET status='done', progress=1, message=?, finished_at=datetime('now') WHERE id=?",
                (msg, job["id"]),
            )
        except Exception as e:  # noqa: BLE001
            log.error("job %s failed: %s", job["id"], traceback.format_exc())
            self.conn.execute(
                "UPDATE jobs SET status='error', message=?, finished_at=datetime('now') WHERE id=?",
                (str(e)[:500], job["id"]),
            )
        return True

    def run(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        self.conn.execute("UPDATE jobs SET status='queued' WHERE status='running'")
        self.conn.execute("UPDATE games SET analysis_status='queued' WHERE analysis_status='running'")
        # Καθαρισμός παλιών ολοκληρωμένων εργασιών
        self.conn.execute("DELETE FROM jobs WHERE status='done' AND finished_at < datetime('now','-7 days')")
        self.bootstrap()
        last_sync = 0.0
        while self.running:
            if config.SYNC_INTERVAL_MIN > 0 and time.time() - last_sync > config.SYNC_INTERVAL_MIN * 60:
                last_sync = time.time()
                try:
                    self.schedule_syncs()
                except Exception:  # noqa: BLE001
                    log.exception("schedule_syncs failed")
            if not self.run_once():
                time.sleep(1)
        self.engine.close()
