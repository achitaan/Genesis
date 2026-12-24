"""Referee a game of Go (area scoring) from a move list.

Input lines:
    size N            board size, 5..19 (default 9)
    komi X            points added to White, in halves
    black COORD       / white COORD, e.g. 'black C3' (letters skip I)
    black pass        / white pass
    board             print the current position
    dead COORD        after the game, remove a dead group before scoring

Two consecutive passes end the game. Suicide and repeating an earlier
whole-board position are illegal.
"""

import sys
from fractions import Fraction

LETTERS = "ABCDEFGHJKLMNOPQRST"
EMPTY, BLACK, WHITE = ".", "X", "O"
STONES = {"black": BLACK, "white": WHITE}
NAMES = {BLACK: "Black", WHITE: "White"}


class IllegalMove(Exception):
    pass


def opponent(stone):
    return WHITE if stone == BLACK else BLACK


class Board:
    def __init__(self, size):
        self.size = size
        self.points = {(c, r): EMPTY for r in range(size) for c in range(size)}

    def neighbours(self, point):
        col, row = point
        for d_col, d_row in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            step = (col + d_col, row + d_row)
            if step in self.points:
                yield step

    def region(self, start):
        """Connected points of one colour, and the set of points bordering them."""
        colour = self.points[start]
        seen, border, stack = {start}, set(), [start]
        while stack:
            for next_point in self.neighbours(stack.pop()):
                if self.points[next_point] != colour:
                    border.add(next_point)
                elif next_point not in seen:
                    seen.add(next_point)
                    stack.append(next_point)
        return seen, border

    def liberties(self, point):
        _, border = self.region(point)
        return sum(1 for p in border if self.points[p] == EMPTY)

    def remove(self, stones):
        for point in stones:
            self.points[point] = EMPTY

    def snapshot(self):
        return "".join(self.points.values())

    def parse(self, text):
        column = LETTERS.find(text[:1].upper())
        digits = text[1:]
        if column < 0 or not digits.isdigit():
            raise IllegalMove(f"bad coordinate {text}")
        point = (column, int(digits) - 1)
        if point not in self.points:
            raise IllegalMove(f"{text} is off the board")
        return point

    def name(self, point):
        return f"{LETTERS[point[0]]}{point[1] + 1}"

    def render(self):
        header = "   " + " ".join(LETTERS[: self.size])
        rows = [
            f"{r + 1:>2} " + " ".join(self.points[(c, r)] for c in range(self.size))
            for r in reversed(range(self.size))
        ]
        return "\n".join([header, *rows])


class Game:
    def __init__(self, size=9, komi=Fraction(13, 2)):
        self.board = Board(size)
        self.komi = komi
        self.to_move = BLACK
        self.history = {self.board.snapshot()}
        self.captured = {BLACK: 0, WHITE: 0}  # stones taken by each side
        self.passes = 0
        self.moves = 0

    @property
    def over(self):
        return self.passes >= 2

    def check_turn(self, stone):
        if self.over:
            raise IllegalMove("the game has ended")
        if stone != self.to_move:
            raise IllegalMove(f"it is {NAMES[self.to_move]}'s turn")

    def pass_turn(self, stone):
        self.check_turn(stone)
        self.passes += 1
        self.moves += 1
        self.to_move = opponent(stone)

    def play(self, stone, text):
        self.check_turn(stone)
        board = self.board
        point = board.parse(text)
        if board.points[point] != EMPTY:
            raise IllegalMove(f"{board.name(point)} is occupied")
        before = dict(board.points)
        board.points[point] = stone
        taken = set()
        for next_point in board.neighbours(point):
            if board.points[next_point] == opponent(stone) and not board.liberties(next_point):
                group, _ = board.region(next_point)
                taken |= group
        board.remove(taken)
        problem = None
        if not board.liberties(point):
            problem = "suicide"
        elif board.snapshot() in self.history:
            problem = "repeats an earlier position (ko)"
        if problem:
            board.points = before
            raise IllegalMove(f"{board.name(point)}: {problem}")
        self.history.add(board.snapshot())
        self.captured[stone] += len(taken)
        self.passes = 0
        self.moves += 1
        self.to_move = opponent(stone)
        return sorted(board.name(p) for p in taken)

    def remove_dead(self, text):
        if not self.over:
            raise IllegalMove("dead stones are marked after two passes")
        point = self.board.parse(text)
        stone = self.board.points[point]
        if stone == EMPTY:
            raise IllegalMove(f"no stone at {text}")
        group, _ = self.board.region(point)
        self.board.remove(group)
        self.captured[opponent(stone)] += len(group)
        return len(group)

    def score(self):
        area = {BLACK: 0, WHITE: 0}
        neutral = 0
        visited = set()
        for point, stone in self.board.points.items():
            if stone != EMPTY:
                area[stone] += 1
            elif point not in visited:
                region, border = self.board.region(point)
                visited |= region
                owners = {self.board.points[p] for p in border}
                if len(owners) == 1:
                    area[owners.pop()] += len(region)
                else:
                    neutral += len(region)
        return area[BLACK], area[WHITE] + self.komi, neutral

    def atari_groups(self):
        visited = set()
        for point, stone in self.board.points.items():
            if stone == EMPTY or point in visited:
                continue
            group, _ = self.board.region(point)
            visited |= group
            if self.board.liberties(point) == 1:
                first = min(group)
                yield f"{NAMES[stone]} {self.board.name(first)} ({len(group)})"


def parse_komi(text):
    try:
        komi = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise IllegalMove(f"bad komi {text}") from None
    if (komi * 2).denominator != 1:
        raise IllegalMove("komi must be a multiple of 0.5")
    return komi


def handle(game, command, args):
    if command in ("size", "komi"):
        if game.moves:
            raise IllegalMove(f"{command} cannot change during play")
        if len(args) != 1:
            raise IllegalMove(f"{command} takes one value")
        if command == "komi":
            game.komi = parse_komi(args[0])
            return game
        if not args[0].isdigit() or not 5 <= int(args[0]) <= 19:
            raise IllegalMove("size must be 5..19")
        return Game(int(args[0]), game.komi)
    if command in STONES and len(args) == 1:
        stone = STONES[command]
        if args[0].lower() == "pass":
            game.pass_turn(stone)
        else:
            taken = game.play(stone, args[0])
            if taken:
                print(f"move {game.moves}: {NAMES[stone]} captures {' '.join(taken)}")
    elif command == "board" and not args:
        print(game.board.render())
        in_atari = list(game.atari_groups())
        if in_atari:
            print(f"in atari: {', '.join(in_atari)}")
    elif command == "dead" and len(args) == 1:
        print(f"removed {game.remove_dead(args[0])} dead stone(s) at {args[0]}")
    else:
        raise IllegalMove(f"unknown command: {command}")
    return game


def main():
    game = Game()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            game = handle(game, words[0].lower(), words[1:])
        except IllegalMove as exc:
            print(f"line {number} rejected: {exc}")

    print(game.board.render())
    print(f"moves: {game.moves}; prisoners: Black {game.captured[BLACK]}, "
          f"White {game.captured[WHITE]}")
    if not game.over:
        print(f"game in progress, {NAMES[game.to_move]} to move")
        return
    black, white, neutral = game.score()
    print(f"Black {float(black):g}, White {float(white):g}, neutral {neutral}")
    if black == white:
        print("result: draw")
    else:
        winner = "B" if black > white else "W"
        print(f"result: {winner}+{float(abs(black - white)):g}")


if __name__ == "__main__":
    main()
