"""Ροή από άκρη σε άκρη: εισαγωγή PGN → ανάλυση με Stockfish → puzzles, report, ανοίγματα."""
import json

import chess

PGN = """[Event "Test"]
[White "me"]
[Black "opp"]
[Result "0-1"]
[TimeControl "300+0"]
[UTCDate "2026.11.01"]
[UTCTime "10:00:00"]

1. e4 { [%clk 0:05:00] } e5 { [%clk 0:05:00] } 2. Nf3 { [%clk 0:04:58] } Nc6 { [%clk 0:04:57] }
3. Bc4 { [%clk 0:04:55] } Nd4 { [%clk 0:04:50] } 4. Nxe5 { [%clk 0:04:40] } Qg5 { [%clk 0:04:45] }
5. Nxf7 { [%clk 0:04:30] } Qxg2 { [%clk 0:04:40] } 6. Rf1 { [%clk 0:04:20] } Qxe4+ { [%clk 0:04:35] }
7. Be2 { [%clk 0:04:10] } Nf3# { [%clk 0:04:30] } 0-1
"""

TSV = "eco\tname\tpgn\nC50\tItalian Game\t1. e4 e5 2. Nf3 Nc6 3. Bc4\nC20\tKing's Pawn Game\t1. e4 e5\n" \
      "B20\tSicilian Defense\t1. e4 c5\n"


def test_full_flow(client, worker, conn):
    from app import openings

    assert openings.import_opening_names(conn, [TSV]) == 3

    r = client.patch("/api/me", json={"name": "me", "lang": "en"})
    assert r.status_code == 200
    r = client.post("/api/games/import", json={"text": PGN})
    assert r.status_code == 200, r.text
    gid = r.json()["game_ids"][0]
    # Ο worker τρέχει την ανάλυση
    while worker.run_once():
        pass
    g = client.get(f"/api/games/{gid}").json()
    assert g["analysis_status"] == "done", g
    assert len(g["moves"]) == 14
    grades = {m["ply"]: m["grade"] for m in g["moves"]}
    assert grades[2] == "book" and grades[5] == "book"
    assert grades[9] == "blunder"  # 5.Nxf7?? χάνει τον πύργο
    assert g["moves"][6]["miss"] == 1  # 4.Nxe5 δεν τιμώρησε το 3...Nd4
    assert g["moves"][-1]["san"] == "Nf3#"
    assert g["accuracy_white"] is not None and g["accuracy_black"] is not None
    assert g["accuracy_black"] > g["accuracy_white"]
    assert g["moves"][2]["time_spent"] == 2.0
    assert g["book_name"]["name"] == "Italian Game"

    # Puzzles από τα λάθη σου + κάρτες επανάληψης
    mine = client.get("/api/puzzles/mine").json()
    assert mine and all(p["source"] in ("blunder", "miss") for p in mine)
    counts = client.get("/api/review/counts").json()
    assert counts["blunder"] >= 1
    due = client.get("/api/review/due?kind=blunder").json()
    p = due[0]["puzzle"]
    res = client.post(f"/api/puzzles/{p['id']}/check", json={"fen": p["fen"], "move": p["solution"][0]}).json()
    assert res["correct"]
    r = client.post(f"/api/review/{due[0]['id']}", json={"correct": True, "time_ms": 5000})
    assert r.status_code == 200

    # Report
    rep = client.get("/api/report").json()
    assert rep["games"] == 1
    assert rep["overview"]["losses"] == 1
    assert sum(rep["blunders"]["heatmap"]) >= 1
    assert rep["clock"]["available"]
    assert rep["openings"]["list"][0]["opening"]

    # Πλάνο και αρχική
    home = client.get("/api/home").json()
    assert home["games_analyzed"] == 1
    assert home["plan"]["tasks"]


def test_opening_engine_tree(client, worker, conn):
    r = client.post("/api/openings", json={"name": "Italian test", "color": "white", "moves": "1. e4 e5 2. Nf3 Nc6 3. Bc4",
                                           "mode": "engine", "max_ply": 9})
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    while worker.run_once():
        pass
    o = client.get(f"/api/openings/{oid}").json()
    assert o["status"] == "ready"
    nodes = o["nodes"]
    assert len(nodes) >= 7
    # Στις θέσεις όπου παίζει ο μαθητής υπάρχει ακριβώς μία κίνηση
    by_pos = {}
    for n in nodes:
        by_pos.setdefault(n["fen_before"], []).append(n)
    for pos, ns in by_pos.items():
        if ns[0]["is_user_move"]:
            assert len(ns) == 1
    due = client.get(f"/api/review/due?kind=opening&opening_id={oid}").json()
    assert due and all(c["move_san"] for c in due)
    # Έλεγχος παρτίδας: στο 4. Nxe5 το ρεπερτόριο λέει άλλη κίνηση;
    from app import openings

    g = conn.execute("SELECT id FROM games LIMIT 1").fetchone()[0]
    devs = openings.check_game(conn, g)
    assert isinstance(devs, list)


def test_opening_pgn_import(client):
    pgn = "1. d4 d5 (1... Nf6 2. c4 { main } e6) 2. c4 e6 (2... c6 3. Nc3) 3. Nc3 *"
    r = client.post("/api/openings", json={"name": "QG", "color": "white", "pgn": pgn})
    assert r.status_code == 200, r.text
    o = client.get(f"/api/openings/{r.json()['id']}").json()
    sans = sorted(n["move_san"] for n in o["nodes"])
    assert "Nf6" in sans and "c6" in sans
    assert any(n["comment"] == "main" for n in o["nodes"])


def test_puzzles(client, conn, tmp_path):
    from app import puzzles

    csv_text = "PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags\n"
    csv_text += "00008,r6k/pp2r2p/4Rp1Q/3p4/8/1N1P2R1/PqP2bPP/7K b - - 0 24,f2g3 e6e7 b2b1 b3c1 b1c1 h6c1,1900,80,95,700,crushing hangingPiece long middlegame,https://lichess.org/787zsVup/black#47,\n"
    csv_text += "0000D,5rk1/1p3ppp/pq3b2/8/8/1P1Q1N2/P4PPP/3R2K1 w - - 2 27,d3d6 f8d8 d6d8 f6d8,1500,75,96,800,advantage endgame short,https://lichess.org/F8M8OS71#53,\n"
    f = tmp_path / "p.csv"
    f.write_text(csv_text)
    assert puzzles.import_lichess(conn, str(f), limit=10, min_popularity=50, min_plays=10) == 2
    p = client.get("/api/puzzles/next").json()
    assert p["setup"] and p["solution"]
    b = chess.Board(p["fen"])
    b.push_uci(p["setup"])
    res = client.post(f"/api/puzzles/{p['id']}/check", json={"fen": b.fen(), "move": p["solution"][0], "index": 0}).json()
    assert res["correct"]
    r = client.post(f"/api/puzzles/{p['id']}/attempt", json={"correct": True, "time_ms": 3000}).json()
    assert r["rating_change"] > 0
    assert client.get("/api/puzzles/daily").status_code == 200
    ws = client.post("/api/woodpecker", json={"size": 10, "rating_min": 1000, "rating_max": 2500}).json()
    s = client.post(f"/api/woodpecker/{ws['id']}/start").json()
    assert s["puzzle"]
    s = client.post(f"/api/woodpecker/{ws['id']}/answer", json={"correct": True, "time_ms": 1000}).json()
    assert s["cycles"][0]["solved"] == 1


def test_engine_and_sparring(client):
    r = client.post("/api/engine/move", json={"fen": chess.STARTING_FEN, "elo": 1400, "movetime": 0.1})
    assert r.status_code == 200 and len(r.json()["uci"]) >= 4
    r = client.post("/api/engine/eval", json={"fen": chess.STARTING_FEN})
    assert r.json()["best"]
    bots = client.get("/api/sparring/bots").json()
    assert bots[0]["elo"] == 1320
    assert client.get("/api/conversion/positions").status_code == 200
    r = client.post("/api/sparring/games", json={"kind": "bot", "bot_elo": 1320, "result": "win"})
    assert r.status_code == 200


def test_coach_tools(client, conn):
    from app import coach

    user = dict(conn.execute("SELECT * FROM users LIMIT 1").fetchone())
    for name, args in [("get_report", {"chapter": "all"}), ("list_games", {}), ("get_mistakes", {}),
                       ("analyze_position", {"fen": chess.STARTING_FEN, "move": "e4"}),
                       ("get_training_status", {})]:
        out = coach.run_tool(conn, user, name, args)
        assert not out.startswith("Error"), (name, out)
        json.loads(out)
    gid = conn.execute("SELECT id FROM games LIMIT 1").fetchone()[0]
    assert json.loads(coach.run_tool(conn, user, "get_game", {"game_id": gid, "only_key_moves": True}))["moves"]
    # Χωρίς API key ο coach επιστρέφει 503
    cid = client.post("/api/coach/conversations").json()["id"]
    r = client.post(f"/api/coach/conversations/{cid}/messages", json={"text": "hi"})
    assert r.status_code == 503


def test_auth_and_admin(client):
    inv = client.post("/api/admin/invites", json={"note": "friend"}).json()["code"]
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c2:
        r = c2.post("/api/auth/register", json={"email": "f@example.com", "password": "password1", "invite": "nope"})
        assert r.status_code == 400
        r = c2.post("/api/auth/register", json={"email": "f@example.com", "password": "password1", "invite": inv})
        assert r.status_code == 200
        assert r.json()["monthly_limit_usd"] == 2.0
        assert c2.get("/api/admin/users").status_code == 403
        assert c2.get("/api/games").json()["total"] == 0  # δεν βλέπει τις παρτίδες του admin
    users = client.get("/api/admin/users").json()
    assert len(users) == 2
    assert client.get("/api/admin/costs").status_code == 200
    r = client.patch(f"/api/admin/users/{users[1]['id']}", json={"monthly_limit_usd": 5})
    assert r.status_code == 200


def test_brain(client):
    r = client.post("/api/brain/score", json={"game": "squares", "score": 12})
    assert r.json()["new_best"]
    assert client.get("/api/brain/stats").json()["squares"]["best"] == 12
