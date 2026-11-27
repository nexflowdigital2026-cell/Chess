"""LLM μέσω OpenRouter: κλήσεις, καταγραφή κόστους και μηνιαίο όριο ανά χρήστη.

Το OpenRouter δίνει πρόσβαση σε όλα τα μοντέλα με ένα API key και ένα API
συμβατό με το OpenAI Chat Completions (https://openrouter.ai/docs).
"""
import logging
import sqlite3
import time
from typing import Any

import httpx

from . import config

log = logging.getLogger(__name__)

# Τιμές $ ανά 1M tokens (input, output), μόνο για την περίπτωση που η απάντηση δεν έχει usage.cost
PRICES = {
    "anthropic/claude-haiku-5.5": (0.10, 0.50),
    "deepseek/deepseek-v4.1-flash": (0.14, 0.42),
    "google/gemini-3.7-flash": (0.75, 3.75),
    "openai/gpt-6-luna": (0.10, 0.50),
}


class LLMUnavailable(Exception):
    pass


class BudgetExceeded(Exception):
    pass


class LLMError(Exception):
    pass


_http: httpx.Client | None = None


def http() -> httpx.Client:
    global _http
    if not config.OPENROUTER_API_KEY:
        raise LLMUnavailable("OPENROUTER_API_KEY is not set")
    if _http is None:
        _http = httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0))
    return _http


def available() -> bool:
    return bool(config.OPENROUTER_API_KEY)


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


def cost_of(model: str, usage: dict) -> float:
    """Κόστος σε $. Το OpenRouter το επιστρέφει στο usage.cost (credits = USD)."""
    if usage.get("cost") is not None:
        return float(usage["cost"])
    pin, pout = PRICES.get(model, (1.0, 5.0))
    return ((usage.get("prompt_tokens") or 0) * pin + (usage.get("completion_tokens") or 0) * pout) / 1_000_000


def record(conn: sqlite3.Connection, user_id: int | None, model: str, purpose: str, usage: dict) -> float:
    c = cost_of(model, usage)
    cached = ((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    conn.execute(
        "INSERT INTO llm_usage(user_id, model, purpose, input_tokens, output_tokens, cache_read_tokens, cost_usd) "
        "VALUES(?,?,?,?,?,?,?)",
        (user_id, model, purpose, usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0, cached, c),
    )
    return c


def chat(conn: sqlite3.Connection, user: dict | None, purpose: str, *, model: str, messages: list[dict],
         max_tokens: int = 4000, tools: list[dict] | None = None, reasoning_effort: str | None = None,
         response_format: dict | None = None) -> dict:
    """Μία κλήση στο /chat/completions με έλεγχο ορίου και καταγραφή κόστους.

    Επιστρέφει {"message": ..., "finish_reason": ..., "model": ...}.
    """
    if user is not None:
        check_budget(conn, user)
    body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if config.LLM_FALLBACK_MODEL and config.LLM_FALLBACK_MODEL != model:
        # Αν το κύριο μοντέλο δεν είναι διαθέσιμο ή αρνηθεί, το OpenRouter δοκιμάζει το επόμενο
        body["models"] = [model, config.LLM_FALLBACK_MODEL]
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if reasoning_effort:
        body["reasoning"] = {"effort": reasoning_effort}
    if response_format:
        body["response_format"] = response_format
        body["provider"] = {"require_parameters": True}
    headers = {"Authorization": f"Bearer {config.OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    url = config.OPENROUTER_BASE_URL.rstrip("/") + "/chat/completions"

    data = None
    for attempt in range(4):
        try:
            r = http().post(url, json=body, headers=headers)
        except httpx.HTTPError as e:
            if attempt == 3:
                raise LLMError(f"network error: {e}") from e
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (401, 403):
            raise LLMUnavailable(f"OpenRouter rejected the API key ({r.status_code})")
        if r.status_code == 402:
            raise LLMError("OpenRouter: insufficient credits")
        if r.status_code in (408, 429, 500, 502, 503, 504) and attempt < 3:
            time.sleep(2 ** attempt * 2)
            continue
        if r.status_code != 200:
            raise LLMError(f"OpenRouter error {r.status_code}: {r.text[:300]}")
        data = r.json()
        break
    if not data:
        raise LLMError("no response")
    if data.get("error"):
        raise LLMError(f"OpenRouter error: {data['error']}")
    choice = (data.get("choices") or [{}])[0]
    used_model = data.get("model") or model
    record(conn, user["id"] if user else None, used_model, purpose, data.get("usage") or {})
    return {"message": choice.get("message") or {}, "finish_reason": choice.get("finish_reason"),
            "model": used_model}


def text_of(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict)).strip()
    return (content or "").strip()


LANG_NAMES = {"el": "Greek (Ελληνικά)", "en": "English"}


def lang_name(lang: str) -> str:
    return LANG_NAMES.get(lang, "English")
