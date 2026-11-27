"""Ο βρόχος εργαλείων του coach και οι εξηγήσεις, με ψεύτικο Messages API (χωρίς δίκτυο)."""
import json

import anthropic
import chess
import httpx2


def _msg(content, stop, model="claude-sonnet-5-5"):
    return {"id": "msg_x", "type": "message", "role": "assistant", "model": model, "content": content,
            "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}}


def _install(monkeypatch, handler):
    from app import config, llm

    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key")
    client = anthropic.Anthropic(api_key="test-key", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    monkeypatch.setattr(llm, "_client", client)


def test_coach_tool_loop(client, conn, monkeypatch):
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            assert body["model"] == "claude-sonnet-5-5"
            assert body["fallbacks"] == "default"
            assert {t["name"] for t in body["tools"]} >= {"get_report", "analyze_position"}
            return httpx2.Response(200, json=_msg([
                {"type": "text", "text": "Let me check."},
                {"type": "tool_use", "id": "tu_1", "name": "analyze_position",
                 "input": {"fen": chess.STARTING_FEN, "move": "e4"}},
            ], "tool_use"))
        # Δεύτερη κλήση: πρέπει να περιέχει το αποτέλεσμα του εργαλείου
        last = body["messages"][-1]
        assert last["role"] == "user" and last["content"][0]["type"] == "tool_result"
        assert "best_line" in last["content"][0]["content"]
        return httpx2.Response(200, json=_msg([{"type": "text", "text": "1.e4 is a fine move."}], "end_turn"))

    _install(monkeypatch, handler)
    cid = client.post("/api/coach/conversations").json()["id"]
    r = client.post(f"/api/coach/conversations/{cid}/messages", json={"text": "Is e4 good?"})
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "1.e4 is a fine move."
    msgs = client.get(f"/api/coach/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    costs = client.get("/api/admin/costs").json()
    assert costs["month_total"] > 0


def test_explain_cached(client, conn, monkeypatch):
    n = []

    def handler(request):
        body = json.loads(request.content)
        n.append(body)
        assert body["model"] == "claude-haiku-5-5"
        assert "Move played: e4" in body["messages"][0]["content"]
        return httpx2.Response(200, json=_msg([{"type": "text", "text": "Ο πιονάκι πιάνει το κέντρο."}], "end_turn",
                                              "claude-haiku-5-5"))

    _install(monkeypatch, handler)
    body = {"fen": chess.STARTING_FEN, "move": "e2e4", "lang": "el"}
    r1 = client.post("/api/explain", json=body).json()
    r2 = client.post("/api/explain", json=body).json()
    assert r1["cached"] is False and r2["cached"] is True
    assert len(n) == 1  # πληρώνεται μία φορά


def test_budget(client, conn, monkeypatch):
    from app import llm

    _install(monkeypatch, lambda req: httpx2.Response(500))
    user = dict(conn.execute("SELECT * FROM users WHERE is_admin=0 LIMIT 1").fetchone())
    conn.execute("UPDATE users SET monthly_limit_usd=0.0001 WHERE id=?", (user["id"],))
    conn.execute("INSERT INTO llm_usage(user_id, model, purpose, cost_usd) VALUES(?,?,?,?)",
                 (user["id"], "claude-haiku-5-5", "explain", 1.0))
    user = dict(conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone())
    try:
        llm.check_budget(conn, user)
        raise AssertionError("expected BudgetExceeded")
    except llm.BudgetExceeded:
        pass
