#!/usr/bin/env python3
"""A chess referee that keeps one game, checks moves and reports on it.

Squares are numbered 0..63 with a1 = 0 and h8 = 63. The board holds FEN
letters (upper case for White) or None. The module is split into move
generation (Position), notation (FEN and SAN), the game record and the
command handling.
"""
import re
import sys
from collections import Counter
from dataclasses import dataclass

WHITE, BLACK = "w", "b"
FILES = "abcdefgh"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
MATERIAL = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}
PROMOTIONS = "qrbn"


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


def square_name(square):
    return FILES[square % 8] + str(square // 8 + 1)


def square_index(name):
    return (int(name[1]) - 1) * 8 + FILES.index(name[0])


def color_of(piece):
    return WHITE if piece.isupper() else BLACK


def enemy(color):
    return BLACK if color == WHITE else WHITE


# --------------------------------------------------------------------------
# Precomputed geometry
# --------------------------------------------------------------------------

def _step(square, d_file, d_rank):
    file, rank = square % 8 + d_file, square // 8 + d_rank
    return rank * 8 + file if 0 <= file < 8 and 0 <= rank < 8 else None


def _leaps(offsets):
    return [[t for t in (_step(s, *o) for o in offsets) if t is not None]
            for s in range(64)]


def _ray(square, offset):
    ray = []
    while (square := _step(square, *offset)) is not None:
        ray.append(square)
    return ray


ORTHOGONAL = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_MOVES = _leaps(((1, 2), (2, 1), (2, -1), (1, -2),
                       (-1, -2), (-2, -1), (-2, 1), (-1, 2)))
KING_MOVES = _leaps(ORTHOGONAL + DIAGONAL)
# Squares a pawn of the given colour attacks.
PAWN_ATTACKS = {WHITE: _leaps(((-1, 1), (1, 1))),
                BLACK: _leaps(((-1, -1), (1, -1)))}
ORTHOGONAL_RAYS = [[_ray(s, d) for d in ORTHOGONAL] for s in range(64)]
DIAGONAL_RAYS = [[_ray(s, d) for d in DIAGONAL] for s in range(64)]
SLIDER_RAYS = {
    "r": ORTHOGONAL_RAYS,
    "b": DIAGONAL_RAYS,
    "q": [a + b for a, b in zip(ORTHOGONAL_RAYS, DIAGONAL_RAYS)],
}


@dataclass(frozen=True)
class Castle:
    right: str
    king_from: int
    king_to: int
    rook_from: int
    rook_to: int
    empty: tuple        # squares that must be free
    safe: tuple         # squares the king may not be attacked on


def _castle(right, king_from, king_to, rook_from, rook_to, empty, safe):
    return Castle(right, *map(square_index, (king_from, king_to,
                                             rook_from, rook_to)),
                  tuple(map(square_index, empty)),
                  tuple(map(square_index, safe)))


CASTLES = (
    _castle("K", "e1", "g1", "h1", "f1", ("f1", "g1"), ("e1", "f1", "g1")),
    _castle("Q", "e1", "c1", "a1", "d1", ("b1", "c1", "d1"),
            ("e1", "d1", "c1")),
    _castle("k", "e8", "g8", "h8", "f8", ("f8", "g8"), ("e8", "f8", "g8")),
    _castle("q", "e8", "c8", "a8", "d8", ("b8", "c8", "d8"),
            ("e8", "d8", "c8")),
)


# --------------------------------------------------------------------------
# Position and move generation
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Move:
    source: int
    target: int
    promotion: str = ""          # "q", "r", "b", "n" or ""
    castle: Castle = None
    en_passant: bool = False

    @property
    def coordinates(self):
        return square_name(self.source) + square_name(self.target) + self.promotion


@dataclass
class Position:
    board: list
    turn: str
    castling: str            # subset of "KQkq", in that order
    skipped: int             # square just skipped by a pawn, or None
    halfmove: int
    fullmove: int

    def attacked(self, square, by):
        """Whether any piece of colour `by` attacks the square."""
        board = self.board
        own = str.upper if by == WHITE else str.lower
        if any(board[s] == own("p") for s in PAWN_ATTACKS[enemy(by)][square]):
            return True
        if any(board[s] == own("n") for s in KNIGHT_MOVES[square]):
            return True
        if any(board[s] == own("k") for s in KING_MOVES[square]):
            return True
        for rays, sliders in ((ORTHOGONAL_RAYS, (own("r"), own("q"))),
                              (DIAGONAL_RAYS, (own("b"), own("q")))):
            for ray in rays[square]:
                for s in ray:
                    if board[s]:
                        if board[s] in sliders:
                            return True
                        break
        return False

    def in_check(self, color):
        king = self.board.index("K" if color == WHITE else "k")
        return self.attacked(king, enemy(color))

    def legal_moves(self):
        mover = self.turn
        return [m for m in self._pseudo_moves()
                if not self.after(m).in_check(mover)]

    def _pseudo_moves(self):
        for square, piece in enumerate(self.board):
            if not piece or color_of(piece) != self.turn:
                continue
            kind = piece.lower()
            if kind == "p":
                yield from self._pawn_moves(square)
            elif kind in SLIDER_RAYS:
                for ray in SLIDER_RAYS[kind][square]:
                    for target in ray:
                        occupant = self.board[target]
                        if not occupant:
                            yield Move(square, target)
                            continue
                        if color_of(occupant) != self.turn:
                            yield Move(square, target)
                        break
            else:
                table = KNIGHT_MOVES if kind == "n" else KING_MOVES
                for target in table[square]:
                    occupant = self.board[target]
                    if not occupant or color_of(occupant) != self.turn:
                        yield Move(square, target)
        yield from self._castling_moves()

    def _pawn_moves(self, square):
        forward, start_rank, last_rank = (
            (8, 1, 7) if self.turn == WHITE else (-8, 6, 0))

        def advance(target, **extra):
            if target // 8 == last_rank:
                for promotion in PROMOTIONS:
                    yield Move(square, target, promotion)
            else:
                yield Move(square, target, **extra)

        ahead = square + forward
        if not self.board[ahead]:
            yield from advance(ahead)
            if square // 8 == start_rank and not self.board[ahead + forward]:
                yield Move(square, ahead + forward)
        for target in PAWN_ATTACKS[self.turn][square]:
            occupant = self.board[target]
            if occupant and color_of(occupant) != self.turn:
                yield from advance(target)
            elif target == self.skipped:
                yield Move(square, target, en_passant=True)

    def _castling_moves(self):
        for castle in CASTLES:
            if (castle.right in self.castling
                    and color_of(castle.right) == self.turn
                    and not any(self.board[s] for s in castle.empty)
                    and not any(self.attacked(s, enemy(self.turn))
                                for s in castle.safe)):
                yield Move(castle.king_from, castle.king_to, castle=castle)

    def is_capture(self, move):
        return move.en_passant or self.board[move.target] is not None

    def after(self, move):
        """The position reached by playing a pseudo-legal move."""
        board = self.board.copy()
        piece = board[move.source]
        pawn = piece.lower() == "p"
        reset_clock = pawn or self.is_capture(move)

        board[move.source] = None
        if move.promotion:
            piece = (move.promotion.upper() if self.turn == WHITE
                     else move.promotion)
        board[move.target] = piece
        if move.en_passant:
            board[move.target + (-8 if self.turn == WHITE else 8)] = None
        if move.castle:
            board[move.castle.rook_to] = board[move.castle.rook_from]
            board[move.castle.rook_from] = None

        # A right is lost once its king or rook square is left or captured on.
        touched = (move.source, move.target)
        castling = "".join(
            c.right for c in CASTLES
            if c.right in self.castling
            and c.king_from not in touched and c.rook_from not in touched)
        double = pawn and abs(move.target - move.source) == 16
        return Position(
            board, enemy(self.turn), castling,
            (move.source + move.target) // 2 if double else None,
            0 if reset_clock else self.halfmove + 1,
            self.fullmove + (self.turn == BLACK))

    def material(self):
        return sum(MATERIAL[p.lower()] * (1 if p.isupper() else -1)
                   for p in self.board if p)

    def insufficient_material(self):
        others = [p.lower() for p in self.board if p and p.lower() != "k"]
        return not others or (len(others) == 1 and others[0] in "nb")


# --------------------------------------------------------------------------
# FEN
# --------------------------------------------------------------------------

def parse_placement(text):
    ranks = text.split("/")
    if len(ranks) != 8 or re.search(r"[0-9]{2}", text):
        raise ValueError
    board = []
    for rank in reversed(ranks):
        if not re.fullmatch(r"[pnbrqkPNBRQK1-8]+", rank):
            raise ValueError
        squares = []
        for char in rank:
            squares += [None] * int(char) if char.isdigit() else [char]
        if len(squares) != 8:
            raise ValueError
        board += squares
    if board.count("K") != 1 or board.count("k") != 1:
        raise ValueError
    if any(p and p.lower() == "p" for p in board[:8] + board[56:]):
        raise ValueError
    return board


def parse_fen(fields):
    """Build a Position from the six FEN fields; ValueError if invalid."""
    if len(fields) != 6:
        raise ValueError
    placement, turn, castling, passant, halfmove, fullmove = fields
    board = parse_placement(placement)
    if turn not in (WHITE, BLACK):
        raise ValueError

    if castling == "-":
        castling = ""
    elif not re.fullmatch(r"K?Q?k?q?", castling) or not castling:
        raise ValueError
    for castle in CASTLES:
        if castle.right in castling:
            king, rook = ("K", "R") if castle.right.isupper() else ("k", "r")
            if board[castle.king_from] != king or board[castle.rook_from] != rook:
                raise ValueError

    skipped = None
    if passant != "-":
        rank, forward, pawn = (("6", -8, "p") if turn == WHITE
                               else ("3", 8, "P"))
        if not re.fullmatch(f"[a-h]{rank}", passant):
            raise ValueError
        skipped = square_index(passant)
        if (board[skipped] or board[skipped - forward]
                or board[skipped + forward] != pawn):
            raise ValueError

    if not (re.fullmatch(r"[0-9]{1,4}", halfmove)
            and re.fullmatch(r"[0-9]{1,4}", fullmove) and int(fullmove)):
        raise ValueError
    position = Position(board, turn, castling, skipped,
                        int(halfmove), int(fullmove))
    if position.in_check(enemy(turn)):
        raise ValueError
    return position


def placement_field(board):
    ranks = []
    for rank in range(7, -1, -1):
        row = "".join(p or "1" for p in board[rank * 8:rank * 8 + 8])
        ranks.append(re.sub("1+", lambda m: str(len(m[0])), row))
    return "/".join(ranks)


def key_fields(position, legal):
    """The first four FEN fields, which also identify repetitions."""
    passant = "-"
    if any(m.en_passant for m in legal):
        passant = square_name(position.skipped)
    return (f"{placement_field(position.board)} {position.turn} "
            f"{position.castling or '-'} {passant}")


# --------------------------------------------------------------------------
# Algebraic notation
# --------------------------------------------------------------------------

def san_parts(position, move, legal):
    """(SAN without check marks, the same with the origin left out)."""
    if move.castle:
        text = "O-O" if move.target > move.source else "O-O-O"
        return text, None
    piece = position.board[move.source]
    kind = piece.lower()
    capture = "x" if position.is_capture(move) else ""
    target = square_name(move.target)
    if kind == "p":
        origin = FILES[move.source % 8] if capture else ""
        promotion = "=" + move.promotion.upper() if move.promotion else ""
        return origin + capture + target + promotion, None

    rivals = [m.source for m in legal
              if m.target == move.target and m.source != move.source
              and position.board[m.source] == piece]
    origin = ""
    if rivals:
        name = square_name(move.source)
        if all(r % 8 != move.source % 8 for r in rivals):
            origin = name[0]
        elif all(r // 8 != move.source // 8 for r in rivals):
            origin = name[1]
        else:
            origin = name
    letter = kind.upper()
    return letter + origin + capture + target, letter + capture + target


def check_suffix(position_after):
    if not position_after.in_check(position_after.turn):
        return ""
    return "+" if position_after.legal_moves() else "#"


# --------------------------------------------------------------------------
# The game
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Outcome:
    score: str
    reason: str

    def __str__(self):
        return f"result {self.score} {self.reason}"


@dataclass(frozen=True)
class State:
    """One position of the game with everything derived from it."""
    position: Position
    legal: list
    key: str
    outcome: Outcome
    san: str = ""            # the move that led here


def judge(position, legal, occurrences):
    if not legal:
        if position.in_check(position.turn):
            return Outcome("1-0" if position.turn == BLACK else "0-1",
                           "checkmate")
        return Outcome("1/2-1/2", "stalemate")
    if position.insufficient_material():
        return Outcome("1/2-1/2", "insufficient material")
    if position.halfmove >= 100:
        return Outcome("1/2-1/2", "fifty moves")
    if occurrences >= 3:
        return Outcome("1/2-1/2", "repetition")
    return None


class Game:
    def __init__(self, position):
        self.states = []
        self.seen = Counter()
        self._push(position, "")

    def _push(self, position, san):
        legal = position.legal_moves()
        key = key_fields(position, legal)
        self.seen[key] += 1
        outcome = judge(position, legal, self.seen[key])
        self.states.append(State(position, legal, key, outcome, san))

    @property
    def current(self):
        return self.states[-1]

    def find_move(self, text):
        state = self.current
        if state.outcome:
            raise CommandError("game over")
        wanted = text[:-1] if text.endswith(("+", "#")) else text
        without_origin = 0
        for move in state.legal:
            san, short = san_parts(state.position, move, state.legal)
            if wanted in (san, move.coordinates):
                return move
            without_origin += wanted == short
        kind = "ambiguous" if without_origin > 1 else "illegal"
        raise CommandError(f"{kind} move {text}")

    def play(self, text):
        """Play one move; return its numbered notation, e.g. "3... Nf6"."""
        move = self.find_move(text)
        position = self.current.position
        after = position.after(move)
        san = san_parts(position, move, self.current.legal)[0] + check_suffix(after)
        dots = "." if position.turn == WHITE else "..."
        self._push(after, san)
        return f"{position.fullmove}{dots} {san}"

    def undo(self, count):
        if count >= len(self.states):
            raise CommandError("nothing to undo")
        for _ in range(count):
            self.seen[self.states.pop().key] -= 1

    def fen(self):
        state = self.current
        return (f"{state.key} {state.position.halfmove} "
                f"{state.position.fullmove}")

    def moves(self, source=None):
        state = self.current
        if state.outcome:
            return []
        return sorted(
            san_parts(state.position, m, state.legal)[0]
            + check_suffix(state.position.after(m))
            for m in state.legal if source is None or m.source == source)

    def status(self):
        state = self.current
        if state.outcome:
            return str(state.outcome)
        position = state.position
        side = "white" if position.turn == WHITE else "black"
        material = position.material()
        text = (f"{side} to move; legal {len(state.legal)}; material "
                f"{'+' if material > 0 else ''}{material}")
        return text + ("; check" if position.in_check(position.turn) else "")

    def pgn_words(self):
        words = []
        for index, (before, state) in enumerate(zip(self.states,
                                                    self.states[1:])):
            number, turn = before.position.fullmove, before.position.turn
            if turn == WHITE:
                words.append(f"{number}.")
            elif index == 0:
                words.append(f"{number}...")
            words.append(state.san)
        outcome = self.current.outcome
        words.append(outcome.score if outcome else "*")
        return words


def wrap(words, width=60):
    lines = [words[0]]
    for word in words[1:]:
        if len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def require(condition):
    if not condition:
        raise CommandError("bad command")


class Referee:
    """Turns command words into operations on the current game."""

    def __init__(self, emit=print):
        self.emit = emit
        self.game = Game(parse_fen(START_FEN.split()))

    def run(self, words):
        name, args = words[0], words[1:]
        handler = getattr(self, "cmd_" + name, None)
        require(handler is not None)
        handler(args)

    def _announce_outcome(self):
        if self.game.current.outcome:
            self.emit(str(self.game.current.outcome))

    def cmd_go(self, args):
        require(args)
        for text in args:
            self.emit(self.game.play(text))
            self._announce_outcome()

    def cmd_undo(self, args):
        require(len(args) <= 1)
        count = 1
        if args:
            require(re.fullmatch(r"[0-9]{1,4}", args[0]) and int(args[0]))
            count = int(args[0])
        self.game.undo(count)
        self.emit(f"undone {count}")

    def cmd_fen(self, args):
        try:
            position = parse_fen(args)
        except ValueError:
            raise CommandError("bad fen") from None
        self.game = Game(position)
        self.emit("loaded")
        self._announce_outcome()

    def cmd_export(self, args):
        require(not args)
        self.emit(self.game.fen())

    def cmd_moves(self, args):
        require(len(args) <= 1)
        source = None
        if args:
            require(re.fullmatch(r"[a-h][1-8]", args[0]))
            source = square_index(args[0])
        self.emit(" ".join(self.game.moves(source)) or "none")

    def cmd_status(self, args):
        require(not args)
        self.emit(self.game.status())

    def cmd_pgn(self, args):
        require(not args)
        for line in wrap(self.game.pgn_words()):
            self.emit(line)


def main():
    referee = Referee()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [w for w in re.split(r"[ \t\r]+", line) if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            referee.run(words)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
