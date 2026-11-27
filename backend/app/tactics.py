"""Απλή αναγνώριση θέματος τακτικής για τα λάθη (για το κεφάλαιο Tactics του report).

Κοιτάμε την κίνηση που ο Stockfish προτείνει μετά το λάθος (την «τιμωρία») ή την
καλύτερη κίνηση που χάθηκε, και βγάζουμε ένα θέμα με απλούς κανόνες.
"""
import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}

THEMES = ["mate", "hanging", "fork", "pin", "skewer", "discovered", "promotion", "trapped", "positional"]


def piece_value(p: chess.Piece | None) -> int:
    return VALUES[p.piece_type] if p else 0


def is_hanging(board: chess.Board, sq: chess.Square) -> bool:
    """Το κομμάτι στο sq μπορεί να παρθεί χωρίς αντάλλαγμα."""
    p = board.piece_at(sq)
    if not p or p.piece_type == chess.KING:
        return False
    attackers = board.attackers(not p.color, sq)
    if not attackers:
        return False
    if not board.attackers(p.color, sq):
        return True
    return min(piece_value(board.piece_at(a)) for a in attackers) < piece_value(p)


def _forks(board: chess.Board, move: chess.Move) -> bool:
    b = board.copy(stack=False)
    mover = b.turn
    b.push(move)
    p = b.piece_at(move.to_square)
    if not p:
        return False
    targets = 0
    for sq in b.attacks(move.to_square):
        t = b.piece_at(sq)
        if t and t.color != mover and (piece_value(t) > piece_value(p) or t.piece_type == chess.KING
                                      or is_hanging(b, sq)):
            targets += 1
    return targets >= 2


_DIRS = {
    chess.BISHOP: [(1, 1), (1, -1), (-1, 1), (-1, -1)],
    chess.ROOK: [(1, 0), (-1, 0), (0, 1), (0, -1)],
}
_DIRS[chess.QUEEN] = _DIRS[chess.BISHOP] + _DIRS[chess.ROOK]


def _line(sq: chess.Square, d: tuple[int, int]):
    f, r = chess.square_file(sq), chess.square_rank(sq)
    while True:
        f, r = f + d[0], r + d[1]
        if not (0 <= f < 8 and 0 <= r < 8):
            return
        yield chess.square(f, r)


def _pins_or_skewers(board: chess.Board, move: chess.Move) -> str | None:
    b = board.copy(stack=False)
    mover = b.turn
    b.push(move)
    p = b.piece_at(move.to_square)
    if not p or p.piece_type not in _DIRS:
        return None
    for d in _DIRS[p.piece_type]:
        seen = []
        for sq in _line(move.to_square, d):
            t = b.piece_at(sq)
            if t:
                seen.append(t)
                if len(seen) == 2:
                    break
        if len(seen) < 2 or seen[0].color == mover or seen[1].color == mover:
            continue
        front, back = seen
        if piece_value(back) > piece_value(front):
            return "pin"
        if piece_value(front) > piece_value(back) and piece_value(front) >= 5:
            return "skewer"
    return None


def _discovered(board: chess.Board, move: chess.Move) -> bool:
    b = board.copy(stack=False)
    mover = b.turn
    before = set()
    for sq in b.pieces(chess.BISHOP, mover) | b.pieces(chess.ROOK, mover) | b.pieces(chess.QUEEN, mover):
        if sq != move.from_square:
            before |= {s for s in b.attacks(sq)}
    b.push(move)
    for sq in b.pieces(chess.BISHOP, mover) | b.pieces(chess.ROOK, mover) | b.pieces(chess.QUEEN, mover):
        if sq == move.to_square:
            continue
        for t in b.attacks(sq):
            tp = b.piece_at(t)
            if t not in before and tp and tp.color != mover and piece_value(tp) >= 5:
                return True
    return False


def classify_move(board: chess.Board, move: chess.Move, mate: int | None) -> str:
    """Θέμα της κίνησης `move` (η τακτική που παίζεται ή χάνεται) στη θέση `board`."""
    if mate is not None and abs(mate) <= 5:
        return "mate"
    if move.promotion:
        return "promotion"
    captured = board.piece_at(move.to_square)
    if captured and is_hanging(board, move.to_square) and piece_value(captured) >= 3:
        return "hanging"
    if _forks(board, move):
        return "fork"
    ps = _pins_or_skewers(board, move)
    if ps:
        return ps
    if _discovered(board, move):
        return "discovered"
    # Κομμάτι χωρίς διαφυγή
    b = board.copy(stack=False)
    b.push(move)
    for sq in b.attacks(move.to_square):
        t = b.piece_at(sq)
        if t and t.color == b.turn and piece_value(t) >= 3 and t.piece_type != chess.KING and is_hanging(b, sq):
            escapes = [m for m in b.legal_moves if m.from_square == sq and not is_hanging_after(b, m)]
            if not escapes:
                return "trapped"
    if captured and piece_value(captured) >= 3:
        return "hanging"
    return "positional"


def is_hanging_after(board: chess.Board, move: chess.Move) -> bool:
    b = board.copy(stack=False)
    b.push(move)
    return is_hanging(b, move.to_square)


def classify_mistake(board_before: chess.Board, played: chess.Move, best_uci: str | None,
                     refutation_uci: str | None, mate_best: int | None, mate_after: int | None) -> str:
    """Θέμα ενός λάθους: είτε η τακτική που άφησες στον αντίπαλο είτε αυτή που έχασες."""
    after = board_before.copy(stack=False)
    after.push(played)
    if refutation_uci:
        try:
            ref = chess.Move.from_uci(refutation_uci)
            if ref in after.legal_moves:
                t = classify_move(after, ref, mate_after)
                if t != "positional":
                    return t
        except ValueError:
            pass
    if best_uci:
        try:
            best = chess.Move.from_uci(best_uci)
            if best in board_before.legal_moves:
                return classify_move(board_before, best, mate_best)
        except ValueError:
            pass
    return "positional"
