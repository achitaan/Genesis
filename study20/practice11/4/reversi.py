"""Reversi (Othello) on a configurable board with an alpha-beta computer player.

Input lines:
    new SIZE [DEPTH]      start a game (even size 4..10, search depth 1..5)
    play SQUARE           move for the side to play, e.g. "play d3"
    ai [N]                let the computer make N moves (default 1)
    auto                  computer finishes the game
    moves | show | undo | hint | score
"""
import sys
from abc import ABC, abstractmethod
from functools import cached_property
from string import ascii_lowercase

BLACK, WHITE, EMPTY = "X", "O", "."
OPPONENT = {BLACK: WHITE, WHITE: BLACK}
DIRECTIONS = [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc]


class IllegalInput(Exception):
    pass


class Position:
    """An immutable game position; playing a move builds a new one."""

    def __init__(self, size, cells, turn, passes=0):
        self.size = size
        self.cells = cells
        self.turn = turn
        self.passes = passes

    @classmethod
    def initial(cls, size):
        cells = [EMPTY] * (size * size)
        mid = size // 2
        for row, col, disc in ((mid - 1, mid - 1, WHITE), (mid, mid, WHITE),
                               (mid - 1, mid, BLACK), (mid, mid - 1, BLACK)):
            cells[row * size + col] = disc
        return cls(size, tuple(cells), BLACK)

    def _captures(self, index):
        if self.cells[index] != EMPTY:
            return []
        row, col = divmod(index, self.size)
        enemy = OPPONENT[self.turn]
        flipped = []
        for dr, dc in DIRECTIONS:
            r, c, run = row + dr, col + dc, []
            while 0 <= r < self.size and 0 <= c < self.size:
                here = self.cells[r * self.size + c]
                if here != enemy:
                    if here == self.turn:
                        flipped += run
                    break
                run.append(r * self.size + c)
                r, c = r + dr, c + dc
        return flipped

    @cached_property
    def legal(self):
        """Mapping of playable index -> discs that would flip."""
        found = {}
        for index in range(len(self.cells)):
            if flips := self._captures(index):
                found[index] = flips
        return found

    def play(self, index):
        cells = list(self.cells)
        for target in (index, *self.legal[index]):
            cells[target] = self.turn
        return Position(self.size, tuple(cells), OPPONENT[self.turn])

    def pass_turn(self):
        return Position(self.size, self.cells, OPPONENT[self.turn], self.passes + 1)

    @cached_property
    def over(self):
        return not self.legal and not self.pass_turn().legal

    def count(self, disc):
        return self.cells.count(disc)

    def name(self, index):
        row, col = divmod(index, self.size)
        return f"{ascii_lowercase[col]}{row + 1}"

    def parse(self, text):
        column, digits = text[:1].lower(), text[1:]
        if column in ascii_lowercase[:self.size] and digits.isdecimal():
            row = int(digits)
            if 1 <= row <= self.size:
                return (row - 1) * self.size + ascii_lowercase.index(column)
        raise IllegalInput(f"not a square on this board: {text}")

    def __str__(self):
        header = "    " + " ".join(ascii_lowercase[:self.size])
        body = (f"{r + 1:>3} " + " ".join(self.cells[r * self.size:(r + 1) * self.size])
                for r in range(self.size))
        return "\n".join([header, *body])


class Evaluator(ABC):
    @abstractmethod
    def __call__(self, position: Position, player: str) -> int:
        """Score a position from the point of view of `player`."""


class DiscDifference(Evaluator):
    def __call__(self, position, player):
        return position.count(player) - position.count(OPPONENT[player])


class Positional(Evaluator):
    """Corners are precious, the squares next to them are risky."""

    def __init__(self, size):
        last = size - 1
        self.weights = []
        for r in range(size):
            for c in range(size):
                edge_r, edge_c = min(r, last - r), min(c, last - c)
                match sorted((edge_r, edge_c)):
                    case [0, 0]:
                        weight = 50
                    case [0, 1] | [1, 1]:
                        weight = -12
                    case [0, _]:
                        weight = 6
                    case _:
                        weight = 1
                self.weights.append(weight)

    def __call__(self, position, player):
        total = 0
        for disc, weight in zip(position.cells, self.weights):
            if disc != EMPTY:
                total += weight if disc == player else -weight
        return total


class Searcher:
    WIN = 10_000

    def __init__(self, evaluator, depth):
        self.evaluate = evaluator
        self.depth = depth
        self.nodes = 0

    def negamax(self, position, depth, alpha, beta):
        self.nodes += 1
        if position.over:
            margin = DiscDifference()(position, position.turn)
            return (self.WIN + margin) if margin > 0 else (margin and -self.WIN + margin)
        if depth == 0:
            return self.evaluate(position, position.turn)
        if not position.legal:
            return -self.negamax(position.pass_turn(), depth - 1, -beta, -alpha)
        best = -sys.maxsize
        for move in position.legal:
            score = -self.negamax(position.play(move), depth - 1, -beta, -alpha)
            best = max(best, score)
            alpha = max(alpha, score)
            if alpha >= beta:
                break
        return best

    def choose(self, position):
        self.nodes = 0
        scored = [(-self.negamax(position.play(m), self.depth - 1,
                                 -sys.maxsize, sys.maxsize), -m, m)
                  for m in position.legal]
        score, _, move = max(scored)
        return move, score


class Game:
    def __init__(self, size=6, depth=3):
        self.history = [Position.initial(size)]
        self.searcher = Searcher(Positional(size), depth)

    @property
    def position(self):
        return self.history[-1]

    def apply(self, index):
        position = self.position
        if index not in position.legal:
            raise IllegalInput(f"{position.name(index)} captures nothing for {position.turn}")
        flips = len(position.legal[index])
        print(f"{position.turn} plays {position.name(index)}, flips {flips}")
        following = position.play(index)
        if not following.over and not following.legal:
            print(f"{following.turn} has no move and passes")
            following = following.pass_turn()
        self.history.append(following)
        if following.over:
            self.announce()

    def announce(self):
        black, white = self.position.count(BLACK), self.position.count(WHITE)
        if black == white:
            verdict = "draw"
        else:
            verdict = f"{BLACK if black > white else WHITE} wins"
        print(f"game over: X {black}, O {white} - {verdict}")

    def computer_move(self):
        if self.position.over:
            raise IllegalInput("the game is already over")
        move, _ = self.searcher.choose(self.position)
        self.apply(move)

    def do_play(self, square):
        if self.position.over:
            raise IllegalInput("the game is already over")
        self.apply(self.position.parse(square))

    def do_ai(self, count="1"):
        if not count.isdecimal() or not 1 <= int(count) <= 100:
            raise IllegalInput("ai expects a count from 1 to 100")
        for _ in range(int(count)):
            self.computer_move()

    def do_auto(self):
        while not self.position.over:
            self.computer_move()
        print(self.position)

    def do_show(self):
        print(self.position)
        print(f"to move: {self.position.turn}")

    def do_moves(self):
        names = [self.position.name(i) for i in self.position.legal]
        print("legal:", " ".join(names) or "(none)")

    def do_hint(self):
        if self.position.over:
            raise IllegalInput("no hint: game over")
        move, score = self.searcher.choose(self.position)
        print(f"hint: {self.position.name(move)} (score {score}, "
              f"{self.searcher.nodes} nodes)")

    def do_undo(self):
        if len(self.history) == 1:
            raise IllegalInput("nothing to undo")
        self.history.pop()
        print(f"undone; {self.position.turn} to move")

    def do_score(self):
        print(f"X={self.position.count(BLACK)} O={self.position.count(WHITE)}")


def new_game(args):
    if not 1 <= len(args) <= 2 or not all(a.isdecimal() for a in args):
        raise IllegalInput("usage: new SIZE [DEPTH]")
    size, depth = int(args[0]), int(args[1]) if len(args) > 1 else 3
    if size % 2 or not 4 <= size <= 10:
        raise IllegalInput("size must be even, 4 to 10")
    if not 1 <= depth <= 5:
        raise IllegalInput("depth must be 1 to 5")
    print(f"new game {size}x{size}, depth {depth}")
    return Game(size, depth)


def main():
    game = None
    for line_number, line in enumerate(sys.stdin, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        verb, args = words[0].lower(), words[1:]
        try:
            if verb == "new":
                game = new_game(args)
                continue
            if game is None:
                raise IllegalInput("start a game with 'new' first")
            handler = getattr(game, f"do_{verb}", None)
            if handler is None:
                raise IllegalInput(f"unknown command: {verb}")
            limit = 1 if verb in ("play", "ai") else 0
            if len(args) > limit or (verb == "play" and not args):
                raise IllegalInput(f"wrong arguments for {verb}")
            handler(*args)
        except IllegalInput as problem:
            print(f"[line {line_number}] {problem}")


if __name__ == "__main__":
    main()
