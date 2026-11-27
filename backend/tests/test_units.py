import chess

from app import analysis, glicko2, scan, tactics
from app.pgn import game_row, parse_time_control, split_pgns, time_class


def test_win_pct():
    assert round(analysis.win_pct(0), 1) == 50.0
    assert analysis.win_pct(5000) == analysis.win_pct(1000)
    assert analysis.win_pct(300) > 70
    assert analysis.white_win(None, 3) == 100.0
    assert analysis.white_win(None, -2) == 0.0


def test_move_accuracy():
    assert analysis.move_accuracy(50, 60) == 100.0
    assert analysis.move_accuracy(50, 50) == 100.0
    a = analysis.move_accuracy(60, 40)
    assert 40 < a < 50
    assert analysis.move_accuracy(90, 0) == 0.0


def test_game_accuracy():
    wins = [52, 50, 52, 51, 53, 30, 32, 31, 80, 79, 81]
    w, b = analysis.game_accuracy(wins)
    assert w is not None and b is not None
    assert 0 <= w <= 100 and 0 <= b <= 100
    perfect = [50] * 21
    assert analysis.game_accuracy(perfect) == (100.0, 100.0)


def test_grades():
    th = analysis.DEFAULT_THRESHOLDS
    base = dict(is_best=False, in_book=False, ply=30, sacrifice=False, win_before=50, win_after=50,
                second_gap=None, recapture=False, th=th)
    assert analysis.grade_move(loss=1, **base) == "excellent"
    assert analysis.grade_move(loss=3, **base) == "good"
    assert analysis.grade_move(loss=7, **base) == "inaccuracy"
    assert analysis.grade_move(loss=15, **base) == "mistake"
    assert analysis.grade_move(loss=25, **base) == "blunder"
    assert analysis.grade_move(loss=0, **{**base, "is_best": True}) == "best"
    assert analysis.grade_move(loss=0, **{**base, "is_best": True, "second_gap": 20}) == "great"
    assert analysis.grade_move(loss=0, **{**base, "is_best": True, "sacrifice": True, "win_after": 60}) == "brilliant"
    assert analysis.grade_move(loss=1, **{**base, "in_book": True, "ply": 6}) == "book"


def test_sacrifice():
    # Λευκός αξιωματικός παίρνει f7 με σαχ, καλυμμένο από τον βασιλιά: θυσία
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 2 4")
    assert analysis.is_sacrifice(b, chess.Move.from_uci("c4f7"))
    assert not analysis.is_sacrifice(b, chess.Move.from_uci("e1g1"))


def test_tactics_fork():
    b = chess.Board("r3k3/8/8/8/8/8/8/4K1N1 w - - 0 1")
    # Ίππος στο c7 δεν γίνεται εδώ, δοκιμάζουμε ίππο που χτυπά βασιλιά και πύργο
    b = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    assert tactics.classify_move(b, chess.Move.from_uci("b5c7"), None) == "fork"


def test_tactics_pin():
    b = chess.Board("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1")
    assert tactics.classify_move(b, chess.Move.from_uci("f1b5"), None) == "pin"


def test_glicko():
    r, rd, vol = glicko2.update(1500, 350, 0.06, 1500, 80, 1.0)
    assert r > 1500 and rd < 350
    r2, _, _ = glicko2.update(1500, 350, 0.06, 1500, 80, 0.0)
    assert r2 < 1500


def test_scan_fen():
    ranks = ["rnbqkbnr", "pppppppp", "........", "........", "........", "........", "PPPPPPPP", "RNBQKBNR"]
    assert scan.ranks_to_fen(ranks, "w") == chess.STARTING_FEN


def test_pgn_helpers():
    assert parse_time_control("180+2") == (180, 2)
    assert time_class(180, 2) == "blitz"
    assert time_class(60, 0) == "bullet"
    assert time_class(600, 5) == "rapid"
    text = '[White "a"]\n[Black "b"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n\n[White "c"]\n[Black "a"]\n[Result "0-1"]\n\n1. d4 d5 0-1\n'
    parts = split_pgns(text)
    assert len(parts) == 2
    row = game_row(parts[1], ["A"], "pgn")
    assert row["user_color"] == "black" and row["user_result"] == "win"
