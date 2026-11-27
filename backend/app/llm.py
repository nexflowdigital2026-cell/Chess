"""Claude μέσω API key: κλήσεις, καταγραφή κόστους και μηνιαίο όριο ανά χρήστη."""
import logging
import sqlite3
from typing import Any

import anthropic

from . import config

log = logging.getLogger(__name__)

# $ ανά 1M tokens (input, output, cache read)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-sonnet-5": (2.00, 10.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-opus-4-8": (5.00, 25.00, 0.50),
}


class LLMUnavailable(Exception):
    pass


class BudgetExceeded(Exception):
    pass


_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if not config.ANTHROPIC_API_KEY:
        raise LLMUnavailable("ANTHROPIC_API_KEY is not set")
    if _client is None:
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=120.0, max_retries=3)
    return _client


def available() -> bool:
    return bool(config.ANTHROPIC_API_KEY)


def month_cost(conn: sqlite3.Connection, user_id: int) -> float:
    r = conn.execute(
        "SELECT COALESCE(SUM(cost_usd),0) FROM llm_usage WHERE user_id=? AND created_at >= strftime('%Y-%m-01','now')",
        (user_id,),
    ).fetchone()
    return float(r[0])


def check_budget(conn: sqlite3.Connection, user: dict) -> None:
    limit = user.get("monthly_limit_usd")
    if limit is None:
        return
    if month_cost(conn, user["id"]) >= limit:
        raise BudgetExceeded("monthly_limit_reached")


def cost_of(model: str, usage: Any) -> float:
    pin, pout, pcache = PRICES.get(model, PRICES["claude-sonnet-5-5"])
    inp = getattr(usage, "input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return (inp * pin + out * pout + cache_read * pcache + cache_write * pin * 1.25) / 1_000_000


def record(conn: sqlite3.Connection, user_id: int | None, model: str, purpose: str, usage: Any) -> float:
    c = cost_of(model, usage)
    conn.execute(
        "INSERT INTO llm_usage(user_id, model, purpose, input_tokens, output_tokens, cache_read_tokens, cost_usd) "
        "VALUES(?,?,?,?,?,?,?)",
        (user_id, model, purpose, getattr(usage, "input_tokens", 0) or 0, getattr(usage, "output_tokens", 0) or 0,
         getattr(usage, "cache_read_input_tokens", 0) or 0, c),
    )
    return c


def create(conn: sqlite3.Connection, user: dict | None, purpose: str, *, model: str, **kwargs):
    """Μία κλήση στο Messages API με έλεγχο ορίου και καταγραφή κόστους."""
    if user is not None:
        check_budget(conn, user)
    c = client()
    if model.startswith("claude-sonnet-5-5") and config.LLM_SERVER_FALLBACKS:
        # Server-side fallback: αν ο Sonnet 5.5 αρνηθεί, το αίτημα ξανατρέχει σε άλλο μοντέλο
        resp = c.beta.messages.create(model=model, betas=["server-side-fallback-2026-07-01"],
                                      fallbacks="default", **kwargs)
    else:
        resp = c.messages.create(model=model, **kwargs)
    record(conn, user["id"] if user else None, resp.model or model, purpose, resp.usage)
    return resp


def text_of(resp) -> str:
    if resp.stop_reason == "refusal":
        return ""
    return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()


LANG_NAMES = {"el": "Greek (Ελληνικά)", "en": "English"}


def lang_name(lang: str) -> str:
    return LANG_NAMES.get(lang, "English")
