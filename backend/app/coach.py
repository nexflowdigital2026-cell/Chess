"""Coach chat: Claude με εργαλεία (tools) για τα δεδομένα του χρήστη.

Κάθε σκακιστικός ισχυρισμός περνάει από Stockfish μέσω του εργαλείου analyze_position.
"""
import json
import logging
import sqlite3

import chess

from . import config, llm
from . import report as report_mod
from .analysis import eval_white_win
from .engine import api_engine, cached_eval, pv_san

log = logging.getLogger(__name__)

SYSTEM = """You are the personal chess coach inside a self-hosted training app.
You talk with one student about their own games, statistics and training.

How you work:
- Use the tools to look at the student's real data before answering questions about their play.
- Every concrete chess claim (a move is good/bad, a line works, who is better) must come from the
  analyze_position tool or from engine data returned by the other tools. Never invent moves,
  variations or evaluations. If you have no engine data for something, say so or call the tool.
- Be concrete and practical: point to specific games (by date and opponent), moves, and patterns,
  and finish with one or two things the student can train in the app (opening review, blunder puzzles,
  conversion trainer, Woodpecker sets, sparring bots).
- Keep answers short: a few paragraphs at most. Use SAN for moves.
- Win% numbers are from the point of view of the side mentioned; the student is "you".
- Answer in the student's language: {lang}."""

TOOLS = [
    {
        "name": "get_report",
        "description": "The student's player report over recent analyzed games: overview (results, accuracy by "
                       "phase, grades per game), blunders (per game, heatmap, worst blunders), clock (errors by "
                       "remaining time), tactics (themes in errors, puzzle performance), conversion (winning "
                       "positions converted, losing saved) and openings (score by opening/color, book exit move).",
        "input_schema": {
            "type": "object",
            "properties": {
                "chapter": {"type": "string", "enum": ["all", "overview", "blunders", "clock", "tactics",
                                                       "conversion", "openings"]},
                "time_class": {"type": "string", "enum": ["any", "bullet", "blitz", "rapid", "classical", "daily"]},
            },
            "required": ["chapter"],
        },
    },
    {
        "name": "list_games",
        "description": "List the student's games, newest first, with result, opening, accuracy and counts of "
                       "blunders/mistakes. Filters are optional; opening is a case-insensitive substring "
                       "(e.g. 'Sicilian').",
        "input_schema": {
            "type": "object",
            "properties": {
                "opening": {"type": "string"},
                "result": {"type": "string", "enum": ["any", "win", "loss", "draw"]},
                "color": {"type": "string", "enum": ["any", "white", "black"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "get_game",
        "description": "Details of one analyzed game: headers and every move with its grade, Win% loss, the "
                       "engine's best move and line. Use only_key_moves to get just errors, brilliant/great "
                       "moves and turning points.",
        "input_schema": {
            "type": "object",
            "properties": {"game_id": {"type": "integer"}, "only_key_moves": {"type": "boolean"}},
            "required": ["game_id"],
        },
    },
    {
        "name": "get_mistakes",
        "description": "The student's mistakes and blunders across games, with position (FEN), move played, "
                       "the best move and the tactic theme. Filter by opening substring, game phase or theme.",
        "input_schema": {
            "type": "object",
            "properties": {
                "opening": {"type": "string"},
                "phase": {"type": "string", "enum": ["any", "opening", "middlegame", "endgame"]},
                "theme": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 40},
            },
        },
    },
    {
        "name": "analyze_position",
        "description": "Run Stockfish on a position (FEN). Optionally evaluate a specific move (UCI or SAN). "
                       "Returns the evaluation, Win% for the side to move and the best lines in SAN.",
        "input_schema": {
            "type": "object",
            "properties": {"fen": {"type": "string"}, "move": {"type": "string"}},
            "required": ["fen"],
        },
    },
    {
        "name": "get_training_status",
        "description": "The student's training state: puzzle rating, daily streak, due opening/blunder reviews, "
                       "repertoires and recent deviations from them, Woodpecker sets.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


def _game_summary(conn: sqlite3.Connection, g: dict) -> dict:
    counts = dict(conn.execute(
        "SELECT grade, COUNT(*) FROM moves WHERE game_id=? AND color=? GROUP BY grade",
        (g["id"], g["user_color"])).fetchall())
    opp = g["black"] if g["user_color"] == "white" else g["white"]
    return {
        "game_id": g["id"], "date": g["played_at"], "color": g["user_color"], "opponent": opp,
        "result": g["user_result"], "opening": g["opening"], "time_class": g["time_class"],
        "accuracy": g["accuracy_white"] if g["user_color"] == "white" else g["accuracy_black"],
        "blunders": counts.get("blunder", 0), "mistakes": counts.get("mistake", 0),
        "analyzed": g["analysis_status"] == "done",
    }


def run_tool(conn: sqlite3.Connection, user: dict, name: str, args: dict) -> str:
    uid = user["id"]
    if name == "get_report":
        tc = args.get("time_class")
        rep = report_mod.build(conn, uid, None if tc in (None, "any") else tc)
        ch = args.get("chapter", "all")
        if ch != "all" and rep.get("games"):
            rep = {"games": rep["games"], ch: rep[ch]}
        if "overview" in rep:
            rep["overview"] = {**rep["overview"], "trend": rep["overview"]["trend"][-15:]}
        return json.dumps(rep, ensure_ascii=False)
    if name == "list_games":
        where, params = ["user_id=?"], [uid]
        if args.get("opening"):
            where.append("opening LIKE ?")
            params.append(f"%{args['opening']}%")
        if args.get("result") not in (None, "any"):
            where.append("user_result=?")
            params.append(args["result"])
        if args.get("color") not in (None, "any"):
            where.append("user_color=?")
            params.append(args["color"])
        lim = int(args.get("limit") or 15)
        gs = conn.execute(f"SELECT * FROM games WHERE {' AND '.join(where)} ORDER BY played_at DESC LIMIT ?",
                          params + [lim]).fetchall()
        return json.dumps([_game_summary(conn, dict(g)) for g in gs], ensure_ascii=False)
    if name == "get_game":
        g = conn.execute("SELECT * FROM games WHERE id=? AND user_id=?", (args["game_id"], uid)).fetchone()
        if not g:
            return "Error: game not found"
        g = dict(g)
        q = "SELECT ply, color, san, grade, win_before, win_after, win_loss, best_san, best_line, reply_line, " \
            "clock, tactic, miss, turning_point, fen_before FROM moves WHERE game_id=?"
        if args.get("only_key_moves"):
            q += " AND (grade IN ('mistake','blunder','brilliant','great','inaccuracy') OR miss=1 OR turning_point=1)"
        ms = [dict(r) for r in conn.execute(q + " ORDER BY ply", (g["id"],))]
        return json.dumps({"game": _game_summary(conn, g), "white": g["white"], "black": g["black"],
                           "moves": ms}, ensure_ascii=False)
    if name == "get_mistakes":
        where = ["g.user_id=?", "m.color=g.user_color", "m.grade IN ('mistake','blunder')"]
        params: list = [uid]
        if args.get("opening"):
            where.append("g.opening LIKE ?")
            params.append(f"%{args['opening']}%")
        if args.get("phase") not in (None, "any"):
            where.append("m.phase=?")
            params.append(args["phase"])
        if args.get("theme"):
            where.append("m.tactic=?")
            params.append(args["theme"])
        lim = int(args.get("limit") or 15)
        rs = conn.execute(
            "SELECT g.id game_id, g.played_at date, g.opening, m.ply, m.san played, m.grade, m.win_loss, "
            "m.best_san, m.best_line, m.reply_line, m.tactic, m.phase, m.fen_before "
            f"FROM moves m JOIN games g ON g.id=m.game_id WHERE {' AND '.join(where)} "
            "ORDER BY g.played_at DESC, m.ply LIMIT ?", params + [lim]).fetchall()
        return json.dumps([dict(r) for r in rs], ensure_ascii=False)
    if name == "analyze_position":
        try:
            board = chess.Board(args["fen"])
        except ValueError:
            return "Error: invalid FEN"
        eng = api_engine()
        ev = cached_eval(conn, eng, board, config.QUICK_NODES)
        w = eval_white_win(ev)
        stm = w if board.turn == chess.WHITE else 100 - w
        out = {
            "side_to_move": "white" if board.turn == chess.WHITE else "black",
            "eval_white_pov": {"cp": ev.cp, "mate": ev.mate},
            "win_pct_side_to_move": round(stm, 1),
            "best_line": pv_san(board, ev.pv1, 10),
            "second_line": pv_san(board, ev.pv2, 8) if ev.pv2 else None,
        }
        mv = args.get("move")
        if mv:
            try:
                m = board.parse_san(mv)
            except ValueError:
                try:
                    m = board.parse_uci(mv)
                except ValueError:
                    return json.dumps({**out, "move_error": "illegal or unparsable move"})
            after = board.copy(stack=False)
            after.push(m)
            ev2 = cached_eval(conn, eng, after, config.QUICK_NODES)
            w2 = eval_white_win(ev2)
            w2 = w2 if board.turn == chess.WHITE else 100 - w2
            out["move"] = {"san": board.san(m), "win_pct_after_for_mover": round(w2, 1),
                           "win_pct_loss": round(max(0.0, stm - w2), 1),
                           "engine_reply_line": pv_san(after, ev2.pv1, 8)}
        return json.dumps(out, ensure_ascii=False)
    if name == "get_training_status":
        from . import puzzles, srs

        r = puzzles.get_rating(conn, uid)
        reps = [dict(x) for x in conn.execute(
            "SELECT o.id, o.name, o.color FROM user_openings uo JOIN openings o ON o.id=uo.opening_id WHERE uo.user_id=?",
            (uid,))]
        devs = [dict(x) for x in conn.execute(
            "SELECT d.ply, d.who, d.played_san, d.expected_san, o.name FROM repertoire_deviations d "
            "JOIN openings o ON o.id=d.opening_id WHERE d.user_id=? ORDER BY d.id DESC LIMIT 10", (uid,))]
        return json.dumps({
            "puzzle_rating": round(r["rating"]), "streak": puzzles.streak(conn, uid),
            "due_openings": srs.due_count(conn, uid, "opening"), "due_blunders": srs.due_count(conn, uid, "blunder"),
            "repertoires": reps, "recent_deviations": devs,
        }, ensure_ascii=False)
    return f"Error: unknown tool {name}"


def history(conn: sqlite3.Connection, conversation_id: int, limit: int = 20) -> list[dict]:
    rs = conn.execute("SELECT role, text, game_id, fen FROM coach_messages WHERE conversation_id=? "
                      "ORDER BY id DESC LIMIT ?", (conversation_id, limit)).fetchall()
    return [dict(r) for r in reversed(rs)]


def reply(conn: sqlite3.Connection, user: dict, conversation_id: int, text: str, game_id: int | None = None,
          fen: str | None = None) -> str:
    """Προσθέτει το μήνυμα του χρήστη, τρέχει τον βρόχο εργαλείων και αποθηκεύει την απάντηση."""
    llm.check_budget(conn, user)
    prior = history(conn, conversation_id)
    conn.execute("INSERT INTO coach_messages(conversation_id, user_id, role, text, game_id, fen) VALUES(?,?,?,?,?,?)",
                 (conversation_id, user["id"], "user", text, game_id, fen))
    messages: list[dict] = []
    for m in prior:
        if messages and messages[-1]["role"] == m["role"]:
            messages[-1]["content"] += "\n\n" + m["text"]
        else:
            messages.append({"role": m["role"], "content": m["text"]})
    if messages and messages[0]["role"] != "user":
        messages = messages[1:]
    content = text
    if game_id:
        content += f"\n\n[Context: the student is looking at game_id={game_id}]"
    if fen:
        content += f"\n[Context: current board position FEN: {fen}]"
    if messages and messages[-1]["role"] == "user":
        messages[-1]["content"] += "\n\n" + content
    else:
        messages.append({"role": "user", "content": content})

    system = SYSTEM.format(lang=llm.lang_name(user.get("lang") or "el"))
    final = ""
    for _ in range(10):
        resp = llm.create(
            conn, user, "coach", model=config.LLM_COACH_MODEL, max_tokens=16000,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=TOOLS, output_config={"effort": "medium"}, messages=messages,
        )
        if resp.stop_reason == "refusal":
            final = "…"
            break
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        tool_uses = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        if resp.stop_reason != "tool_use" or not tool_uses:
            final = llm.text_of(resp)
            break
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for tu in tool_uses:
            try:
                args = tu.input if isinstance(tu.input, dict) else json.loads(tu.input or "{}")
                out = run_tool(conn, user, tu.name, args)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": out[:60000]})
            except Exception as e:  # noqa: BLE001
                log.exception("tool %s failed", tu.name)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": f"Error: {e}",
                                "is_error": True})
        messages.append({"role": "user", "content": results})
    if not final:
        final = "…"
    conn.execute("INSERT INTO coach_messages(conversation_id, user_id, role, text) VALUES(?,?,?,?)",
                 (conversation_id, user["id"], "assistant", final))
    if not prior:
        conn.execute("UPDATE coach_conversations SET title=? WHERE id=? AND title=''",
                     (text[:60], conversation_id))
    return final
