"""A chess referee driven by commands on standard input.

Layers, from bottom to top:
  * board geometry and Position - rules of movement, immutable positions
  * FEN and SAN                 - reading and writing notation
  * Game                        - move history, results, undo
  * Interpreter                 - command parsing and output

Squares are numbered 0-63: a1 = 0, b1 = 1, ..., h8 = 63. A board is a sequence
of 64 characters in FEN notation, with "." for an empty square.
"""

import re
import sys
from collections import Counter
from functools import cached_property
from typing import NamedTuple, Optional

EMPTY = "."
PIECE_VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 0}
PROMOTIONS = "QRBN"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PGN_WIDTH = 60


class CommandError(Exception):
    """A command that fails; the text is the message."""


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

STRAIGHT = ((0, 1), (0, -1), (1, 0), (-1, 0))
DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_JUMPS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))


def square_name(square):
    return "abcdefgh"[square % 8] + str(square // 8 + 1)


SQUARES = {square_name(square): square for square in range(64)}


def ray(square, step):
    """The squares from (not including) square to the edge of the board."""
    file, rank = square % 8 + step[0], square // 8 + step[1]
    squares = []
    while 0 <= file < 8 and 0 <= rank < 8:
        squares.append(rank * 8 + file)
        file += step[0]
        rank += step[1]
    return squares


def rays_table(steps):
    """Per square, the non-empty rays in the given directions."""
    return [[r for r in (ray(square, step) for step in steps) if r]
            for square in range(64)]


def steps_table(steps):
    """Per square, the squares a single step away, as rays of length one."""
    return [[r[:1] for r in rays] for rays in rays_table(steps)]


STRAIGHT_RAYS = rays_table(STRAIGHT)
DIAGONAL_RAYS = rays_table(DIAGONAL)
KNIGHT_STEPS = steps_table(KNIGHT_JUMPS)
KING_STEPS = steps_table(STRAIGHT + DIAGONAL)

# Piece letter -> per square, the rays along which the piece moves.
PIECE_RAYS = {
    "N": KNIGHT_STEPS,
    "B": DIAGONAL_RAYS,
    "R": STRAIGHT_RAYS,
    "Q": rays_table(STRAIGHT + DIAGONAL),
    "K": KING_STEPS,
}

# White? -> per square, the squares a pawn of that colour there attacks.
PAWN_ATTACKS = {
    True: [[r[0] for r in rays] for rays in rays_table(((-1, 1), (1, 1)))],
    False: [[r[0] for r in rays] for rays in rays_table(((-1, -1), (1, -1)))],
}


class Castling(NamedTuple):
    king_from: int
    king_to: int
    rook_from: int
    rook_to: int
    must_be_empty: tuple


def castling(rank, king_to, rook_from, rook_to, between):
    def at(file):
        return SQUARES[file + rank]
    return Castling(at("e"), at(king_to), at(rook_from), at(rook_to),
                    tuple(map(at, between)))


# Keyed by the castling letters of FEN.
CASTLINGS = {
    "K": castling("1", "g", "h", "f", "fg"),
    "Q": castling("1", "c", "a", "d", "bcd"),
    "k": castling("8", "g", "h", "f", "fg"),
    "q": castling("8", "c", "a", "d", "bcd"),
}


# --------------------------------------------------------------------------
# Position
# --------------------------------------------------------------------------

class Move(NamedTuple):
    origin: int
    target: int
    promotion: str = ""  # upper-case piece letter

    @property
    def coordinates(self):
        return (square_name(self.origin) + square_name(self.target)
                + self.promotion.lower())


def is_attacked(board, square, by_white):
    """Whether a side attacks a square."""
    def own(letters):
        return letters if by_white else letters.lower()

    pawn = own("P")
    # A pawn attacks the square from where a pawn of the other colour on the
    # square would attack.
    if any(board[s] == pawn for s in PAWN_ATTACKS[not by_white][square]):
        return True
    for table, pieces in ((KNIGHT_STEPS, own("N")), (KING_STEPS, own("K")),
                          (STRAIGHT_RAYS, own("RQ")), (DIAGONAL_RAYS, own("BQ"))):
        for squares in table[square]:
            for s in squares:
                if board[s] != EMPTY:
                    if board[s] in pieces:
                        return True
                    break
    return False


class Position:
    """An immutable chess position.

    en_passant is the square skipped by the last move if that was a double
    pawn step, whether or not a capture there is possible.
    """

    def __init__(self, board, white_to_move, castling_rights, en_passant,
                 halfmove_clock, move_number):
        self.board = board
        self.white_to_move = white_to_move
        self.castling_rights: str = castling_rights
        self.en_passant: Optional[int] = en_passant
        self.halfmove_clock = halfmove_clock
        self.move_number = move_number

    def king_attacked(self, white):
        """Whether the king of the given colour is attacked."""
        king = self.board.index("K" if white else "k")
        return is_attacked(self.board, king, not white)

    @cached_property
    def in_check(self):
        return self.king_attacked(self.white_to_move)

    @cached_property
    def legal_moves(self):
        return list(self._generate_legal_moves())

    @cached_property
    def has_legal_move(self):
        return next(self._generate_legal_moves(), None) is not None

    def _generate_legal_moves(self):
        for move in self._pseudo_legal_moves():
            if not self.after(move).king_attacked(self.white_to_move):
                yield move
        yield from self._castling_moves()

    def _pseudo_legal_moves(self):
        """Moves other than castling that may leave the king attacked."""
        for square, piece in enumerate(self.board):
            if piece == EMPTY or piece.isupper() != self.white_to_move:
                continue
            if piece in "Pp":
                yield from self._pawn_moves(square)
                continue
            for squares in PIECE_RAYS[piece.upper()][square]:
                for target in squares:
                    occupant = self.board[target]
                    if occupant == EMPTY or occupant.isupper() != self.white_to_move:
                        yield Move(square, target)
                    if occupant != EMPTY:
                        break

    def _pawn_moves(self, square):
        forward, start_rank, last_rank = (8, 1, 7) if self.white_to_move else (-8, 6, 0)
        targets = []
        if self.board[square + forward] == EMPTY:
            targets.append(square + forward)
            if (square // 8 == start_rank
                    and self.board[square + 2 * forward] == EMPTY):
                targets.append(square + 2 * forward)
        for target in PAWN_ATTACKS[self.white_to_move][square]:
            occupant = self.board[target]
            if target == self.en_passant or (
                    occupant != EMPTY and occupant.isupper() != self.white_to_move):
                targets.append(target)
        for target in targets:
            if target // 8 == last_rank:
                for promotion in PROMOTIONS:
                    yield Move(square, target, promotion)
            else:
                yield Move(square, target)

    def _castling_moves(self):
        for right in self.castling_rights:
            if right.isupper() != self.white_to_move:
                continue
            way = CASTLINGS[right]
            if any(self.board[s] != EMPTY for s in way.must_be_empty):
                continue
            # The king passes exactly the square where the rook ends up.
            if not any(is_attacked(self.board, s, not self.white_to_move)
                       for s in (way.king_from, way.rook_to, way.king_to)):
                yield Move(way.king_from, way.king_to)

    def castling_way(self, move):
        """The Castling a legal move performs, or None."""
        if self.board[move.origin] in "Kk" and abs(move.target - move.origin) == 2:
            return next(way for way in CASTLINGS.values()
                        if way.king_to == move.target)
        return None

    def is_en_passant(self, move):
        return self.board[move.origin] in "Pp" and move.target == self.en_passant

    def is_capture(self, move):
        return self.board[move.target] != EMPTY or self.is_en_passant(move)

    def after(self, move):
        """The position after a (pseudo-)legal move."""
        board = list(self.board)
        piece = board[move.origin]
        board[move.origin] = EMPTY
        board[move.target] = piece
        if move.promotion:
            board[move.target] = (move.promotion if self.white_to_move
                                  else move.promotion.lower())
        if self.is_en_passant(move):
            board[move.target + (-8 if self.white_to_move else 8)] = EMPTY
        way = self.castling_way(move)
        if way:
            board[way.rook_to] = board[way.rook_from]
            board[way.rook_from] = EMPTY

        is_pawn = piece in "Pp"
        double_step = is_pawn and abs(move.target - move.origin) == 16
        return Position(
            board, not self.white_to_move, self._rights_after(move),
            (move.origin + move.target) // 2 if double_step else None,
            0 if is_pawn or self.is_capture(move) else self.halfmove_clock + 1,
            self.move_number + (not self.white_to_move))

    def _rights_after(self, move):
        """Rights are lost when a king or rook leaves home or is captured."""
        return "".join(
            right for right in self.castling_rights
            if CASTLINGS[right].king_from not in move[:2]
            and CASTLINGS[right].rook_from not in move[:2])

    @property
    def material(self):
        """White's material minus Black's."""
        return sum(PIECE_VALUES[piece.upper()] * (1 if piece.isupper() else -1)
                   for piece in self.board if piece != EMPTY)

    @property
    def insufficient_material(self):
        others = [p for p in self.board if p != EMPTY and p not in "Kk"]
        return not others or (len(others) == 1 and others[0] in "NnBb")


# --------------------------------------------------------------------------
# FEN
# --------------------------------------------------------------------------

CASTLING_FIELD = re.compile(r"-|(?=.)K?Q?k?q?")
NUMBER = re.compile(r"[0-9]{1,4}")


class BadFen(Exception):
    pass


def require(condition):
    if not condition:
        raise BadFen


def parse_fen(fields):
    """The Position for the words of a FEN; raises BadFen if invalid."""
    require(len(fields) == 6)
    placement, side, rights, en_passant, halfmove_clock, move_number = fields
    board = parse_placement(placement)
    require(side in ("w", "b"))
    white_to_move = side == "w"
    require(NUMBER.fullmatch(halfmove_clock))
    require(NUMBER.fullmatch(move_number) and int(move_number) > 0)
    position = Position(
        board, white_to_move, parse_castling_rights(rights, board),
        parse_en_passant(en_passant, board, white_to_move),
        int(halfmove_clock), int(move_number))
    require(not position.king_attacked(not white_to_move))
    return position


def parse_placement(text):
    require(not re.search(r"[0-9]{2}", text))
    ranks = text.split("/")
    require(len(ranks) == 8)
    board = []
    for rank in reversed(ranks):
        require(re.fullmatch(r"[1-8PNBRQKpnbrqk]+", rank))
        squares = re.sub(r"[1-8]", lambda digit: EMPTY * int(digit[0]), rank)
        require(len(squares) == 8)
        board += squares
    require(board.count("K") == 1 and board.count("k") == 1)
    require(not any(piece in "Pp" for piece in board[:8] + board[56:]))
    return board


def parse_castling_rights(text, board):
    require(CASTLING_FIELD.fullmatch(text))
    if text == "-":
        return ""
    for right in text:
        king, rook = ("K", "R") if right.isupper() else ("k", "r")
        way = CASTLINGS[right]
        require(board[way.king_from] == king and board[way.rook_from] == rook)
    return text


def parse_en_passant(text, board, white_to_move):
    if text == "-":
        return None
    require(text in SQUARES)
    square = SQUARES[text]
    rank, origin, pawn_square, pawn = (
        (5, square + 8, square - 8, "p") if white_to_move
        else (2, square - 8, square + 8, "P"))
    require(square // 8 == rank)
    require(board[square] == EMPTY and board[origin] == EMPTY)
    require(board[pawn_square] == pawn)
    return square


def format_placement(board):
    ranks = ["".join(board[start:start + 8]) for start in range(56, -1, -8)]
    return re.sub(r"\.+", lambda run: str(len(run[0])), "/".join(ranks))


def repetition_key(position):
    """The first four FEN fields, which identify a repeated position."""
    can_capture = position.en_passant is not None and any(
        map(position.is_en_passant, position.legal_moves))
    return " ".join((
        format_placement(position.board),
        "w" if position.white_to_move else "b",
        position.castling_rights or "-",
        square_name(position.en_passant) if can_capture else "-"))


def format_fen(position):
    return (f"{repetition_key(position)} {position.halfmove_clock}"
            f" {position.move_number}")


# --------------------------------------------------------------------------
# SAN
# --------------------------------------------------------------------------

def san_with_origin(position, move, origin):
    """SAN of a move other than castling, with the given origin text and
    without + or #."""
    piece = position.board[move.origin].upper()
    return "".join((
        "" if piece == "P" else piece,
        origin,
        "x" if position.is_capture(move) else "",
        square_name(move.target),
        "=" + move.promotion if move.promotion else ""))


def san_origin(position, move):
    """The origin that SAN needs to tell the move from others."""
    piece = position.board[move.origin]
    file, rank = square_name(move.origin)
    if piece in "Pp":
        return file if position.is_capture(move) else ""
    rivals = [square_name(other.origin) for other in position.legal_moves
              if other.target == move.target and other.origin != move.origin
              and position.board[other.origin] == piece]
    if not rivals:
        return ""
    if all(rival[0] != file for rival in rivals):
        return file
    if all(rival[1] != rank for rival in rivals):
        return rank
    return file + rank


def plain_san(position, move):
    """SAN of a legal move without + or #."""
    if position.castling_way(move):
        return "O-O" if move.target > move.origin else "O-O-O"
    return san_with_origin(position, move, san_origin(position, move))


def full_san(position, move):
    after = position.after(move)
    suffix = ""
    if after.in_check:
        suffix = "+" if after.has_legal_move else "#"
    return plain_san(position, move) + suffix


def find_move(position, text):
    """The legal move meant by the text; raises CommandError if none."""
    wanted = text[:-1] if text.endswith(("+", "#")) else text
    for move in position.legal_moves:
        if wanted in (move.coordinates, plain_san(position, move)):
            return move
    candidates = [move for move in position.legal_moves
                  if position.board[move.origin] not in "Pp"
                  and san_with_origin(position, move, "") == wanted]
    kind = "ambiguous" if len(candidates) >= 2 else "illegal"
    raise CommandError(f"{kind} move {text}")


# --------------------------------------------------------------------------
# Game
# --------------------------------------------------------------------------

class Result(NamedTuple):
    score: str
    reason: str

    def __str__(self):
        return f"result {self.score} {self.reason}"


class Game:
    """A game from some position on. The game ends by itself."""

    def __init__(self, position):
        self.positions = [position]
        self.sans = []
        self._keys = Counter([repetition_key(position)])
        self.result = self._find_result()

    @property
    def position(self):
        return self.positions[-1]

    def play(self, text):
        """Play a move given as text and return its SAN."""
        if self.result:
            raise CommandError("game over")
        move = find_move(self.position, text)
        san = full_san(self.position, move)
        self.positions.append(self.position.after(move))
        self.sans.append(san)
        self._keys[repetition_key(self.position)] += 1
        self.result = self._find_result()
        return san

    def undo(self, count):
        if count > len(self.sans):
            raise CommandError("nothing to undo")
        for _ in range(count):
            self._keys[repetition_key(self.position)] -= 1
            self.positions.pop()
            self.sans.pop()
        self.result = self._find_result()

    def _find_result(self):
        position = self.position
        if not position.has_legal_move:
            if position.in_check:
                return Result("0-1" if position.white_to_move else "1-0", "checkmate")
            return Result("1/2-1/2", "stalemate")
        if position.insufficient_material:
            return Result("1/2-1/2", "insufficient material")
        if position.halfmove_clock >= 100:
            return Result("1/2-1/2", "fifty moves")
        if self._keys[repetition_key(position)] >= 3:
            return Result("1/2-1/2", "repetition")
        return None

    def pgn_words(self):
        words = []
        for position, san in zip(self.positions, self.sans):
            if position.white_to_move:
                words.append(f"{position.move_number}.")
            elif not words:
                words.append(f"{position.move_number}...")
            words.append(san)
        words.append(self.result.score if self.result else "*")
        return words


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def pack_words(words, width):
    """Join words into lines, each as long as the width allows."""
    lines = []
    for word in words:
        if lines and len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


class Interpreter:
    def __init__(self, emit):
        self._emit = emit
        self._game = Game(parse_fen(START_FEN.split()))

    def run(self, words):
        match words:
            case ["go", _, *_]:
                self._go(words[1:])
            case ["undo"]:
                self._undo("1")
            case ["undo", count]:
                self._undo(count)
            case ["fen", *fields]:
                self._load(fields)
            case ["export"]:
                self._emit(format_fen(self._game.position))
            case ["moves"]:
                self._list_moves(self._legal_moves())
            case ["moves", square] if square in SQUARES:
                self._list_moves([move for move in self._legal_moves()
                                  if move.origin == SQUARES[square]])
            case ["status"]:
                self._status()
            case ["pgn"]:
                for line in pack_words(self._game.pgn_words(), PGN_WIDTH):
                    self._emit(line)
            case _:
                raise CommandError("bad command")

    def _go(self, moves):
        for text in moves:
            before = self._game.position
            san = self._game.play(text)
            dots = "." if before.white_to_move else "..."
            self._emit(f"{before.move_number}{dots} {san}")
            self._emit_result()

    def _undo(self, count):
        if not NUMBER.fullmatch(count) or int(count) == 0:
            raise CommandError("bad command")
        self._game.undo(int(count))
        self._emit(f"undone {int(count)}")

    def _load(self, fields):
        try:
            self._game = Game(parse_fen(fields))
        except BadFen:
            raise CommandError("bad fen") from None
        self._emit("loaded")
        self._emit_result()

    def _emit_result(self):
        if self._game.result:
            self._emit(str(self._game.result))

    def _legal_moves(self):
        return [] if self._game.result else self._game.position.legal_moves

    def _list_moves(self, moves):
        sans = sorted(full_san(self._game.position, move) for move in moves)
        self._emit(" ".join(sans) or "none")

    def _status(self):
        if self._game.result:
            self._emit_result()
            return
        position = self._game.position
        side = "white" if position.white_to_move else "black"
        material = f"{position.material:+}" if position.material else "0"
        check = "; check" if position.in_check else ""
        self._emit(f"{side} to move; legal {len(position.legal_moves)};"
                   f" material {material}{check}")


def main():
    interpreter = Interpreter(print)
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            interpreter.run(words)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
