"""Spaced repetition με τον αλγόριθμο FSRS (βιβλιοθήκη py-fsrs)."""
import json
import sqlite3
from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler

_scheduler = Scheduler(desired_retention=0.9, enable_fuzzing=True)

NEW_PER_DAY = {"opening": 15, "blunder": 10, "puzzle": 10}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def ensure_card(conn: sqlite3.Connection, user_id: int, kind: str, ref: str, fen: str, answer_uci: str) -> int:
    card = Card()
    cur = conn.execute(
        "INSERT OR IGNORE INTO review_cards(user_id, kind, ref, fen, answer_uci, fsrs, due) VALUES(?,?,?,?,?,?,?)",
        (user_id, kind, ref, fen, answer_uci, json.dumps(card.to_dict()), _fmt(_now())),
    )
    return cur.rowcount


def make_due_now(conn: sqlite3.Connection, user_id: int, kind: str, ref: str) -> None:
    conn.execute("UPDATE review_cards SET due=? WHERE user_id=? AND kind=? AND ref=?",
                 (_fmt(_now()), user_id, kind, ref))


def due_cards(conn: sqlite3.Connection, user_id: int, kind: str, limit: int = 50,
              opening_id: int | None = None) -> list[dict]:
    """Κάρτες για σήμερα: όσες έχουν επανάληψη + λίγες καινούργιες ανά ημέρα."""
    now = _fmt(_now())
    join, where, params = "", "", [user_id, kind, now]
    if kind == "opening":
        join = "JOIN opening_nodes n ON n.id = CAST(c.ref AS INTEGER)"
        if opening_id:
            where = " AND n.opening_id = ?"
            params.append(opening_id)
    order = "n.ply" if kind == "opening" else "c.id"
    reviews = conn.execute(
        f"SELECT c.* FROM review_cards c {join} WHERE c.user_id=? AND c.kind=? AND c.reps>0 AND c.due<=?{where} "
        f"ORDER BY c.due LIMIT ?", params + [limit]).fetchall()
    new_today = conn.execute(
        "SELECT COUNT(*) FROM attempts WHERE user_id=? AND kind=? AND date(created_at)=date('now') "
        "AND json_extract(extra,'$.new')=1", (user_id, f"review:{kind}")).fetchone()[0]
    budget = max(0, NEW_PER_DAY.get(kind, 10) - new_today)
    new = conn.execute(
        f"SELECT c.* FROM review_cards c {join} WHERE c.user_id=? AND c.kind=? AND c.reps=0 AND c.due<=?{where} "
        f"ORDER BY {order}, c.id LIMIT ?", params + [min(budget, limit)]).fetchall() if budget else []
    return [dict(r) for r in reviews] + [dict(r) for r in new]


def due_count(conn: sqlite3.Connection, user_id: int, kind: str) -> int:
    return len(due_cards(conn, user_id, kind, limit=500))


def review(conn: sqlite3.Connection, card_id: int, user_id: int, correct: bool, time_ms: int | None = None,
           rating: int | None = None) -> dict:
    r = conn.execute("SELECT * FROM review_cards WHERE id=? AND user_id=?", (card_id, user_id)).fetchone()
    if not r:
        raise KeyError("card not found")
    card = Card.from_dict(json.loads(r["fsrs"]))
    if rating is None:
        if not correct:
            rating = 1
        elif time_ms is not None and time_ms < 4000:
            rating = 4 if r["reps"] >= 2 else 3
        else:
            rating = 3
    card, _ = _scheduler.review_card(card, Rating(rating), _now())
    conn.execute(
        "UPDATE review_cards SET fsrs=?, due=?, reps=reps+1, lapses=lapses+? WHERE id=?",
        (json.dumps(card.to_dict()), _fmt(card.due), 0 if correct else 1, card_id),
    )
    conn.execute(
        "INSERT INTO attempts(user_id, kind, ref, correct, time_ms, extra) VALUES(?,?,?,?,?,?)",
        (user_id, f"review:{r['kind']}", r["ref"], int(correct), time_ms, json.dumps({"new": int(r["reps"] == 0)})),
    )
    return {"due": _fmt(card.due), "rating": rating}
