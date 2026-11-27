"""Coach, εξηγήσεις και scan μέσω OpenRouter, με ψεύτικο API (χωρίς δίκτυο)."""
import json

import chess
import httpx


def _resp(message, finish="stop", model="anthropic/claude-haiku-5.5", cost=0.0012):
    return {"id": "gen-1", "model": model, "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200, "cost": cost}}


def _install(monkeypatch, handler):
    from app import config, llm

    monkeypatch.setattr(config, "OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_http", httpx.Client(transport=httpx.MockTransport(handler)))


def test_coach_tool_loop(client, conn, monkeypatch):
    calls = []

    def handler(request):
        assert request.url.path == "/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        calls.append(body)
        assert body["model"] == "anthropic/claude-haiku-5.5"
        assert body["messages"][0]["role"] == "system"
        assert {t["function"]["name"] for t in body["tools"]} >= {"get_report", "analyze_position"}
        if len(calls) == 1:
            return httpx.Response(200, json=_resp({
                "role": "assistant", "content": None,
                "reasoning_details": [{"type": "reasoning.text", "text": "…"}],
                "tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "analyze_position", "arguments": json.dumps({"fen": chess.STARTING_FEN, "move": "e4"})}}],
            }, "tool_calls"))
        # Δεύτερη κλήση: το μήνυμα του βοηθού επιστρέφει αυτούσιο και ακολουθεί το αποτέλεσμα του εργαλείου
        assistant, tool = body["messages"][-2], body["messages"][-1]
        assert assistant["tool_calls"][0]["id"] == "call_1" and assistant["reasoning_details"]
        assert tool["role"] == "tool" and tool["tool_call_id"] == "call_1" and "best_line" in tool["content"]
        return httpx.Response(200, json=_resp({"role": "assistant", "content": "1.e4 is a fine move."}))

    _install(monkeypatch, handler)
    cid = client.post("/api/coach/conversations").json()["id"]
    r = client.post(f"/api/coach/conversations/{cid}/messages", json={"text": "Is e4 good?"})
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "1.e4 is a fine move."
    msgs = client.get(f"/api/coach/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert client.get("/api/admin/costs").json()["month_total"] >= 0.0024


def test_explain_cached(client, conn, monkeypatch):
    n = []

    def handler(request):
        body = json.loads(request.content)
        n.append(body)
        assert body["reasoning"] == {"effort": "low"}
        assert "Move played: e4" in body["messages"][1]["content"]
        return httpx.Response(200, json=_resp({"role": "assistant", "content": "Το πιόνι πιάνει το κέντρο."}))

    _install(monkeypatch, handler)
    body = {"fen": chess.STARTING_FEN, "move": "e2e4", "lang": "el"}
    r1 = client.post("/api/explain", json=body).json()
    r2 = client.post("/api/explain", json=body).json()
    assert r1["cached"] is False and r2["cached"] is True
    assert len(n) == 1  # πληρώνεται μία φορά


def test_scan(client, monkeypatch):
    def handler(request):
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_schema"
        assert body["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
        out = {"ranks": ["rnbqkbnr", "pppppppp", "........", "........", "....P...", "........", "PPPP.PPP", "RNBQKBNR"],
               "side_to_move": "b", "flipped": False, "confidence": "high"}
        return httpx.Response(200, json=_resp({"role": "assistant", "content": json.dumps(out)}))

    _install(monkeypatch, handler)
    r = client.post("/api/scan", files={"file": ("b.png", b"\x89PNG fake", "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["fen"] == "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"


def test_errors(client, monkeypatch):
    _install(monkeypatch, lambda req: httpx.Response(402, json={"error": {"message": "no credits"}}))
    r = client.post("/api/explain", json={"fen": chess.STARTING_FEN, "move": "d2d4"})
    assert r.status_code == 502


def test_budget(conn, monkeypatch):
    from app import llm

    user = dict(conn.execute("SELECT * FROM users WHERE is_admin=0 LIMIT 1").fetchone())
    conn.execute("UPDATE users SET monthly_limit_usd=0.0001 WHERE id=?", (user["id"],))
    conn.execute("INSERT INTO llm_usage(user_id, model, purpose, cost_usd) VALUES(?,?,?,?)",
                 (user["id"], "anthropic/claude-haiku-5.5", "explain", 1.0))
    user = dict(conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone())
    try:
        llm.check_budget(conn, user)
        raise AssertionError("expected BudgetExceeded")
    except llm.BudgetExceeded:
        pass
