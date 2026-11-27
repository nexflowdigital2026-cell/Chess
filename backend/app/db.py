"""Σύνδεση με την SQLite. Μία σύνδεση ανά αίτημα / ανά νήμα."""
import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterable

from . import config

_SCHEMA = os.path.join(os.path.dirname(__file__), "schema.sql")


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init(path: str | None = None) -> None:
    conn = connect(path)
    with open(_SCHEMA, encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.close()


def get_db():
    """FastAPI dependency."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def tx(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def row(r: sqlite3.Row | None) -> dict | None:
    return dict(r) if r is not None else None


def rows(rs: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rs]


def one(conn: sqlite3.Connection, sql: str, params: Any = ()) -> dict | None:
    return row(conn.execute(sql, params).fetchone())


def all_(conn: sqlite3.Connection, sql: str, params: Any = ()) -> list[dict]:
    return rows(conn.execute(sql, params).fetchall())


def scalar(conn: sqlite3.Connection, sql: str, params: Any = ()) -> Any:
    r = conn.execute(sql, params).fetchone()
    return r[0] if r is not None else None


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    v = scalar(conn, "SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(v) if v is not None else default


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value)),
    )
