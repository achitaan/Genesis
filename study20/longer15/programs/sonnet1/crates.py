#!/usr/bin/env python3
"""Keep, play and solve crate pushing levels (commands on stdin)."""

import re
import sys
from collections import deque

WALL, FLOOR, GOAL = "X", "_", "o"
CELL_CHARS = "X_ocCmM"
DIRECTIONS = "dlru"                   # order which decides between ways
STEPS = {"d": (1, 0), "l": (0, -1), "r": (0, 1), "u": (-1, 0)}
MAX_SIDE = 20
MAX_CRATES = 8
FAR = 10 ** 9


class CommandError(Exception):
    """An error message for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def format_moves(letters):
    """Join equal neighbouring letters, as in "2r3Ru"."""
    parts = []
    for run in re.finditer(r"(.)\1*", "".join(letters)):
        length = len(run.group())
        parts.append((str(length) if length > 1 else "") + run.group(1))
    return "".join(parts)


class Level:
    """The fixed part of a level. Cells are numbered row by row, with a
    border of walls around the map."""

    def __init__(self, name, rows):
        self.name = name
        self.height = len(rows)
        self.width = max(len(r) for r in rows)
        self.stride = self.width + 2
        self.floor = set()
        self.goals = set()
        crates = set()
        self.man = None
        for r, row in enumerate(rows, 1):
            for c, char in enumerate(row, 1):
                cell = self.cell(r, c)
                if char == WALL:
                    continue
                self.floor.add(cell)
                if char in "oCM":
                    self.goals.add(cell)
                if char in "cC":
                    crates.add(cell)
                if char in "mM":
                    self.man = cell
        self.crates = frozenset(crates)
        self.delta = {d: dr * self.stride + dc for d, (dr, dc) in STEPS.items()}
        self._distances = None

    def cell(self, row, column):
        return row * self.stride + column

    def place(self, cell):
        return divmod(cell, self.stride)

    def describe(self):
        return "level %s: %d rows, %d columns, %d crates" % (
            self.name, self.height, self.width, len(self.crates))

    def draw(self, char_at):
        return ["".join(char_at(self.cell(r, c)) for c in range(1, self.width + 1))
                for r in range(1, self.height + 1)]

    def terrain(self, cell):
        if cell not in self.floor:
            return WALL
        return GOAL if cell in self.goals else FLOOR

    @property
    def distances(self):
        """For every goal: cell -> pushes needed to bring a lone crate there."""
        if self._distances is None:
            self._distances = [self._distances_to(g) for g in sorted(self.goals)]
        return self._distances

    def _distances_to(self, goal):
        found = {goal: 0}
        queue = deque([goal])
        while queue:
            to = queue.popleft()
            for delta in self.delta.values():
                start = to - delta
                if (start not in found and start in self.floor
                        and start - delta in self.floor):
                    found[start] = found[to] + 1
                    queue.append(start)
        return found

    def dead_cells(self):
        return {c for c in self.floor
                if not any(c in table for table in self.distances)}

    def lower_bound(self, crates):
        """Smallest sum of distances with one goal per crate, or FAR."""
        best = {0: 0}                 # used goals (bit mask) -> smallest sum
        tables = self.distances
        for crate in crates:
            following = {}
            for used, total in best.items():
                for i, table in enumerate(tables):
                    if used >> i & 1 or crate not in table:
                        continue
                    key, value = used | 1 << i, total + table[crate]
                    if value < following.get(key, FAR):
                        following[key] = value
            best = following
        return min(best.values(), default=FAR)

    def walk(self, start, target, crates):
        """The first shortest way without pushing as a string, or None."""
        came = {start: None}
        queue = deque([start])
        while queue and target not in came:
            here = queue.popleft()
            for d in DIRECTIONS:
                there = here + self.delta[d]
                if there not in came and there in self.floor and there not in crates:
                    came[there] = (here, d)
                    queue.append(there)
        if target not in came:
            return None
        way = []
        while came[target] is not None:
            target, d = came[target]
            way.append(d)
        return "".join(reversed(way))

    def reachable(self, start, crates):
        seen = {start}
        todo = [start]
        while todo:
            here = todo.pop()
            for delta in self.delta.values():
                there = here + delta
                if there not in seen and there in self.floor and there not in crates:
                    seen.add(there)
                    todo.append(there)
        return seen


class Position:
    """A position in a level together with the moves which led to it."""

    def __init__(self, level):
        self.level = level
        self.man = level.man
        self.crates = set(level.crates)
        self.history = []             # (direction, was it a push)

    def copy(self):
        other = Position(self.level)
        other.man = self.man
        other.crates = set(self.crates)
        other.history = list(self.history)
        return other

    def solved(self):
        return self.crates <= self.level.goals

    def pushes(self):
        return sum(pushed for _, pushed in self.history)

    def letters(self):
        return [d.upper() if pushed else d for d, pushed in self.history]

    def move(self, d):
        """Move the man. Return None, or why this is not possible."""
        delta = self.level.delta[d]
        there = self.man + delta
        if there not in self.level.floor:
            return "wall"
        pushed = there in self.crates
        if pushed:
            beyond = there + delta
            if beyond not in self.level.floor or beyond in self.crates:
                return "crate cannot move"
            self.crates.remove(there)
            self.crates.add(beyond)
        self.man = there
        self.history.append((d, pushed))
        return None

    def take_back(self):
        d, pushed = self.history.pop()
        delta = self.level.delta[d]
        if pushed:
            self.crates.remove(self.man + delta)
            self.crates.add(self.man)
        self.man -= delta
        return d


# ----------------------------------------------------------------- searching

def push_route(level, man, crates, start, goal):
    """Directions of the fewest pushes bringing one crate to goal, or None."""
    others = crates - {start}
    first = (start, man)
    came = {first: None}
    queue = deque([first])
    while queue:
        state = queue.popleft()
        crate, here = state
        reach = level.reachable(here, others | {crate})
        for d in DIRECTIONS:
            delta = level.delta[d]
            new = crate + delta
            if crate - delta not in reach or new not in level.floor or new in others:
                continue
            following = (new, crate)
            if following in came:
                continue
            came[following] = (state, d)
            if new == goal:
                route = []
                while came[following] is not None:
                    following, step = came[following]
                    route.append(step)
                return route[::-1]
            queue.append(following)
    return None


class PushSearch:
    """Searches over crate positions and the region of the man, with sets of
    cells held as bit masks. A state is (crates, lowest cell of the region).
    """

    def __init__(self, level):
        self.level = level
        self.floor = self.mask(level.floor)
        self.goals = self.mask(level.goals)
        self.dead = self.mask(level.dead_cells())
        stride = level.stride
        # squares of 2 by 2 cells containing a cell
        self.squares = {c: [(1 << a) | (1 << a + 1) | (1 << a + stride)
                            | (1 << a + stride + 1)
                            for a in (c, c - 1, c - stride, c - stride - 1)]
                        for c in level.floor}
        self.bounds = {}              # crates -> pushes needed at least

    @staticmethod
    def mask(cells):
        return sum(1 << c for c in cells)

    def region(self, start_bit, boxes):
        stride = self.level.stride
        free = self.floor & ~boxes
        reach = start_bit
        while True:
            grown = (reach | reach << 1 | reach >> 1
                     | reach << stride | reach >> stride) & free
            if grown == reach:
                return reach
            reach = grown

    def bound(self, boxes):
        value = self.bounds.get(boxes)
        if value is None:
            cells = []
            rest = boxes
            while rest:
                bit = rest & -rest
                rest -= bit
                cells.append(bit.bit_length() - 1)
            value = self.bounds[boxes] = self.level.lower_bound(cells)
        return value

    def frozen(self, boxes, cell):
        """Is there a square with the cell which can never be cleared?"""
        blocked = boxes | ~self.floor
        return any(square & blocked == square and square & boxes & ~self.goals
                   for square in self.squares[cell])

    def pushes(self, boxes, reach):
        """(crate cell, direction, new crates) for every sensible push, in
        the order which decides between solutions."""
        found = []
        free = self.floor & ~boxes & ~self.dead
        for order, d in enumerate(DIRECTIONS):
            delta = self.level.delta[d]
            # crates with the man behind them and a free cell before them
            behind = reach << delta if delta > 0 else reach >> -delta
            ahead = free >> delta if delta > 0 else free << -delta
            movable = boxes & behind & ahead
            while movable:
                bit = movable & -movable
                movable -= bit
                found.append((bit.bit_length() - 1, order, delta, d))
        found.sort()
        for cell, _, delta, d in found:
            new = cell + delta
            new_boxes = boxes ^ (1 << cell) ^ (1 << new)
            if not self.frozen(new_boxes, new):
                yield cell, d, new_boxes

    def fewest(self, boxes, reach, limit):
        """The smallest number of pushes to solve, if at most limit, else None.
        A best first search by pushes done plus pushes needed at least."""
        start = (boxes, reach & -reach)
        done = {start: 0}             # state -> fewest pushes found
        buckets = [[] for _ in range(limit + 1)]
        estimate = self.bound(boxes)
        if estimate > limit:
            return None
        buckets[estimate].append((0, start, reach))
        for total, bucket in enumerate(buckets):
            while bucket:             # last in first out: deepest first
                depth, state, reach = bucket.pop()
                if done[state] < depth:
                    continue
                for cell, _, new_boxes in self.pushes(state[0], reach):
                    estimate = depth + 1 + self.bound(new_boxes)
                    if estimate > limit:
                        continue
                    if new_boxes & ~self.goals == 0 and estimate <= total:
                        return depth + 1
                    new_reach = self.region(1 << cell, new_boxes)
                    key = (new_boxes, new_reach & -new_reach)
                    if done.get(key, FAR) > depth + 1:
                        done[key] = depth + 1
                        buckets[estimate].append((depth + 1, key, new_reach))
        return None

    def first_way(self, boxes, reach, length):
        """The deciding solution with length pushes. A breadth first search
        which makes the successors of each state in their order."""
        start = (boxes, reach & -reach)
        came = {start: None}
        frontier = [(start, reach)]
        for depth in range(1, length + 1):
            following = []
            for state, reach in frontier:
                for cell, d, new_boxes in self.pushes(state[0], reach):
                    if depth + self.bound(new_boxes) > length:
                        continue
                    new_reach = self.region(1 << cell, new_boxes)
                    key = (new_boxes, new_reach & -new_reach)
                    if key in came:
                        continue
                    came[key] = (state, cell, d)
                    if new_boxes & ~self.goals == 0:
                        route = []
                        while came[key] is not None:
                            key, from_cell, step = came[key]
                            route.append((from_cell, step))
                        return route[::-1]
                    following.append((key, new_reach))
            frontier = following
        return None


def solve(level, man, crates, limit):
    """The pushes [(crate cell, direction)] of the best solution of an unsolved
    position with at most limit pushes, or None."""
    search = PushSearch(level)
    boxes = search.mask(crates)
    reach = search.region(1 << man, boxes)
    length = search.fewest(boxes, reach, limit)
    return None if length is None else search.first_way(boxes, reach, length)


# ----------------------------------------------------------------- program

class Program:
    def __init__(self):
        self.levels = {}
        self.scores = {}              # name -> [times, (moves, pushes)]
        self.game = None              # Position
        self.redo_stack = []
        self.marks = {}
        self.output = []

    def say(self, text):
        self.output.append(text)

    def say_all(self, lines):
        self.output.extend(lines)

    def level(self, name):
        if name not in self.levels:
            raise CommandError("no level %s" % name)
        return self.levels[name]

    def current(self):
        if self.game is None:
            raise CommandError("no level is open")
        return self.game

    # levels

    def cmd_level(self, name, body):
        if name in self.levels:
            raise CommandError("level %s is there already" % name)
        if not body:
            raise CommandError("map is empty")
        rows = []
        for number, line in body:
            row = line.strip(" ")
            if not (1 <= len(row) <= MAX_SIDE and set(row) <= set(CELL_CHARS)):
                raise CommandError("bad row %s" % row, number)
            rows.append(row)
        if len(rows) > MAX_SIDE:
            raise CommandError("more than 20 rows")
        text = "".join(rows)
        men = sum(text.count(c) for c in "mM")
        crates = sum(text.count(c) for c in "cC")
        goals = sum(text.count(c) for c in "oCM")
        if men != 1:
            raise CommandError("%d men instead of 1" % men)
        if not crates:
            raise CommandError("no crates")
        if crates > MAX_CRATES:
            raise CommandError("more than %d crates" % MAX_CRATES)
        if crates != goals:
            raise CommandError("%d crates but %d goals" % (crates, goals))
        self.levels[name] = Level(name, rows)
        self.say(self.levels[name].describe())

    def cmd_levels(self):
        for name in sorted(self.levels):
            self.say(self.levels[name].describe())
        if not self.levels:
            self.say("no levels")

    def cmd_scores(self):
        for name in sorted(self.levels):
            if name in self.scores:
                times, (moves, pushes) = self.scores[name]
                self.say("%s: solved %d times, best %d moves, %d pushes"
                         % (name, times, moves, pushes))
            else:
                self.say("%s: not solved" % name)
        if not self.levels:
            self.say("no levels")

    def cmd_play(self, name):
        self.game = Position(self.level(name))
        self.redo_stack = []
        self.marks = {}

    def cmd_try(self, name, moves):
        position = Position(self.level(name))
        for number, d in enumerate(expand(moves), 1):
            problem = position.move(d)
            if problem:
                self.say("stopped at move %d: %s" % (number, problem))
                return
        verdict = "solved" if position.solved() else "not solved"
        self.say("%s after %d moves, %d pushes"
                 % (verdict, len(position.history), position.pushes()))

    # moving

    def _move(self, d, solved_lines):
        """One move of the game; collect the line for a new solution."""
        game = self.game
        was_solved = game.solved()
        problem = game.move(d)
        if problem:
            return problem
        self.redo_stack = []
        if game.history[-1][1] and not was_solved and game.solved():
            result = (len(game.history), game.pushes())
            solved_lines.append("solved with %d moves, %d pushes" % result)
            score = self.scores.setdefault(game.level.name, [0, result])
            score[0] += 1
            score[1] = min(score[1], result)
        return None

    def cmd_go(self, moves):
        self.current()
        for number, d in enumerate(expand(moves), 1):
            lines = []
            problem = self._move(d, lines)
            self.say_all(lines)
            if problem:
                self.say("stopped at move %d: %s" % (number, problem))
                return

    def _inside(self, row, column):
        level = self.game.level
        if not (1 <= row <= level.height and 1 <= column <= level.width):
            raise CommandError("no cell %d %d" % (row, column))
        return level.cell(row, column)

    def _check_free(self, cell):
        game = self.game
        if cell not in game.level.floor or cell in game.crates:
            raise CommandError("cell %d %d is not free" % game.level.place(cell))

    def cmd_walk(self, row, column):
        game = self.current()
        target = self._inside(row, column)
        self._check_free(target)
        way = game.level.walk(game.man, target, game.crates)
        if way is None:
            raise CommandError("no way to %d %d" % (row, column))
        for d in way:
            self._move(d, [])
        self.say("%d moves: %s" % (len(way), format_moves(way)) if way else "0 moves")

    def cmd_push(self, row1, column1, row2, column2):
        game = self.current()
        start = self._inside(row1, column1)
        goal = self._inside(row2, column2)
        if start not in game.crates:
            raise CommandError("no crate at %d %d" % (row1, column1))
        self._check_free(goal)
        route = push_route(game.level, game.man, game.crates, start, goal)
        if route is None:
            raise CommandError("crate cannot get to %d %d" % (row2, column2))
        before = len(game.history)
        solved_lines = []
        crate = start
        for d in route:
            delta = game.level.delta[d]
            for step in game.level.walk(game.man, crate - delta, game.crates):
                self._move(step, solved_lines)
            self._move(d, solved_lines)
            crate += delta
        letters = game.letters()[before:]
        self.say("%d pushes, %d moves: %s"
                 % (len(route), len(letters), format_moves(letters)))
        self.say_all(solved_lines)

    def cmd_undo(self, count):
        game = self.current()
        if count > len(game.history):
            raise CommandError("only %d moves to take back" % len(game.history))
        for _ in range(count):
            self.redo_stack.append(game.take_back())

    def cmd_redo(self, count):
        game = self.current()
        if count > len(self.redo_stack):
            raise CommandError("only %d moves to do again" % len(self.redo_stack))
        for _ in range(count):
            game.move(self.redo_stack.pop())

    def cmd_mark(self, name):
        self.marks[name] = self.current().copy()

    def cmd_back(self, name):
        self.current()
        if name not in self.marks:
            raise CommandError("no mark %s" % name)
        self.game = self.marks[name].copy()
        self.redo_stack = []

    # looking

    def _picture(self, extra=frozenset()):
        game = self.game
        level = game.level

        def char_at(cell):
            goal = cell in level.goals
            if cell in game.crates:
                return "C" if goal else "c"
            if cell == game.man:
                return "M" if goal else "m"
            return "+" if cell in extra else level.terrain(cell)

        return level.draw(char_at)

    def cmd_show(self):
        game = self.current()
        self.say_all(self._picture())
        self.say("%d moves, %d pushes, %d of %d crates on goals" % (
            len(game.history), game.pushes(),
            len(game.crates & game.level.goals), len(game.crates)))

    def cmd_moves(self):
        letters = self.current().letters()
        if letters:
            self.say("%d moves: %s" % (len(letters), format_moves(letters)))
        else:
            self.say("0 moves")

    def cmd_reach(self):
        game = self.current()
        cells = game.level.reachable(game.man, game.crates) - {game.man}
        self.say_all(self._picture(cells))
        self.say("%d cells" % len(cells))

    def cmd_trail(self):
        game = self.current()
        level = game.level
        cell = level.man
        entered = {cell: 1}
        for d, _ in game.history:
            cell += level.delta[d]
            entered[cell] = entered.get(cell, 0) + 1
        self.say_all(level.draw(
            lambda c: str(min(entered[c], 9)) if c in entered else level.terrain(c)))

    def cmd_dead(self):
        level = self.current().level
        dead = level.dead_cells()
        self.say_all(level.draw(lambda c: "x" if c in dead else level.terrain(c)))
        self.say("%d dead cells" % len(dead))

    def cmd_check(self):
        game = self.current()
        level = game.level
        dead = level.dead_cells()
        lines = ["crate at %d %d is on a dead cell" % level.place(c)
                 for c in sorted(game.crates & dead)]
        for row in range(1, level.height):
            for column in range(1, level.width):
                corner = level.cell(row, column)
                square = [corner, corner + 1, corner + level.stride,
                          corner + level.stride + 1]
                if (all(c not in level.floor or c in game.crates for c in square)
                        and any(c in game.crates and c not in level.goals
                                for c in square)):
                    lines.append("block at %d %d" % (row, column))
        self.say_all(lines or ["no trouble"])

    def cmd_bound(self):
        game = self.current()
        bound = game.level.lower_bound(game.crates)
        self.say("cannot be solved" if bound >= FAR
                 else "at least %d pushes" % bound)

    def cmd_solve(self, limit):
        game = self.current()
        if game.solved():
            self.say("solved already")
            return
        level = game.level
        route = solve(level, game.man, game.crates, limit)
        if route is None:
            self.say("no solution with %d pushes" % limit)
            return
        position = game.copy()
        position.history = []
        for crate, d in route:
            for step in level.walk(position.man, crate - level.delta[d],
                                   position.crates):
                position.move(step)
            position.move(d)
        letters = position.letters()
        self.say("%d pushes, %d moves: %s"
                 % (len(route), len(letters), format_moves(letters)))


# ----------------------------------------------------------------- input

MOVES_RE = re.compile(r"(?:[0-9]*[udlrUDLR])+")


def expand(moves):
    """The single directions of a list of (count, direction)."""
    for count, d in moves:
        for _ in range(count):
            yield d


def moves_field(word):
    if not MOVES_RE.fullmatch(word):
        return None
    moves = []
    for digits, letter in re.findall(r"([0-9]*)([udlrUDLR])", word):
        count = int(digits) if digits else 1
        if not 1 <= count <= 999:
            return None
        moves.append((count, letter.lower()))
    return moves


def number(low, high):
    def check(word):
        if not re.fullmatch(r"[0-9]+", word):
            return None
        value = int(word)
        return value if low <= value <= high else None

    return check


def name_field(word):
    return word if re.fullmatch(r"[a-z][a-z0-9]{0,11}", word) else None


COORDINATE = number(1, 20)
COMMANDS = {
    "level": (name_field,), "levels": (), "play": (name_field,),
    "try": (name_field, moves_field), "go": (moves_field,),
    "walk": (COORDINATE, COORDINATE),
    "push": (COORDINATE, COORDINATE, COORDINATE, COORDINATE),
    "undo": (number(1, 999),), "redo": (number(1, 999),),
    "mark": (name_field,), "back": (name_field,), "show": (), "moves": (),
    "reach": (), "trail": (), "dead": (), "check": (), "bound": (),
    "solve": (number(1, 60),), "scores": (),
}
BLOCK_COMMANDS = {"level"}


def execute(program, words, body, closed):
    command, fields = words[0], words[1:]
    checks = COMMANDS.get(command)
    if checks is None:
        raise CommandError("unknown command %s" % command)
    if len(fields) != len(checks):
        raise CommandError("wrong number of fields")
    values = []
    for field, check in zip(fields, checks):
        value = check(field)
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    if command in BLOCK_COMMANDS:
        if not closed:
            raise CommandError("%s without end" % command)
        values.append(body)
    getattr(program, "cmd_" + command)(*values)


def is_ignored(line):
    text = line.strip(" ")
    return not text or text.startswith("#")


def run(text):
    program = Program()
    lines = enumerate(text.split("\n"), 1)
    for number_, line in lines:
        if is_ignored(line):
            continue
        words = line.split()
        body, closed = [], False
        if words[0] in BLOCK_COMMANDS:
            for inner_number, inner in lines:
                if inner.strip(" ") == "end":
                    closed = True
                    break
                if not is_ignored(inner):
                    body.append((inner_number, inner))
        try:
            execute(program, words, body, closed)
        except CommandError as error:
            program.say("line %d: %s" % (error.line or number_, error))
    return "".join(out + "\n" for out in program.output)


def main():
    sys.stdout.write(run(sys.stdin.read()))


if __name__ == "__main__":
    main()
