"""Εισαγωγή παρτίδων από Chess.com (PubAPI, μηνιαία αρχεία) και Lichess."""
import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone

import httpx

from . import config
from .pgn import game_row, insert_game, split_pgns

log = logging.getLogger(__name__)


def _client() -> httpx.Client:
    return httpx.Client(timeout=60, headers={"User-Agent": config.HTTP_USER_AGENT}, follow_redirects=True)


def _get(client: httpx.Client, url: str, **kw) -> httpx.Response:
    """GET με σεβασμό στα όρια ρυθμού (429 → αναμονή και ξανά)."""
    for attempt in range(4):
        r = client.get(url, **kw)
        if r.status_code == 429:
            time.sleep(60 if attempt else 10)
            continue
        return r
    return r


def _usernames(user: dict) -> list[str]:
    return [u for u in (user.get("chesscom_username"), user.get("lichess_username")) if u]


def sync_chesscom(conn: sqlite3.Connection, user: dict, progress=None) -> list[int]:
    """Κατεβάζει τα μηνιαία αρχεία που λείπουν, και πάντα τον τρέχοντα μήνα."""
    username = (user.get("chesscom_username") or "").strip().lower()
    if not username:
        return []
    new_ids: list[int] = []
    with _client() as client:
        r = _get(client, f"https://api.chess.com/pub/player/{username}/games/archives")
        if r.status_code == 404:
            raise ValueError(f"Chess.com user '{username}' not found")
        r.raise_for_status()
        archives = r.json().get("archives", [])
        done = {row["archive"]: row["value"] for row in conn.execute(
            "SELECT archive, value FROM sync_state WHERE user_id=? AND source='chesscom'", (user["id"],))}
        first_sync = not done
        # Από το πιο πρόσφατο προς το παλαιότερο, ώστε να έρθουν πρώτα οι νέες παρτίδες
        todo = [a for a in reversed(archives) if a not in done or done[a] == "open"]
        if first_sync:
            todo = todo[:12]
        current = datetime.now(timezone.utc).strftime("/%Y/%m")
        for idx, url in enumerate(todo):
            headers = {}
            resp = _get(client, url, headers=headers)
            if resp.status_code != 200:
                log.warning("chess.com archive %s → %s", url, resp.status_code)
                continue
            for gm in resp.json().get("games", []):
                if gm.get("rules", "chess") != "chess" or not gm.get("pgn"):
                    continue
                color = None
                if gm.get("white", {}).get("username", "").lower() == username:
                    color = "white"
                elif gm.get("black", {}).get("username", "").lower() == username:
                    color = "black"
                row = game_row(gm["pgn"], _usernames(user), "chesscom",
                               source_id=gm.get("uuid") or gm.get("url"), url=gm.get("url"), user_color=color)
                if not row:
                    continue
                if gm.get("time_class"):
                    row["time_class"] = gm["time_class"]
                gid = insert_game(conn, user["id"], row)
                if gid:
                    new_ids.append(gid)
            state = "open" if url.endswith(current) else "done"
            conn.execute(
                "INSERT INTO sync_state(user_id, source, archive, value) VALUES(?,?,?,?) "
                "ON CONFLICT(user_id, source, archive) DO UPDATE SET value=excluded.value, synced_at=datetime('now')",
                (user["id"], "chesscom", url, state),
            )
            if progress:
                progress((idx + 1) / max(1, len(todo)))
            if len(new_ids) >= config.SYNC_MAX_GAMES and first_sync:
                break
            time.sleep(0.5)
        # Αρχεία που δεν επεξεργαστήκαμε στην πρώτη φορά σημαδεύονται ώστε να μην ξανακατέβουν
        if first_sync:
            for url in archives:
                if url not in todo:
                    conn.execute(
                        "INSERT OR IGNORE INTO sync_state(user_id, source, archive, value) VALUES(?,?,?,?)",
                        (user["id"], "chesscom", url, "skipped"),
                    )
    return new_ids


def sync_lichess(conn: sqlite3.Connection, user: dict, progress=None) -> list[int]:
    username = (user.get("lichess_username") or "").strip()
    if not username:
        return []
    since = conn.execute(
        "SELECT value FROM sync_state WHERE user_id=? AND source='lichess' AND archive='since'", (user["id"],)
    ).fetchone()
    params = {"clocks": "true", "opening": "true", "pgnInJson": "true", "max": str(config.SYNC_MAX_GAMES)}
    if since:
        params["since"] = since[0]
    headers = {"Accept": "application/x-ndjson"}
    if config.LICHESS_TOKEN:
        headers["Authorization"] = f"Bearer {config.LICHESS_TOKEN}"
    new_ids: list[int] = []
    newest = int(since[0]) if since else 0
    with _client() as client:
        with client.stream("GET", f"https://lichess.org/api/games/user/{username}", params=params,
                           headers=headers, timeout=300) as r:
            if r.status_code == 404:
                raise ValueError(f"Lichess user '{username}' not found")
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.strip():
                    continue
                gm = json.loads(line)
                if gm.get("variant", "standard") not in ("standard", "fromPosition") or not gm.get("pgn"):
                    continue
                newest = max(newest, int(gm.get("createdAt", 0)) + 1)
                color = None
                for c in ("white", "black"):
                    if gm.get("players", {}).get(c, {}).get("user", {}).get("name", "").lower() == username.lower():
                        color = c
                row = game_row(gm["pgn"], _usernames(user), "lichess", source_id=gm["id"],
                               url=f"https://lichess.org/{gm['id']}", user_color=color)
                if not row:
                    continue
                if gm.get("speed") in ("bullet", "blitz", "rapid", "classical", "correspondence"):
                    row["time_class"] = "daily" if gm["speed"] == "correspondence" else gm["speed"]
                gid = insert_game(conn, user["id"], row)
                if gid:
                    new_ids.append(gid)
    if newest:
        conn.execute(
            "INSERT INTO sync_state(user_id, source, archive, value) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id, source, archive) DO UPDATE SET value=excluded.value, synced_at=datetime('now')",
            (user["id"], "lichess", "since", str(newest)),
        )
    if progress:
        progress(1.0)
    return new_ids


LICHESS_GAME = re.compile(r"lichess\.org/(?:game/export/)?([A-Za-z0-9]{8})")
CHESSCOM_GAME = re.compile(r"chess\.com/(?:game/)?(?:live|daily)/(?:game/)?(\d+)")


def import_text(conn: sqlite3.Connection, user: dict, text: str) -> list[int]:
    """Επικόλληση PGN (μία ή πολλές παρτίδες) ή link παρτίδας."""
    text = text.strip()
    m = LICHESS_GAME.search(text)
    if m and not text.startswith("["):
        with _client() as client:
            r = _get(client, f"https://lichess.org/game/export/{m.group(1)}",
                     params={"clocks": "true", "opening": "true"})
            r.raise_for_status()
            row = game_row(r.text, _usernames(user), "lichess", source_id=m.group(1),
                           url=f"https://lichess.org/{m.group(1)}")
        if not row:
            raise ValueError("invalid_pgn")
        gid = insert_game(conn, user["id"], row)
        if gid is None:
            gid = conn.execute("SELECT id FROM games WHERE user_id=? AND source='lichess' AND source_id=?",
                               (user["id"], m.group(1))).fetchone()[0]
        return [gid]
    m = CHESSCOM_GAME.search(text)
    if m and not text.startswith("["):
        r = conn.execute("SELECT id FROM games WHERE user_id=? AND url LIKE ?",
                         (user["id"], f"%{m.group(1)}%")).fetchone()
        if r:
            return [r[0]]
        raise ValueError("chesscom_link_not_synced")
    ids = []
    for pgn in split_pgns(text):
        row = game_row(pgn, _usernames(user), "pgn")
        if row:
            gid = insert_game(conn, user["id"], row)
            if gid is None:
                gid = conn.execute("SELECT id FROM games WHERE user_id=? AND source='pgn' AND source_id=?",
                                   (user["id"], row["source_id"])).fetchone()[0]
            ids.append(gid)
    if not ids:
        raise ValueError("invalid_pgn")
    return ids
