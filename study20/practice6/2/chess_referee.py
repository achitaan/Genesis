"""Referee for a chess game given as coordinate moves.

Input lines:
    game NAME                 start a new game from the initial position
    fen PLACEMENT SIDE CASTLE EP
                              start from a given position
    <from><to>[promotion]     e.g. e2e4, e7e8q
    board                     print the current position
    legal SQUARE              list legal moves of the piece on SQUARE
    undo                      take back the last move
    # comment
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterator

FILES = "abcdefgh"
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"

KNIGHT_STEPS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))
KING_STEPS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))
ROOK_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
BISHOP_DIRS = ((1, 1), (-1, 1), (1, -1), (-1, -1))


class Color(Enum):
    WHITE = "w"
    BLACK = "b"

    @property
    def other(self) -> Color:
        return Color.BLACK if self is Color.WHITE else Color.WHITE

    @property
    def forward(self) -> int:
        return 1 if self is Color.WHITE else -1

    @property
    def home_rank(self) -> int:
        return 0 if self is Color.WHITE else 7


class ChessError(Exception):
    """A move or command the referee rejects."""


Square = tuple[int, int]


def parse_square(text: str) -> Square:
    if len(text) != 2 or text[0] not in FILES or text[1] not in "12345678":
        raise ChessError(f"bad square '{text}'")
    return FILES.index(text[0]), int(text[1]) - 1


def square_name(square: Square) -> str:
    file, rank = square
    return f"{FILES[file]}{rank + 1}"


def color_of(piece: str) -> Color:
    return Color.WHITE if piece.isupper() else Color.BLACK


def on_board(file: int, rank: int) -> bool:
    return 0 <= file < 8 and 0 <= rank < 8


@dataclass(frozen=True)
class Move:
    start: Square
    end: Square
    promotion: str = ""

    def __str__(self) -> str:
        return square_name(self.start) + square_name(self.end) + self.promotion


@dataclass(frozen=True)
class Position:
    pieces: dict[Square, str]
    turn: Color = Color.WHITE
    castling: str = "KQkq"
    en_passant: Square | None = None
    halfmoves: int = 0

    @classmethod
    def from_fen(cls, placement: str, side: str, castle: str, ep: str) -> Position:
        pieces: dict[Square, str] = {}
        rows = placement.split("/")
        if len(rows) != 8:
            raise ChessError("placement needs 8 ranks")
        for index, row in enumerate(rows):
            file = 0
            for char in row:
                if char in "12345678":
                    file += int(char)
                elif char.lower() in "pnbrqk" and file < 8:
                    pieces[file, 7 - index] = char
                    file += 1
                else:
                    raise ChessError(f"bad rank '{row}'")
            if file != 8:
                raise ChessError(f"rank '{row}' does not have 8 files")
        kings = Counter(p for p in pieces.values() if p in "Kk")
        if kings["K"] != 1 or kings["k"] != 1:
            raise ChessError("each side needs exactly one king")
        if side not in ("w", "b"):
            raise ChessError(f"bad side '{side}'")
        rights = "" if castle == "-" else castle
        if set(rights) - set("KQkq"):
            raise ChessError(f"bad castling rights '{castle}'")
        target = None if ep == "-" else parse_square(ep)
        return cls(pieces, Color(side), rights, target)

    def king_square(self, color: Color) -> Square:
        wanted = "K" if color is Color.WHITE else "k"
        return next(sq for sq, p in self.pieces.items() if p == wanted)

    def attacked(self, square: Square, by: Color) -> bool:
        file, rank = square

        def holds(df: int, dr: int, kinds: str) -> bool:
            piece = self.pieces.get((file + df, rank + dr))
            return piece is not None and color_of(piece) is by and piece.lower() in kinds

        if any(holds(df, -by.forward, "p") for df in (-1, 1)):
            return True
        if any(holds(df, dr, "n") for df, dr in KNIGHT_STEPS):
            return True
        if any(holds(df, dr, "k") for df, dr in KING_STEPS):
            return True
        for directions, kinds in ((ROOK_DIRS, "rq"), (BISHOP_DIRS, "bq")):
            for df, dr in directions:
                for distance in range(1, 8):
                    there = (file + df * distance, rank + dr * distance)
                    if there in self.pieces:
                        if holds(df * distance, dr * distance, kinds):
                            return True
                        break
        return False

    def in_check(self, color: Color | None = None) -> bool:
        color = color or self.turn
        return self.attacked(self.king_square(color), color.other)

    def _slides(self, start: Square, directions, limit: int) -> Iterator[Square]:
        for df, dr in directions:
            for distance in range(1, limit + 1):
                file, rank = start[0] + df * distance, start[1] + dr * distance
                if not on_board(file, rank):
                    break
                occupant = self.pieces.get((file, rank))
                if occupant is None:
                    yield file, rank
                    continue
                if color_of(occupant) is not self.turn:
                    yield file, rank
                break

    def _pawn_moves(self, start: Square) -> Iterator[Move]:
        file, rank = start
        step = self.turn.forward
        targets: list[Square] = []
        if on_board(file, rank + step) and (file, rank + step) not in self.pieces:
            targets.append((file, rank + step))
            start_rank = self.turn.home_rank + step
            if rank == start_rank and (file, rank + 2 * step) not in self.pieces:
                targets.append((file, rank + 2 * step))
        for df in (-1, 1):
            there = (file + df, rank + step)
            if not on_board(*there):
                continue
            occupant = self.pieces.get(there)
            if there == self.en_passant or (occupant and color_of(occupant) is not self.turn):
                targets.append(there)
        for target in targets:
            if target[1] in (0, 7):
                for choice in "qrbn":
                    yield Move(start, target, choice)
            else:
                yield Move(start, target)

    def _castles(self, start: Square) -> Iterator[Move]:
        rank = self.turn.home_rank
        if start != (4, rank) or self.in_check():
            return
        rook = "R" if self.turn is Color.WHITE else "r"
        for flag, rook_file, between, path in (
            ("K", 7, (5, 6), (5, 6)),
            ("Q", 0, (1, 2, 3), (3, 2)),
        ):
            right = flag if self.turn is Color.WHITE else flag.lower()
            if right not in self.castling or self.pieces.get((rook_file, rank)) != rook:
                continue
            if any((f, rank) in self.pieces for f in between):
                continue
            if any(self.attacked((f, rank), self.turn.other) for f in path):
                continue
            yield Move(start, (path[1], rank))

    def pseudo_moves(self, start: Square) -> Iterator[Move]:
        piece = self.pieces.get(start)
        if piece is None or color_of(piece) is not self.turn:
            return
        match piece.lower():
            case "p":
                yield from self._pawn_moves(start)
                return
            case "n":
                targets = self._slides(start, KNIGHT_STEPS, 1)
            case "k":
                yield from self._castles(start)
                targets = self._slides(start, KING_STEPS, 1)
            case "r":
                targets = self._slides(start, ROOK_DIRS, 7)
            case "b":
                targets = self._slides(start, BISHOP_DIRS, 7)
            case _:
                targets = self._slides(start, KING_STEPS, 7)
        for target in targets:
            yield Move(start, target)

    def apply(self, move: Move) -> Position:
        pieces = dict(self.pieces)
        piece = pieces.pop(move.start)
        captured = pieces.pop(move.end, None)
        kind = piece.lower()
        next_ep = None
        if kind == "p":
            if move.end == self.en_passant:
                captured = pieces.pop((move.end[0], move.start[1]))
            if abs(move.end[1] - move.start[1]) == 2:
                next_ep = (move.start[0], (move.start[1] + move.end[1]) // 2)
        if kind == "k" and abs(move.end[0] - move.start[0]) == 2:
            short = move.end[0] == 6
            rook = pieces.pop((7 if short else 0, move.start[1]))
            pieces[5 if short else 3, move.start[1]] = rook
        if move.promotion:
            piece = move.promotion.upper() if piece.isupper() else move.promotion
        pieces[move.end] = piece

        rights = self.castling
        corners = {(0, 0): "Q", (7, 0): "K", (0, 7): "q", (7, 7): "k",
                   (4, 0): "KQ", (4, 7): "kq"}
        for square in (move.start, move.end):
            for flag in corners.get(square, ""):
                rights = rights.replace(flag, "")
        clock = 0 if kind == "p" or captured else self.halfmoves + 1
        return replace(self, pieces=pieces, turn=self.turn.other, castling=rights,
                       en_passant=next_ep, halfmoves=clock)

    def legal_moves(self, only: Square | None = None) -> list[Move]:
        starts = [only] if only else sorted(self.pieces)
        return [
            move
            for start in starts
            for move in self.pseudo_moves(start)
            if not self.apply(move).in_check(self.turn)
        ]

    def key(self) -> tuple:
        return (frozenset(self.pieces.items()), self.turn, self.castling, self.en_passant)

    def insufficient_material(self) -> bool:
        others = [p.lower() for p in self.pieces.values() if p.lower() != "k"]
        return not others or (len(others) == 1 and others[0] in "bn")

    def render(self) -> str:
        lines = []
        for rank in range(7, -1, -1):
            row = " ".join(self.pieces.get((f, rank), ".") for f in range(8))
            lines.append(f"  {rank + 1} {row}")
        lines.append("    " + " ".join(FILES))
        return "\n".join(lines)


class Game:
    def __init__(self, name: str, position: Position) -> None:
        self.name = name
        self.history = [position]
        self.seen: Counter = Counter([position.key()])
        self.result: str | None = None

    @property
    def position(self) -> Position:
        return self.history[-1]

    def play(self, text: str) -> str:
        if self.result:
            raise ChessError(f"game is over ({self.result})")
        if len(text) not in (4, 5):
            raise ChessError(f"cannot read move '{text}'")
        start, end = parse_square(text[:2]), parse_square(text[2:4])
        promotion = text[4:].lower()
        here = self.position
        piece = here.pieces.get(start)
        if piece is None:
            raise ChessError(f"no piece on {text[:2]}")
        if color_of(piece) is not here.turn:
            raise ChessError(f"it is {here.turn.name.lower()} to move")
        legal = here.legal_moves(start)
        move = Move(start, end, promotion)
        if move not in legal:
            if Move(start, end, "q") in legal and not promotion:
                raise ChessError(f"{text} needs a promotion piece")
            raise ChessError(f"illegal move {text}")
        after = here.apply(move)
        self.history.append(after)
        self.seen[after.key()] += 1
        self.result = self._judge(after)
        number = len(self.history) // 2
        note = "+" if after.in_check() else ""
        return f"{number}. {here.turn.value} {move}{note}"

    def _judge(self, position: Position) -> str | None:
        if not position.legal_moves():
            if position.in_check():
                winner = position.turn.other.name.lower()
                return f"checkmate, {winner} wins"
            return "draw by stalemate"
        if position.insufficient_material():
            return "draw by insufficient material"
        if self.seen[position.key()] >= 3:
            return "draw by repetition"
        if position.halfmoves >= 100:
            return "draw by the fifty-move rule"
        return None

    def undo(self) -> str:
        if len(self.history) == 1:
            raise ChessError("nothing to undo")
        gone = self.history.pop()
        self.seen[gone.key()] -= 1
        self.result = None
        return "move taken back"


def run(lines: list[str]) -> None:
    game: Game | None = None
    scores: list[tuple[str, str]] = []

    def close() -> None:
        if game:
            scores.append((game.name, game.result or "unfinished"))

    for number, raw in enumerate(lines, 1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        words = line.split()
        try:
            match words:
                case ["game", *title]:
                    close()
                    start = Position.from_fen(START, "w", "KQkq", "-")
                    game = Game(" ".join(title) or f"game {len(scores) + 1}", start)
                    print(f"== {game.name}")
                case ["fen", placement, side, castle, ep]:
                    position = Position.from_fen(placement, side, castle, ep)
                    close()
                    game = Game(f"position at line {number}", position)
                    print(f"== {game.name}")
                case _ if game is None:
                    raise ChessError("no game in progress")
                case ["board"]:
                    print(game.position.render())
                case ["legal", where]:
                    moves = game.position.legal_moves(parse_square(where))
                    listing = " ".join(str(m) for m in sorted(moves, key=str))
                    print(f"legal from {where}: {listing or 'none'}")
                case ["undo"]:
                    print(game.undo())
                case [move]:
                    print(game.play(move))
                    if game.result:
                        print(f"result: {game.result}")
                case _:
                    raise ChessError(f"unknown command '{line}'")
        except ChessError as error:
            print(f"line {number}: {error}")
    close()
    print("-- summary")
    for name, result in scores:
        print(f"{name}: {result}")


if __name__ == "__main__":
    run(sys.stdin.read().splitlines())
