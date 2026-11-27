"""Ημερήσιο πλάνο: 3–5 εργασίες από τις αδυναμίες του report και τις επαναλήψεις."""
import json
import sqlite3
from datetime import date

from . import puzzles, srs
from . import report as report_mod

THEME_TO_LICHESS = {
    "fork": "fork", "pin": "pin", "skewer": "skewer", "discovered": "discoveredAttack", "mate": "mateIn2",
    "hanging": "hangingPiece", "promotion": "promotion", "trapped": "trappedPiece",
}


def _done_today(conn: sqlite3.Connection, user_id: int, kind_like: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM attempts WHERE user_id=? AND kind LIKE ? AND date(created_at)=date('now')",
                        (user_id, kind_like)).fetchone()[0]


def generate(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    tasks: list[dict] = [{"id": "daily", "type": "daily_puzzle", "target": 1, "kind": "daily"}]
    due_open = srs.due_count(conn, user_id, "opening")
    if due_open:
        tasks.append({"id": "openings", "type": "opening_review", "target": min(10, due_open), "kind": "review:opening"})
    due_bl = srs.due_count(conn, user_id, "blunder")
    rep = report_mod.build(conn, user_id, limit=50)
    weak = report_mod.weaknesses(rep)
    if due_bl:
        tasks.append({"id": "blunders", "type": "blunder_review", "target": min(5, due_bl), "kind": "review:blunder"})
    if "conversion" in weak and rep["conversion"]["failed"]:
        tasks.append({"id": "conversion", "type": "conversion", "target": 1, "kind": "conversion"})
    tac = next((w.split(":")[1] for w in weak if w.startswith("tactic:")), None)
    if tac and tac in THEME_TO_LICHESS:
        tasks.append({"id": "theme", "type": "theme_puzzles", "target": 5, "kind": "puzzle",
                      "theme": THEME_TO_LICHESS[tac]})
    elif len(tasks) < 4:
        tasks.append({"id": "puzzles", "type": "puzzles", "target": 10, "kind": "puzzle"})
    if "clock" in weak and len(tasks) < 5:
        tasks.append({"id": "sparring", "type": "sparring", "target": 1, "kind": "sparring"})
    phase = next((w.split(":")[1] for w in weak if w.startswith("phase:")), None)
    if phase == "endgame" and len(tasks) < 5 and rep.get("conversion", {}).get("failed"):
        if not any(t["type"] == "conversion" for t in tasks):
            tasks.append({"id": "conversion", "type": "conversion", "target": 1, "kind": "conversion"})
    return tasks[:5]


def today(conn: sqlite3.Connection, user_id: int) -> dict:
    day = date.today().isoformat()
    r = conn.execute("SELECT tasks FROM daily_plans WHERE user_id=? AND day=?", (user_id, day)).fetchone()
    if r:
        tasks = json.loads(r[0])
    else:
        tasks = generate(conn, user_id)
        conn.execute("INSERT OR REPLACE INTO daily_plans(user_id, day, tasks) VALUES(?,?,?)",
                     (user_id, day, json.dumps(tasks)))
    for t in tasks:
        if t["type"] == "daily_puzzle":
            t["progress"] = 1 if puzzles.daily_puzzle(conn, user_id) and _done_today(conn, user_id, "daily") else 0
        else:
            t["progress"] = min(t["target"], _done_today(conn, user_id, t["kind"]))
        t["done"] = t["progress"] >= t["target"]
    return {"day": day, "tasks": tasks}
