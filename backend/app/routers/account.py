"""Λογαριασμοί και οθόνη admin."""
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from .. import config, jobs, llm
from ..auth import (COOKIE, admin_user, create_session, current_user, hash_password, new_invite_code,
                    public_user, verify_password)
from ..db import all_, get_db, one, scalar

router = APIRouter(prefix="/api")


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = ""
    invite: str | None = None
    lang: str = "el"


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=config.COOKIE_SECURE,
                    max_age=config.SESSION_DAYS * 86400, path="/")


@router.get("/auth/status")
def status(conn: sqlite3.Connection = Depends(get_db)):
    return {"needs_setup": scalar(conn, "SELECT COUNT(*) FROM users") == 0, "llm": llm.available()}


@router.post("/auth/setup")
def setup(body: Credentials, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    """Ο πρώτος λογαριασμός γίνεται admin, χωρίς πρόσκληση και χωρίς όριο κόστους."""
    if scalar(conn, "SELECT COUNT(*) FROM users"):
        raise HTTPException(400, "already_setup")
    cur = conn.execute(
        "INSERT INTO users(email, name, password_hash, is_admin, lang, monthly_limit_usd) VALUES(?,?,?,1,?,NULL)",
        (body.email.strip(), body.name.strip(), hash_password(body.password), body.lang))
    _set_cookie(response, create_session(conn, cur.lastrowid))
    return public_user(one(conn, "SELECT * FROM users WHERE id=?", (cur.lastrowid,)))


@router.post("/auth/register")
def register(body: Credentials, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    inv = one(conn, "SELECT * FROM invites WHERE code=? AND used_by IS NULL", ((body.invite or "").strip(),))
    if not inv:
        raise HTTPException(400, "invalid_invite")
    if one(conn, "SELECT id FROM users WHERE email=?", (body.email.strip(),)):
        raise HTTPException(400, "email_taken")
    cur = conn.execute(
        "INSERT INTO users(email, name, password_hash, lang, monthly_limit_usd) VALUES(?,?,?,?,?)",
        (body.email.strip(), body.name.strip(), hash_password(body.password), body.lang,
         config.DEFAULT_MONTHLY_LIMIT_USD))
    conn.execute("UPDATE invites SET used_by=?, used_at=datetime('now') WHERE code=?", (cur.lastrowid, inv["code"]))
    _set_cookie(response, create_session(conn, cur.lastrowid))
    return public_user(one(conn, "SELECT * FROM users WHERE id=?", (cur.lastrowid,)))


class Login(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
def login(body: Login, response: Response, conn: sqlite3.Connection = Depends(get_db)):
    u = one(conn, "SELECT * FROM users WHERE email=?", (body.email.strip(),))
    if not u or not verify_password(body.password, u["password_hash"]):
        raise HTTPException(401, "invalid_credentials")
    _set_cookie(response, create_session(conn, u["id"]))
    conn.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")
    return public_user(u)


@router.post("/auth/logout")
def logout(response: Response, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    out = public_user(user)
    out["llm_month_cost"] = round(llm.month_cost(conn, user["id"]), 4)
    out["llm_available"] = llm.available()
    return out


class MeUpdate(BaseModel):
    name: str | None = None
    lang: str | None = None
    chesscom_username: str | None = None
    lichess_username: str | None = None
    blunder_shield: bool | None = None
    password: str | None = Field(default=None, min_length=8)
    current_password: str | None = None


@router.patch("/me")
def update_me(body: MeUpdate, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    fields = body.model_dump(exclude_unset=True)
    if "password" in fields:
        if not verify_password(fields.pop("current_password", "") or "", user["password_hash"]):
            raise HTTPException(400, "wrong_password")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(fields.pop("password")), user["id"]))
    fields.pop("current_password", None)
    if "lang" in fields and fields["lang"] not in ("el", "en"):
        raise HTTPException(400, "bad_lang")
    for k in ("chesscom_username", "lichess_username"):
        if k in fields:
            fields[k] = (fields[k] or "").strip() or None
    if fields:
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE users SET {sets} WHERE id=?", list(fields.values()) + [user["id"]])
    new = one(conn, "SELECT * FROM users WHERE id=?", (user["id"],))
    # Πρώτο sync μόλις οριστεί username
    for src, k in (("chesscom", "chesscom_username"), ("lichess", "lichess_username")):
        if fields.get(k) and fields[k] != user[k]:
            conn.execute("DELETE FROM sync_state WHERE user_id=? AND source=?", (user["id"], src))
            jobs.enqueue(conn, "sync", {"source": src}, user["id"])
    return public_user(new)


# ---------------------------------------------------------------- admin

@router.get("/admin/users")
def admin_users(_: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    users = all_(conn, "SELECT id, email, name, is_admin, lang, chesscom_username, lichess_username, "
                       "monthly_limit_usd, created_at FROM users ORDER BY id")
    for u in users:
        u["month_cost"] = round(llm.month_cost(conn, u["id"]), 4)
        u["games"] = scalar(conn, "SELECT COUNT(*) FROM games WHERE user_id=?", (u["id"],))
    return users


class UserUpdate(BaseModel):
    monthly_limit_usd: float | None = None
    unlimited: bool = False
    is_admin: bool | None = None


@router.patch("/admin/users/{uid}")
def admin_update_user(uid: int, body: UserUpdate, admin: dict = Depends(admin_user),
                      conn: sqlite3.Connection = Depends(get_db)):
    limit = None if body.unlimited else body.monthly_limit_usd
    conn.execute("UPDATE users SET monthly_limit_usd=? WHERE id=?", (limit, uid))
    if body.is_admin is not None and uid != admin["id"]:
        conn.execute("UPDATE users SET is_admin=? WHERE id=?", (int(body.is_admin), uid))
    return {"ok": True}


@router.delete("/admin/users/{uid}")
def admin_delete_user(uid: int, admin: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    if uid == admin["id"]:
        raise HTTPException(400, "cannot_delete_self")
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True}


class InviteBody(BaseModel):
    note: str = ""


@router.post("/admin/invites")
def create_invite(body: InviteBody, admin: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    code = new_invite_code()
    conn.execute("INSERT INTO invites(code, created_by, note) VALUES(?,?,?)", (code, admin["id"], body.note))
    return {"code": code}


@router.get("/admin/invites")
def list_invites(_: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    return all_(conn, "SELECT i.*, u.email used_by_email FROM invites i LEFT JOIN users u ON u.id=i.used_by "
                      "ORDER BY i.created_at DESC")


@router.delete("/admin/invites/{code}")
def delete_invite(code: str, _: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    conn.execute("DELETE FROM invites WHERE code=? AND used_by IS NULL", (code,))
    return {"ok": True}


@router.get("/admin/costs")
def costs(_: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    return {
        "month_total": scalar(conn, "SELECT COALESCE(SUM(cost_usd),0) FROM llm_usage "
                                    "WHERE created_at >= strftime('%Y-%m-01','now')"),
        "by_user": all_(conn, "SELECT u.email, l.purpose, l.model, COUNT(*) calls, SUM(l.input_tokens) input_tokens, "
                              "SUM(l.output_tokens) output_tokens, ROUND(SUM(l.cost_usd), 4) cost FROM llm_usage l "
                              "LEFT JOIN users u ON u.id=l.user_id WHERE l.created_at >= strftime('%Y-%m-01','now') "
                              "GROUP BY l.user_id, l.purpose, l.model ORDER BY cost DESC"),
        "by_month": all_(conn, "SELECT strftime('%Y-%m', created_at) month, ROUND(SUM(cost_usd), 4) cost "
                               "FROM llm_usage GROUP BY month ORDER BY month DESC LIMIT 12"),
        "explanations_cached": scalar(conn, "SELECT COUNT(*) FROM explanations"),
    }


@router.get("/admin/system")
def system(_: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    return {
        "jobs": all_(conn, "SELECT status, kind, COUNT(*) n FROM jobs GROUP BY status, kind"),
        "recent_errors": all_(conn, "SELECT id, kind, payload, message, finished_at FROM jobs WHERE status='error' "
                                    "ORDER BY id DESC LIMIT 10"),
        "puzzles": scalar(conn, "SELECT COUNT(*) FROM puzzles WHERE source='lichess'"),
        "opening_names": scalar(conn, "SELECT COUNT(*) FROM opening_names"),
        "evals": scalar(conn, "SELECT COUNT(*) FROM evals"),
        "games": scalar(conn, "SELECT COUNT(*) FROM games"),
        "llm": llm.available(),
    }


@router.get("/admin/thresholds")
def get_thresholds(_: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    from ..analysis import thresholds

    return thresholds(conn)


@router.put("/admin/thresholds")
def put_thresholds(body: dict, _: dict = Depends(admin_user), conn: sqlite3.Connection = Depends(get_db)):
    from ..analysis import DEFAULT_THRESHOLDS
    from ..db import set_setting

    clean = {k: float(v) for k, v in body.items() if k in DEFAULT_THRESHOLDS}
    set_setting(conn, "grade_thresholds", clean)
    return clean
