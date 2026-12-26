"""A chess referee driven by commands on standard input.

Layers, from the bottom up:
  * board geometry and attack detection
  * Position: an immutable position with its legal moves, SAN and FEN
  * parse_fen: strict FEN validation
  * Game: the history, repetition counting and results
  * Referee: the commands

Squares are numbered 0-63 from a1, b1, ... to h8. A board is a sequence of
64 characters: FEN piece letters (upper case is White) or "." for empty.
"""

import re
import sys
from collections import Counter, namedtuple
from functools import cached_property

EMPTY = "."
FILES = "abcdefgh"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PIECE_VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 0}
PROMOTIONS = "QRBN"
FIFTY_MOVES_CLOCK = 100
PGN_WIDTH = 60


class CommandError(Exception):
    """A command was rejected; the message is shown to the user."""


class FenError(ValueError):
    """A FEN is not valid."""


# --------------------------------------------------------------------------
# Geometry

def square_name(square):
    return FILES[square % 8] + str(square // 8 + 1)


def parse_square(name):
    """Return the square's number, or None if name is not a square."""
    if not re.fullmatch("[a-h][1-8]", name):
        return None
    return FILES.index(name[0]) + 8 * (int(name[1]) - 1)


STRAIGHT = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_JUMPS = ((1, 2), (2, 1), (2, -1), (1, -2),
                (-1, -2), (-2, -1), (-2, 1), (-1, 2))


def ray(square, step, limit=7):
    """List the squares from square (excluded) in the direction of step."""
    result = []
    file, rank = square % 8 + step[0], square // 8 + step[1]
    while 0 <= file < 8 and 0 <= rank < 8 and len(result) < limit:
        result.append(8 * rank + file)
        file, rank = file + step[0], rank + step[1]
    return result


def rays_from_all(steps, limit=7):
    """For every square, list its non-empty rays in the given directions."""
    return [[r for r in (ray(square, step, limit) for step in steps) if r]
            for square in range(64)]


STRAIGHT_RAYS = rays_from_all(STRAIGHT)
DIAGONAL_RAYS = rays_from_all(DIAGONAL)
KNIGHT_RAYS = rays_from_all(KNIGHT_JUMPS, 1)
KING_RAYS = rays_from_all(STRAIGHT + DIAGONAL, 1)

# Every piece but the pawn moves and captures along rays.
PIECE_RAYS = {
    "N": KNIGHT_RAYS,
    "B": DIAGONAL_RAYS,
    "R": STRAIGHT_RAYS,
    "Q": [a + b for a, b in zip(STRAIGHT_RAYS, DIAGONAL_RAYS)],
    "K": KING_RAYS,
}

# Squares a pawn attacks, by colour (True is White) and square.
PAWN_ATTACKS = {
    white: [[r[0] for r in rays] for rays in
            rays_from_all(((-1, step), (1, step)), 1)]
    for white, step in ((True, 1), (False, -1))}


def is_attacked(board, square, by_white):
    """True if a piece of the given colour attacks the square."""
    def own(letters):
        return letters if by_white else letters.lower()

    pawn, knight, king = own("P"), own("N"), own("K")
    if any(board[s] == pawn for s in PAWN_ATTACKS[not by_white][square]):
        return True
    if any(board[r[0]] == knight for r in KNIGHT_RAYS[square]):
        return True
    if any(board[r[0]] == king for r in KING_RAYS[square]):
        return True
    for rays, sliders in ((STRAIGHT_RAYS, own("RQ")), (DIAGONAL_RAYS, own("BQ"))):
        for r in rays[square]:
            for s in r:
                if board[s] != EMPTY:
                    if board[s] in sliders:
                        return True
                    break
    return False


# --------------------------------------------------------------------------
# Castling

Castling = namedtuple("Castling", "right king rook king_from king_to "
                                  "rook_from rook_to between san")


def make_castling(right):
    king = "K" if right.isupper() else "k"
    rook = "R" if right.isupper() else "r"
    home = 0 if right.isupper() else 56
    if right in "Kk":
        return Castling(right, king, rook, home + 4, home + 6,
                        home + 7, home + 5, (home + 5, home + 6), "O-O")
    return Castling(right, king, rook, home + 4, home + 2,
                    home, home + 3, (home + 1, home + 2, home + 3), "O-O-O")


CASTLINGS = {right: make_castling(right) for right in "KQkq"}
CASTLING_BY_MOVE = {(c.king, c.king_from, c.king_to): c
                    for c in CASTLINGS.values()}


# --------------------------------------------------------------------------
# Positions

class Move(namedtuple("Move", "origin target promotion")):
    """promotion is one of QRBN, or an empty string."""

    __slots__ = ()

    @property
    def coordinates(self):
        return (square_name(self.origin) + square_name(self.target)
                + self.promotion.lower())


class Position:
    """An immutable position.

    en_passant is the square skipped by the pawn that just advanced two
    squares, or None, whether or not a capture there is possible.
    """

    def __init__(self, board, white_to_move, castling, en_passant, clock, number):
        self.board = board
        self.white_to_move = white_to_move
        self.castling = castling
        self.en_passant = en_passant
        self.clock = clock
        self.number = number

    # Facts about the position

    @cached_property
    def in_check(self):
        return self._king_attacked(self.board)

    def _king_attacked(self, board):
        """True if the side to move here has its king attacked on board."""
        king = board.index("K" if self.white_to_move else "k")
        return is_attacked(board, king, not self.white_to_move)

    @property
    def material(self):
        """White's material minus Black's."""
        return sum(PIECE_VALUES[piece.upper()] * (1 if piece.isupper() else -1)
                   for piece in self.board if piece != EMPTY)

    @property
    def insufficient_material(self):
        others = [piece for piece in self.board if piece not in ".Kk"]
        return not others or len(others) == 1 and others[0] in "NBnb"

    # Making moves

    def _castling_of(self, move):
        """Return the Castling that the move is, or None."""
        return CASTLING_BY_MOVE.get(
            (self.board[move.origin], move.origin, move.target)
        ) if abs(move.origin - move.target) == 2 else None

    def _is_en_passant(self, move):
        return (move.target == self.en_passant
                and self.board[move.origin] in "Pp"
                and move.origin % 8 != move.target % 8)

    def _is_capture(self, move):
        return self.board[move.target] != EMPTY or self._is_en_passant(move)

    def _board_after(self, move):
        board = list(self.board)
        piece = board[move.origin]
        if move.promotion:
            piece = move.promotion if self.white_to_move else move.promotion.lower()
        if self._is_en_passant(move):
            board[move.target + (-8 if self.white_to_move else 8)] = EMPTY
        castling = self._castling_of(move)
        if castling:
            board[castling.rook_from] = EMPTY
            board[castling.rook_to] = castling.rook
        board[move.origin] = EMPTY
        board[move.target] = piece
        return board

    def after(self, move):
        """Return the position after a legal move."""
        pawn_move = self.board[move.origin] in "Pp"
        touched = (move.origin, move.target)
        castling = "".join(
            right for right in self.castling
            if CASTLINGS[right].king_from not in touched
            and CASTLINGS[right].rook_from not in touched)
        en_passant = None
        if pawn_move and abs(move.origin - move.target) == 16:
            en_passant = (move.origin + move.target) // 2
        clock = 0 if pawn_move or self._is_capture(move) else self.clock + 1
        return Position(self._board_after(move), not self.white_to_move, castling,
                        en_passant, clock, self.number + (not self.white_to_move))

    # Generating moves

    @cached_property
    def legal_moves(self):
        moves = [move for move in self._candidate_moves()
                 if not self._king_attacked(self._board_after(move))]
        return moves + list(self._castling_moves())

    def _candidate_moves(self):
        """Yield all moves but castling, ignoring checks."""
        for square, piece in enumerate(self.board):
            if piece == EMPTY or piece.isupper() != self.white_to_move:
                continue
            if piece in "Pp":
                yield from self._pawn_moves(square)
            else:
                yield from self._piece_moves(square, piece.upper())

    def _piece_moves(self, square, kind):
        for r in PIECE_RAYS[kind][square]:
            for target in r:
                occupant = self.board[target]
                if occupant == EMPTY or occupant.isupper() != self.white_to_move:
                    yield Move(square, target, "")
                if occupant != EMPTY:
                    break

    def _pawn_moves(self, square):
        step = 8 if self.white_to_move else -8
        targets = []
        if self.board[square + step] == EMPTY:
            targets.append(square + step)
            on_home_rank = square // 8 == (1 if self.white_to_move else 6)
            if on_home_rank and self.board[square + 2 * step] == EMPTY:
                targets.append(square + 2 * step)
        for target in PAWN_ATTACKS[self.white_to_move][square]:
            occupant = self.board[target]
            if target == self.en_passant or (
                    occupant != EMPTY and occupant.isupper() != self.white_to_move):
                targets.append(target)
        for target in targets:
            for promotion in PROMOTIONS if target // 8 in (0, 7) else ("",):
                yield Move(square, target, promotion)

    def _castling_moves(self):
        if self.in_check:
            return
        for right in self.castling:
            castling = CASTLINGS[right]
            if (right.isupper() == self.white_to_move
                    and all(self.board[s] == EMPTY for s in castling.between)
                    and not any(is_attacked(self.board, s, not self.white_to_move)
                                for s in (castling.rook_to, castling.king_to))):
                yield Move(castling.king_from, castling.king_to, "")

    # Notation

    def san(self, move):
        """Return the full SAN of a legal move."""
        following = self.after(move)
        suffix = ""
        if following.in_check:
            suffix = "+" if following.legal_moves else "#"
        return self.plain_san(move) + suffix

    def plain_san(self, move):
        """Return the SAN of a legal move without + or #."""
        castling = self._castling_of(move)
        if castling:
            return castling.san
        if self.board[move.origin] in "Pp":
            text = square_name(move.target)
            if self._is_capture(move):
                text = FILES[move.origin % 8] + "x" + text
            return text + ("=" + move.promotion if move.promotion else "")
        return self._piece_san(move, self._disambiguation(move))

    def san_without_origin(self, move):
        """Return a piece move's plain SAN lacking any disambiguation."""
        return self._piece_san(move, "")

    def _piece_san(self, move, origin):
        return (self.board[move.origin].upper() + origin
                + ("x" if self._is_capture(move) else "")
                + square_name(move.target))

    def _disambiguation(self, move):
        rivals = [other.origin for other in self.legal_moves
                  if other.target == move.target and other.origin != move.origin
                  and self.board[other.origin] == self.board[move.origin]]
        name = square_name(move.origin)
        if not rivals:
            return ""
        if all(rival % 8 != move.origin % 8 for rival in rivals):
            return name[0]
        if all(rival // 8 != move.origin // 8 for rival in rivals):
            return name[1]
        return name

    def find_move(self, text):
        """Return the legal move written as text, or raise CommandError."""
        plain = text[:-1] if text[-1] in "+#" else text
        for move in self.legal_moves:
            if plain in (move.coordinates, self.plain_san(move)):
                return move
        matches = sum(1 for move in self.legal_moves
                      if self.board[move.origin] not in "Pp"
                      and self.san_without_origin(move) == plain)
        kind = "ambiguous" if matches >= 2 else "illegal"
        raise CommandError("%s move %s" % (kind, text))

    @cached_property
    def fen_fields(self):
        """The six FEN fields; en passant only if such a capture is legal."""
        ranks = []
        for start in range(56, -1, -8):
            rank = "".join(self.board[start:start + 8])
            ranks.append(re.sub(r"\.+", lambda run: str(len(run.group())), rank))
        en_passant = "-"
        if any(self._is_en_passant(move) for move in self.legal_moves):
            en_passant = square_name(self.en_passant)
        return ("/".join(ranks), "w" if self.white_to_move else "b",
                self.castling or "-", en_passant,
                str(self.clock), str(self.number))

    @property
    def repetition_key(self):
        return self.fen_fields[:4]


# --------------------------------------------------------------------------
# Reading FEN

def parse_placement(text):
    ranks = text.split("/")
    if len(ranks) != 8:
        raise FenError("wrong number of ranks")
    board = []
    for rank in reversed(ranks):
        if not re.fullmatch("[1-8PNBRQKpnbrqk]+", rank) or re.search("[1-8]{2}", rank):
            raise FenError("bad rank")
        squares = re.sub("[1-8]", lambda digit: EMPTY * int(digit.group()), rank)
        if len(squares) != 8:
            raise FenError("bad rank length")
        board += squares
    if board.count("K") != 1 or board.count("k") != 1:
        raise FenError("each side needs one king")
    if any(piece in "Pp" for piece in board[:8] + board[56:]):
        raise FenError("pawn on the first or last rank")
    return board


def parse_castling(text, board):
    if text == "-":
        return ""
    if not text or not re.fullmatch("K?Q?k?q?", text):
        raise FenError("bad castling field")
    for right in text:
        castling = CASTLINGS[right]
        if (board[castling.king_from] != castling.king
                or board[castling.rook_from] != castling.rook):
            raise FenError("king or rook not at home")
    return text


def parse_en_passant(text, board, white_to_move):
    if text == "-":
        return None
    square = parse_square(text)
    if square is None or square // 8 != (5 if white_to_move else 2):
        raise FenError("bad en passant square")
    forward = -8 if white_to_move else 8  # direction of the enemy pawn
    pawn = "p" if white_to_move else "P"
    if (board[square] != EMPTY or board[square - forward] != EMPTY
            or board[square + forward] != pawn):
        raise FenError("no pawn has just skipped the en passant square")
    return square


def parse_counter(text):
    if not re.fullmatch("[0-9]{1,4}", text):
        raise FenError("bad counter")
    return int(text)


def parse_fen(fields):
    """Return the Position given by FEN fields, or raise FenError."""
    if len(fields) != 6:
        raise FenError("a FEN has six fields")
    placement, side, castling, en_passant, clock, number = fields
    board = parse_placement(placement)
    if side not in ("w", "b"):
        raise FenError("bad side to move")
    white_to_move = side == "w"
    position = Position(board, white_to_move, parse_castling(castling, board),
                        parse_en_passant(en_passant, board, white_to_move),
                        parse_counter(clock), parse_counter(number))
    if position.number == 0:
        raise FenError("move number is zero")
    enemy_king = board.index("k" if white_to_move else "K")
    if is_attacked(board, enemy_king, white_to_move):
        raise FenError("the side not to move is in check")
    return position


# --------------------------------------------------------------------------
# Game

Result = namedtuple("Result", "score reason")


class Game:
    """A sequence of positions connected by moves."""

    def __init__(self, position):
        self.positions = [position]
        self.sans = []
        self.occurrences = Counter([position.repetition_key])
        self.result = self._find_result()

    @property
    def position(self):
        return self.positions[-1]

    def play(self, text):
        """Play the move written as text and return its SAN."""
        if self.result:
            raise CommandError("game over")
        move = self.position.find_move(text)
        san = self.position.san(move)
        self.sans.append(san)
        self.positions.append(self.position.after(move))
        self.occurrences[self.position.repetition_key] += 1
        self.result = self._find_result()
        return san

    def undo(self, count):
        if count > len(self.sans):
            raise CommandError("nothing to undo")
        for _ in range(count):
            self.occurrences[self.positions.pop().repetition_key] -= 1
            self.sans.pop()
        self.result = self._find_result()

    def _find_result(self):
        """Return the Result, or None while the game goes on."""
        position = self.position
        if not position.legal_moves:
            if position.in_check:
                return Result("0-1" if position.white_to_move else "1-0", "checkmate")
            return Result("1/2-1/2", "stalemate")
        if position.insufficient_material:
            return Result("1/2-1/2", "insufficient material")
        if position.clock >= FIFTY_MOVES_CLOCK:
            return Result("1/2-1/2", "fifty moves")
        if self.occurrences[position.repetition_key] >= 3:
            return Result("1/2-1/2", "repetition")
        return None

    def pgn_words(self):
        words = []
        for position, san in zip(self.positions, self.sans):
            if position.white_to_move:
                words.append("%d." % position.number)
            elif not words:
                words.append("%d..." % position.number)
            words.append(san)
        words.append(self.result.score if self.result else "*")
        return words


def wrap(words, width):
    """Pack words greedily into lines of at most width characters."""
    lines = [words[0]]
    for word in words[1:]:
        if len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


# --------------------------------------------------------------------------
# Commands

def bad_command():
    return CommandError("bad command")


class Referee:
    """Executes commands on one game; output is collected in self.output."""

    def __init__(self):
        self.output = []
        self.game = Game(parse_fen(START_FEN.split()))
        # name -> (handler, fewest operands, most operands or None)
        self.commands = {
            "go": (self.go, 1, None),
            "undo": (self.undo, 0, 1),
            "fen": (self.fen, 0, None),
            "export": (self.export, 0, 0),
            "moves": (self.moves, 0, 1),
            "status": (self.status, 0, 0),
            "pgn": (self.pgn, 0, 0),
        }

    def execute(self, words):
        name, operands = words[0], words[1:]
        if name not in self.commands:
            raise bad_command()
        handler, fewest, most = self.commands[name]
        if len(operands) < fewest or most is not None and len(operands) > most:
            raise bad_command()
        handler(*operands)

    def _print_result(self):
        self.output.append("result %s %s" % self.game.result)

    def go(self, *moves):
        for text in moves:
            position = self.game.position
            san = self.game.play(text)
            dots = "." if position.white_to_move else "..."
            self.output.append("%d%s %s" % (position.number, dots, san))
            if self.game.result:
                self._print_result()

    def undo(self, count="1"):
        if not re.fullmatch("[0-9]{1,4}", count) or int(count) == 0:
            raise bad_command()
        self.game.undo(int(count))
        self.output.append("undone %d" % int(count))

    def fen(self, *fields):
        try:
            position = parse_fen(fields)
        except FenError:
            raise CommandError("bad fen") from None
        self.game = Game(position)
        self.output.append("loaded")
        if self.game.result:
            self._print_result()

    def export(self):
        self.output.append(" ".join(self.game.position.fen_fields))

    def moves(self, square_word=None):
        origin = None
        if square_word is not None:
            origin = parse_square(square_word)
            if origin is None:
                raise bad_command()
        position = self.game.position
        sans = []
        if not self.game.result:
            sans = sorted(position.san(move) for move in position.legal_moves
                          if origin in (None, move.origin))
        self.output.append(" ".join(sans) or "none")

    def status(self):
        if self.game.result:
            self._print_result()
            return
        position = self.game.position
        material = position.material
        self.output.append("%s to move; legal %d; material %s%s" % (
            "white" if position.white_to_move else "black",
            len(position.legal_moves),
            "%+d" % material if material else "0",
            "; check" if position.in_check else ""))

    def pgn(self):
        self.output += wrap(self.game.pgn_words(), PGN_WIDTH)


def run(text):
    """Execute all commands in text and return the output lines."""
    referee = Referee()
    for number, line in enumerate(text.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            referee.execute(words)
        except CommandError as error:
            referee.output.append("line %d: %s" % (number, error))
    return referee.output


def main():
    sys.stdout.writelines(line + "\n" for line in run(sys.stdin.read()))


if __name__ == "__main__":
    main()
