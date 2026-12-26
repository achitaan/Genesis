"""Work on chess positions given in Forsyth-Edwards notation.

Commands:
    position FEN | start       set up a board
    show                       draw it
    moves [SQUARE]             list the legal moves in algebraic notation
    play MOVE MOVE ...         play moves such as e4 Nxf6+ O-O exd8=Q
    undo [N]                   take moves back
    count DEPTH                number of move sequences of this length
    mate N                     find a forced mate in at most N moves
    status                     material and state of the game

The board is a tuple of 120 squares with a border, so that a piece that leaves
the board always lands on a border square.
"""

import sys
from typing import Iterator, NamedTuple, Optional

BORDER = " "
EMPTY = "."
N, E, S, W = -10, 1, 10, -1
DIRECTIONS = {
    "N": (N + N + E, E + N + E, E + S + E, S + S + E, S + S + W, W + S + W, W + N + W, N + N + W),
    "B": (N + E, S + E, S + W, N + W),
    "R": (N, E, S, W),
}
DIRECTIONS["Q"] = DIRECTIONS["K"] = DIRECTIONS["B"] + DIRECTIONS["R"]
PIECE_ORDER = "KQRBN"
VALUES = dict(P=1, N=3, B=3, R=5, Q=9, K=0)
A1, H1, A8, H8 = 91, 98, 21, 28
# Castling rights that are lost when something moves from or to a square.
RIGHTS_LOST = {A1: "Q", H1: "K", 95: "KQ", A8: "q", H8: "k", 25: "kq"}
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class ChessError(Exception):
    pass


class Move(NamedTuple):
    source: int
    target: int
    promotion: str = ""


def square_name(square: int) -> str:
    row, column = divmod(square, 10)
    return "abcdefgh"[column - 1] + str(10 - row)


def parse_square(text: str) -> int:
    if len(text) != 2 or text[0] not in "abcdefgh" or text[1] not in "12345678":
        raise ChessError(f"{text} is not a square")
    return (10 - int(text[1])) * 10 + "abcdefgh".index(text[0]) + 1


class Position(NamedTuple):
    board: tuple[str, ...]
    white: bool
    castling: str
    en_passant: int             # target square of a double step, or 0
    quiet: int                  # half-moves since a capture or pawn move
    number: int

    @classmethod
    def from_fen(cls, fen: str) -> "Position":
        fields = fen.split()
        if not 4 <= len(fields) <= 6:
            raise ChessError("a position needs four to six fields")
        fields += ["0", "1"][len(fields) - 4:]
        rows = fields[0].split("/")
        squares = [BORDER] * 20
        for row in rows:
            cells = "".join(EMPTY * int(c) if c in "12345678" else c for c in row)
            if len(cells) != 8 or cells.strip("PNBRQKpnbrqk."):
                raise ChessError(f"bad row {row}")
            squares += [BORDER, *cells, BORDER]
        squares += [BORDER] * 20
        if len(rows) != 8:
            raise ChessError(f"{len(rows)} rows instead of 8")
        if squares.count("K") != 1 or squares.count("k") != 1:
            raise ChessError("each side needs one king")
        if any(p in "Pp" for p in squares[A8:H8 + 1] + squares[A1:H1 + 1]):
            raise ChessError("a pawn is on the first or last row")
        if fields[1] not in ("w", "b"):
            raise ChessError(f"the side to move is w or b, not {fields[1]}")
        if not (fields[4].isdigit() and fields[5].isdigit()):
            raise ChessError("the move counters must be numbers")
        homes = {"K": ("K", 95, "R", H1), "Q": ("K", 95, "R", A1),
                 "k": ("k", 25, "r", H8), "q": ("k", 25, "r", A8)}
        rights = "".join(r for r in "KQkq" if r in fields[2]
                         and squares[homes[r][1]] == homes[r][0]
                         and squares[homes[r][3]] == homes[r][2])
        en_passant = 0 if fields[3] == "-" else parse_square(fields[3])
        if en_passant and en_passant // 10 != (4 if fields[1] == "w" else 7):
            raise ChessError(f"no pawn can have just passed {fields[3]}")
        position = cls(tuple(squares), fields[1] == "w", rights, en_passant,
                       int(fields[4]), int(fields[5]))
        if position.attacked(position.king(not position.white), position.white):
            raise ChessError("the side that has just moved is in check")
        return position

    def fen(self) -> str:
        rows = []
        for start in range(A8, A1 + 1, 10):
            text = "".join(self.board[start:start + 8])
            for n in range(8, 0, -1):
                text = text.replace(EMPTY * n, str(n))
            rows.append(text)
        target = square_name(self.en_passant) if self.en_passant else "-"
        return (f"{'/'.join(rows)} {'w' if self.white else 'b'} {self.castling or '-'} "
                f"{target} {self.quiet} {self.number}")

    def king(self, white: bool) -> int:
        return self.board.index("K" if white else "k")

    def attacked(self, square: int, by_white: bool) -> bool:
        board = self.board

        def own(kind: str) -> str:
            return kind if by_white else kind.lower()

        towards = S if by_white else N          # from the square back to the pawn
        if own("P") in (board[square + towards + E], board[square + towards + W]):
            return True
        for kind in ("N", "K"):
            piece = own(kind)
            if any(board[square + d] == piece for d in DIRECTIONS[kind]):
                return True
        for kind in ("B", "R"):
            sliders = own(kind), own("Q")
            for d in DIRECTIONS[kind]:
                here = square + d
                while board[here] == EMPTY:
                    here += d
                if board[here] in sliders:
                    return True
        return False

    @property
    def in_check(self) -> bool:
        return self.attacked(self.king(self.white), not self.white)

    def is_enemy(self, piece: str) -> bool:
        return piece.isalpha() and piece.isupper() != self.white

    def candidates(self) -> Iterator[Move]:
        """Moves that follow the rules of each piece; the king may be left en prise."""
        for source, piece in enumerate(self.board):
            if not piece.isalpha() or piece.isupper() != self.white:
                continue
            kind = piece.upper()
            if kind == "P":
                yield from self.pawn_moves(source)
                continue
            for d in DIRECTIONS[kind]:
                target = source + d
                while self.board[target] == EMPTY:
                    yield Move(source, target)
                    if kind in "NK":
                        break
                    target += d
                else:
                    if self.is_enemy(self.board[target]):
                        yield Move(source, target)
            if kind == "K":
                yield from self.castling_moves(source)

    def pawn_moves(self, source: int) -> Iterator[Move]:
        ahead, home, last = (N, 8, 2) if self.white else (S, 3, 9)
        targets = []
        if self.board[source + ahead] == EMPTY:
            targets.append(source + ahead)
            if source // 10 == home and self.board[source + 2 * ahead] == EMPTY:
                targets.append(source + 2 * ahead)
        for target in (source + ahead + W, source + ahead + E):
            if self.is_enemy(self.board[target]) or target == self.en_passant:
                targets.append(target)
        for target in targets:
            for promotion in "QRBN" if target // 10 == last else ("",):
                yield Move(source, target, promotion)

    def castling_moves(self, source: int) -> Iterator[Move]:
        if not self.castling or self.in_check:
            return
        short, long = "KQ" if self.white else "kq"
        for right, step, gap in ((short, E, 2), (long, W, 3)):
            if right in self.castling \
                    and all(self.board[source + step * k] == EMPTY for k in range(1, gap + 1)) \
                    and not self.attacked(source + step, not self.white):
                yield Move(source, source + 2 * step)

    def after(self, move: Move) -> "Position":
        source, target, promotion = move
        board = list(self.board)
        piece = board[source]
        kind = piece.upper()
        quiet = 0 if kind == "P" or board[target] != EMPTY else self.quiet + 1
        board[source] = EMPTY
        board[target] = piece
        en_passant = 0
        if kind == "P":
            if promotion:
                board[target] = promotion if self.white else promotion.lower()
            elif target == self.en_passant:
                board[target + (S if self.white else N)] = EMPTY
            elif abs(target - source) == 20:
                en_passant = (source + target) // 2
        elif kind == "K" and abs(target - source) == 2:
            corner = source + 3 if target > source else source - 4
            board[(source + target) // 2], board[corner] = board[corner], EMPTY
        rights = self.castling
        for square in (source, target):
            for lost in RIGHTS_LOST.get(square, ""):
                rights = rights.replace(lost, "")
        return Position(tuple(board), not self.white, rights, en_passant, quiet,
                        self.number + (not self.white))

    def legal(self) -> Iterator[tuple[Move, "Position"]]:
        for move in self.candidates():
            result = self.after(move)
            if not result.attacked(result.king(self.white), result.white):
                yield move, result

    def spell(self, move: Move, options: list[tuple[Move, "Position"]]) -> str:
        """Standard algebraic notation, given all the legal moves."""
        result = self.after(move)
        kind = self.board[move.source].upper()
        takes = self.board[move.target] != EMPTY
        name = square_name(move.target)
        if kind == "K" and abs(move.target - move.source) == 2:
            text = "O-O" if move.target > move.source else "O-O-O"
        elif kind == "P":
            takes = takes or move.target == self.en_passant
            text = square_name(move.source)[0] + "x" + name if takes else name
            if move.promotion:
                text += "=" + move.promotion
        else:
            rivals = [m.source for m, _ in options if m.target == move.target
                      and m.source != move.source
                      and self.board[m.source] == self.board[move.source]]
            origin = square_name(move.source)
            if not rivals:
                origin = ""
            elif all(r % 10 != move.source % 10 for r in rivals):
                origin = origin[0]
            elif all(r // 10 != move.source // 10 for r in rivals):
                origin = origin[1]
            text = kind + origin + ("x" if takes else "") + name
        if result.in_check:
            text += "+" if any(result.legal()) else "#"
        return text

    def spelled(self) -> dict[str, tuple[Move, "Position"]]:
        options = list(self.legal())
        return {self.spell(move, options): (move, result) for move, result in options}


def count_sequences(position: Position, depth: int) -> int:
    if depth == 0:
        return 1
    return sum(count_sequences(result, depth - 1) for _, result in position.legal())


def find_mate(position: Position, moves: int) -> Optional[list[Move]]:
    """A forced mate as a line of play with the longest defence, or None."""
    replies = list(position.legal())
    if moves == 1:
        replies = [(m, r) for m, r in replies if r.in_check]
    else:
        replies.sort(key=lambda item: not item[1].in_check)
    for move, result in replies:
        line = refute(result, moves - 1)
        if line is not None:
            return [move, *line]
    return None


def refute(position: Position, moves: int) -> Optional[list[Move]]:
    """The defender's longest line if every defence loses, otherwise None."""
    longest: list[Move] = []
    defences = list(position.legal())
    if not defences:
        return [] if position.in_check else None
    if moves == 0:
        return None
    for move, result in defences:
        for depth in range(1, moves + 1):
            line = find_mate(result, depth)
            if line is not None:
                break
        else:
            return None
        if len(line) + 1 > len(longest):
            longest = [move, *line]
    return longest


class Game:
    def __init__(self) -> None:
        self.past = [Position.from_fen(START)]

    @property
    def now(self) -> Position:
        return self.past[-1]

    def run(self, command: str, rest: str) -> None:
        words = rest.split()
        if command == "position":
            self.past = [Position.from_fen(START if rest == "start" else rest)]
            print(self.now.fen())
        elif command == "show":
            for row in range(2, 10):
                print(10 - row, *self.now.board[row * 10 + 1:row * 10 + 9])
            print(" ", *"abcdefgh")
        elif command == "moves":
            self.list_moves(words)
        elif command == "play":
            self.play(words)
        elif command == "undo":
            steps = self.number(rest or "1", 1, 500)
            if steps >= len(self.past):
                raise ChessError(f"only {len(self.past) - 1} moves can be taken back")
            del self.past[-steps:]
            print(self.now.fen())
        elif command == "count":
            depth = self.number(rest, 1, 4)
            print(f"{count_sequences(self.now, depth)} sequences of {depth}")
        elif command == "mate":
            self.mate(self.number(rest, 1, 4))
        elif command == "status":
            self.status()
        else:
            raise ChessError(f"unknown command {command}")

    @staticmethod
    def number(text: str, low: int, high: int) -> int:
        if not text.isdigit() or not low <= int(text) <= high:
            raise ChessError(f"expected a number from {low} to {high}")
        return int(text)

    def list_moves(self, words: list[str]) -> None:
        origin = parse_square(words[0]) if words else None
        names = [name for name, (move, _) in self.now.spelled().items()
                 if origin in (None, move.source)]
        names.sort(key=lambda n: (PIECE_ORDER.find(n[0]), n))
        print(f"{len(names)} moves:", " ".join(names) or "-")

    def play(self, words: list[str]) -> None:
        for word in words:
            wanted = word.rstrip("+#!?")
            for name, (_, result) in self.now.spelled().items():
                if name.rstrip("+#") == wanted:
                    self.past.append(result)
                    break
            else:
                raise ChessError(f"{word} is not legal; position is {self.now.fen()}")
        print(self.now.fen())

    def mate(self, limit: int) -> None:
        for moves in range(1, limit + 1):
            line = find_mate(self.now, moves)
            if line is None:
                continue
            position, names = self.now, []
            for move in line:
                names.append(position.spell(move, list(position.legal())))
                position = position.after(move)
            print(f"mate in {moves}:", " ".join(names))
            return
        print(f"no forced mate in {limit}")

    def status(self) -> None:
        position = self.now
        side = "White" if position.white else "Black"
        balance = sum(VALUES[p.upper()] * (1 if p.isupper() else -1)
                      for p in position.board if p.isalpha())
        if any(position.legal()):
            state = f"{side} to move" + (", in check" if position.in_check else "")
        elif position.in_check:
            state = f"{side} is checkmated"
        else:
            state = "stalemate"
        repeats = sum(old[:4] == position[:4] for old in self.past)
        if repeats >= 3:
            state += ", threefold repetition"
        if position.quiet >= 100:
            state += ", fifty-move rule"
        print(f"{state}; material {balance:+d}")


def main() -> None:
    game = Game()
    for number, line in enumerate(sys.stdin, start=1):
        command, _, rest = line.strip().partition(" ")
        if not command or command.startswith(";"):
            continue
        try:
            game.run(command, rest.strip())
        except ChessError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
