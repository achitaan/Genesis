#!/usr/bin/env python3
"""A chess referee: keeps one game, checks moves and reports on it.

Layout:
  geometry     -- squares are 0..63 (a1 = 0, b1 = 1, ..., h8 = 63)
  Position     -- board state, legal move generation, making a move
  FEN          -- parsing with validation, and export
  notation     -- SAN and move input
  Game         -- history, results and reports
  commands     -- the command language

Pieces are letters as in FEN: upper case White, lower case Black, None empty.
"""
import re
import sys
from collections import Counter, namedtuple

WHITE, BLACK = "w", "b"
SIDE_NAMES = {WHITE: "white", BLACK: "black"}
FILES, RANKS = "abcdefgh", "12345678"
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
VALUES = {"P": 1, "N": 3, "B": 3, "R": 5, "Q": 9, "K": 0}

# promotion is None or one of "QRBN"
Move = namedtuple("Move", "origin target promotion", defaults=[None])

# right -> (king home, rook home, king target, rook target,
#           squares that must be empty, squares the king must not be attacked on)
Castle = namedtuple("Castle", "king rook king_to rook_to empty safe")
CASTLES = {
    "K": Castle(4, 7, 6, 5, (5, 6), (4, 5, 6)),
    "Q": Castle(4, 0, 2, 3, (1, 2, 3), (4, 3, 2)),
    "k": Castle(60, 63, 62, 61, (61, 62), (60, 61, 62)),
    "q": Castle(60, 56, 58, 59, (57, 58, 59), (60, 59, 58)),
}


# ------------------------------------------------------------------- geometry

def square_name(square):
    return FILES[square % 8] + RANKS[square // 8]


def square_index(name):
    return FILES.index(name[0]) + 8 * RANKS.index(name[1])


def offset(square, df, dr):
    """The square df files and dr ranks away, or None if off the board."""
    file, rank = square % 8 + df, square // 8 + dr
    return rank * 8 + file if 0 <= file < 8 and 0 <= rank < 8 else None


def _jumps(steps):
    return [[t for df, dr in steps if (t := offset(s, df, dr)) is not None]
            for s in range(64)]


def _rays(directions):
    def ray(square, df, dr):
        squares = []
        while (square := offset(square, df, dr)) is not None:
            squares.append(square)
        return squares
    return [[ray(s, df, dr) for df, dr in directions] for s in range(64)]


ORTHOGONAL = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_JUMPS = _jumps(((1, 2), (2, 1), (2, -1), (1, -2),
                       (-1, -2), (-2, -1), (-2, 1), (-1, 2)))
KING_JUMPS = _jumps(ORTHOGONAL + DIAGONAL)
STRAIGHT_RAYS = _rays(ORTHOGONAL)
DIAGONAL_RAYS = _rays(DIAGONAL)
SLIDER_RAYS = {"R": (STRAIGHT_RAYS,), "B": (DIAGONAL_RAYS,),
               "Q": (STRAIGHT_RAYS, DIAGONAL_RAYS)}


def colour(piece):
    return WHITE if piece.isupper() else BLACK


def enemy_of(side):
    return BLACK if side == WHITE else WHITE


def piece_of(side, kind):
    return kind if side == WHITE else kind.lower()


def forward(side):
    return 1 if side == WHITE else -1


# ------------------------------------------------------------------- position

class Position:
    """An immutable-by-convention game state."""

    def __init__(self, board, turn, castling, en_passant, halfmove, fullmove):
        self.board = board
        self.turn = turn
        self.castling = castling        # subset of "KQkq"
        self.en_passant = en_passant    # skipped square or None
        self.halfmove = halfmove
        self.fullmove = fullmove
        self._legal = None

    def attacked(self, square, by):
        board = self.board
        for df in (-1, 1):
            source = offset(square, df, -forward(by))
            if source is not None and board[source] == piece_of(by, "P"):
                return True
        for jumps, kind in ((KNIGHT_JUMPS, "N"), (KING_JUMPS, "K")):
            if any(board[s] == piece_of(by, kind) for s in jumps[square]):
                return True
        for rays, kinds in ((STRAIGHT_RAYS, "RQ"), (DIAGONAL_RAYS, "BQ")):
            attackers = {piece_of(by, k) for k in kinds}
            for ray in rays[square]:
                for s in ray:
                    if board[s]:
                        if board[s] in attackers:
                            return True
                        break
        return False

    def in_check(self, side=None):
        side = side or self.turn
        king = self.board.index(piece_of(side, "K"))
        return self.attacked(king, enemy_of(side))

    def legal_moves(self):
        if self._legal is None:
            self._legal = [m for m in self._pseudo_moves()
                           if not self.play(m).in_check(self.turn)]
        return self._legal

    def _pseudo_moves(self):
        """Moves obeying piece movement, ignoring the mover's king safety."""
        for origin, piece in enumerate(self.board):
            if not piece or colour(piece) != self.turn:
                continue
            kind = piece.upper()
            if kind == "P":
                yield from self._pawn_moves(origin)
            elif kind in ("N", "K"):
                jumps = KNIGHT_JUMPS if kind == "N" else KING_JUMPS
                for target in jumps[origin]:
                    if not self._own(target):
                        yield Move(origin, target)
                if kind == "K":
                    yield from self._castling_moves(origin)
            else:
                for rays in SLIDER_RAYS[kind]:
                    for ray in rays[origin]:
                        for target in ray:
                            if not self._own(target):
                                yield Move(origin, target)
                            if self.board[target]:
                                break

    def _own(self, square):
        piece = self.board[square]
        return piece is not None and colour(piece) == self.turn

    def _pawn_moves(self, origin):
        step = forward(self.turn)
        targets = []
        ahead = offset(origin, 0, step)
        if ahead is not None and not self.board[ahead]:
            targets.append(ahead)
            start_rank = 1 if self.turn == WHITE else 6
            if origin // 8 == start_rank and not self.board[ahead + 8 * step]:
                targets.append(ahead + 8 * step)
        for df in (-1, 1):
            target = offset(origin, df, step)
            if target is None:
                continue
            victim = self.board[target]
            if (victim and not self._own(target)) or target == self.en_passant:
                targets.append(target)
        for target in targets:
            if target // 8 in (0, 7):
                for promotion in "QRBN":
                    yield Move(origin, target, promotion)
            else:
                yield Move(origin, target)

    def _castling_moves(self, origin):
        enemy = enemy_of(self.turn)
        for right in self.castling:
            castle = CASTLES[right]
            if (colour(right) == self.turn and castle.king == origin
                    and not any(self.board[s] for s in castle.empty)
                    and not any(self.attacked(s, enemy) for s in castle.safe)):
                yield Move(origin, castle.king_to)

    def castle_of(self, move):
        """The Castle a move performs, or None."""
        if self.board[move.origin].upper() == "K" and abs(move.target - move.origin) == 2:
            return next(c for c in CASTLES.values() if c.king_to == move.target)
        return None

    def is_en_passant(self, move):
        return self.board[move.origin].upper() == "P" and move.target == self.en_passant

    def is_capture(self, move):
        return self.board[move.target] is not None or self.is_en_passant(move)

    def play(self, move):
        """The position after a pseudo-legal move."""
        board = self.board.copy()
        piece = board[move.origin]
        pawn = piece.upper() == "P"
        capture = self.is_capture(move)
        castle = self.castle_of(move)
        if self.is_en_passant(move):
            board[move.target - 8 * forward(self.turn)] = None
        board[move.origin] = None
        board[move.target] = (piece_of(self.turn, move.promotion)
                              if move.promotion else piece)
        if castle:
            board[castle.rook_to], board[castle.rook] = board[castle.rook], None
        touched = {move.origin, move.target}
        castling = "".join(r for r in self.castling
                           if not touched & {CASTLES[r].king, CASTLES[r].rook})
        skipped = ((move.origin + move.target) // 2
                   if pawn and abs(move.target - move.origin) == 16 else None)
        return Position(board, enemy_of(self.turn), castling, skipped,
                        0 if pawn or capture else self.halfmove + 1,
                        self.fullmove + (self.turn == BLACK))

    def material(self):
        return sum(VALUES[p.upper()] * (1 if p.isupper() else -1)
                   for p in self.board if p)


# ------------------------------------------------------------------------ FEN

class BadFen(ValueError):
    pass


def require(condition):
    if not condition:
        raise BadFen


def parse_placement(text):
    ranks = text.split("/")
    require(len(ranks) == 8)
    board = [None] * 64
    for rank, row in zip(range(7, -1, -1), ranks):
        require(re.fullmatch(r"[pnbrqkPNBRQK1-8]+", row)
                and not re.search(r"[1-8]{2}", row))
        squares = []
        for char in row:
            squares += [None] * int(char) if char.isdigit() else [char]
        require(len(squares) == 8)
        board[rank * 8:rank * 8 + 8] = squares
    require(board.count("K") == 1 and board.count("k") == 1)
    require(not any(p in ("P", "p") for p in board[:8] + board[56:]))
    return board


def parse_fen(fields):
    """Build a Position from six FEN fields, raising BadFen if invalid."""
    require(len(fields) == 6)
    placement, turn, castling, en_passant, halfmove, fullmove = fields
    board = parse_placement(placement)
    require(turn in (WHITE, BLACK))

    require(castling == "-" or re.fullmatch(r"K?Q?k?q?", castling))
    castling = "" if castling == "-" else castling
    for right in castling:
        castle = CASTLES[right]
        require(board[castle.king] == piece_of(colour(right), "K")
                and board[castle.rook] == piece_of(colour(right), "R"))

    skipped = None
    if en_passant != "-":
        rank = "6" if turn == WHITE else "3"
        require(re.fullmatch("[a-h]" + rank, en_passant))
        skipped = square_index(en_passant)
        step = 8 * forward(turn)
        require(board[skipped] is None and board[skipped + step] is None
                and board[skipped - step] == piece_of(enemy_of(turn), "P"))

    require(re.fullmatch(r"[0-9]{1,4}", halfmove))
    require(re.fullmatch(r"[0-9]{1,4}", fullmove) and int(fullmove) > 0)
    position = Position(board, turn, castling, skipped, int(halfmove), int(fullmove))
    require(not position.in_check(enemy_of(turn)))
    return position


def format_placement(board):
    rows = []
    for rank in range(7, -1, -1):
        row = "".join(p or "1" for p in board[rank * 8:rank * 8 + 8])
        rows.append(re.sub("1+", lambda m: str(len(m.group())), row))
    return "/".join(rows)


def position_key(position):
    """The first four FEN fields, which identify a repeated position."""
    can_capture = any(position.is_en_passant(m) for m in position.legal_moves())
    return " ".join((
        format_placement(position.board), position.turn, position.castling or "-",
        square_name(position.en_passant) if can_capture else "-"))


def format_fen(position):
    return f"{position_key(position)} {position.halfmove} {position.fullmove}"


# ------------------------------------------------------------------- notation

def san_body(position, move, origin_hint):
    """SAN without the check suffix, using the given origin text for pieces."""
    castle = position.castle_of(move)
    if castle:
        return "O-O" if move.target > move.origin else "O-O-O"
    kind = position.board[move.origin].upper()
    capture = "x" if position.is_capture(move) else ""
    if kind == "P":
        text = (FILES[move.origin % 8] if capture else "") + capture
        text += square_name(move.target)
        return text + ("=" + move.promotion if move.promotion else "")
    return kind + origin_hint + capture + square_name(move.target)


def disambiguation(position, move):
    piece = position.board[move.origin]
    if piece.upper() == "P":
        return ""
    rivals = [m.origin for m in position.legal_moves()
              if m.target == move.target and m.origin != move.origin
              and position.board[m.origin] == piece]
    if not rivals:
        return ""
    name = square_name(move.origin)
    if all(r % 8 != move.origin % 8 for r in rivals):
        return name[0]
    if all(r // 8 != move.origin // 8 for r in rivals):
        return name[1]
    return name


def plain_san(position, move):
    return san_body(position, move, disambiguation(position, move))


def full_san(position, move):
    after = position.play(move)
    suffix = ""
    if after.in_check():
        suffix = "+" if after.legal_moves() else "#"
    return plain_san(position, move) + suffix


def coordinates(move):
    return (square_name(move.origin) + square_name(move.target)
            + (move.promotion or "").lower())


class MoveError(Exception):
    """A move or command that cannot be carried out."""


def find_move(position, typed):
    text = typed[:-1] if typed.endswith(("+", "#")) else typed
    legal = position.legal_moves()
    for move in legal:
        if text in (plain_san(position, move), coordinates(move)):
            return move
    loose = [m for m in legal if position.board[m.origin].upper() != "P"
             and san_body(position, m, "") == text]
    kind = "ambiguous" if len(loose) >= 2 else "illegal"
    raise MoveError(f"{kind} move {typed}")


# ----------------------------------------------------------------------- game

class Game:
    def __init__(self, position):
        self.positions = [position]
        self.sans = []
        self.keys = [position_key(position)]
        self.seen = Counter(self.keys)

    @property
    def position(self):
        return self.positions[-1]

    def result(self):
        """(score, reason) if the game is over, else None."""
        position = self.position
        if not position.legal_moves():
            if position.in_check():
                return ("0-1" if position.turn == WHITE else "1-0"), "checkmate"
            return "1/2-1/2", "stalemate"
        others = [p.upper() for p in position.board if p and p.upper() != "K"]
        if others in ([], ["N"], ["B"]):
            return "1/2-1/2", "insufficient material"
        if position.halfmove >= 100:
            return "1/2-1/2", "fifty moves"
        if self.seen[self.keys[-1]] >= 3:
            return "1/2-1/2", "repetition"
        return None

    def result_line(self):
        result = self.result()
        return f"result {result[0]} {result[1]}" if result else None

    def play(self, typed):
        """Play one move and return its numbered notation."""
        if self.result():
            raise MoveError("game over")
        position = self.position
        move = find_move(position, typed)
        san = full_san(position, move)
        after = position.play(move)
        self.positions.append(after)
        self.sans.append(san)
        self.keys.append(position_key(after))
        self.seen[self.keys[-1]] += 1
        dots = "." if position.turn == WHITE else "..."
        return f"{position.fullmove}{dots} {san}"

    def undo(self, count):
        if count > len(self.sans):
            raise MoveError("nothing to undo")
        for _ in range(count):
            self.seen[self.keys.pop()] -= 1
            self.positions.pop()
            self.sans.pop()

    def moves(self, origin=None):
        if self.result():
            return []
        position = self.position
        return sorted(full_san(position, m) for m in position.legal_moves()
                      if origin is None or m.origin == origin)

    def status(self):
        line = self.result_line()
        if line:
            return line
        position = self.position
        material = position.material()
        sign = "+" if material > 0 else ""
        check = "; check" if position.in_check() else ""
        return (f"{SIDE_NAMES[position.turn]} to move; legal "
                f"{len(position.legal_moves())}; material {sign}{material}{check}")

    def movetext_words(self):
        words = []
        for index, (position, san) in enumerate(zip(self.positions, self.sans)):
            if position.turn == WHITE:
                words.append(f"{position.fullmove}.")
            elif index == 0:
                words.append(f"{position.fullmove}...")
            words.append(san)
        result = self.result()
        words.append(result[0] if result else "*")
        return words

    def pgn_lines(self, width=60):
        lines = []
        for word in self.movetext_words():
            if lines and len(lines[-1]) + 1 + len(word) <= width:
                lines[-1] += " " + word
            else:
                lines.append(word)
        return lines


# ------------------------------------------------------------------- commands

class Referee:
    def __init__(self):
        self.game = Game(parse_fen(START_FEN.split()))

    def execute(self, command, args):
        """Run one command; raises MoveError with the message to report."""
        if command == "go" and args:
            for typed in args:
                print(self.game.play(typed))
                self._announce_result()
        elif command == "undo" and len(args) <= 1:
            text = args[0] if args else "1"
            if not re.fullmatch(r"[0-9]{1,4}", text) or int(text) == 0:
                raise MoveError("bad command")
            self.game.undo(int(text))
            print(f"undone {int(text)}")
        elif command == "fen":
            try:
                self.game = Game(parse_fen(args))
            except BadFen:
                raise MoveError("bad fen") from None
            print("loaded")
            self._announce_result()
        elif command == "export" and not args:
            print(format_fen(self.game.position))
        elif command == "moves" and len(args) <= 1:
            origin = None
            if args:
                if not re.fullmatch("[a-h][1-8]", args[0]):
                    raise MoveError("bad command")
                origin = square_index(args[0])
            print(" ".join(self.game.moves(origin)) or "none")
        elif command == "status" and not args:
            print(self.game.status())
        elif command == "pgn" and not args:
            print("\n".join(self.game.pgn_lines()))
        else:
            raise MoveError("bad command")

    def _announce_result(self):
        line = self.game.result_line()
        if line:
            print(line)


def main():
    referee = Referee()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = re.findall(r"[^ \t\r]+", line)
        if not words or words[0].startswith("#"):
            continue
        try:
            referee.execute(words[0], words[1:])
        except MoveError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
