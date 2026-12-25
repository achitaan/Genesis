#!/usr/bin/env python3
"""A crate pushing game: keep levels, play them and solve them."""

import re
import sys
from collections import deque

LETTERS = "dlru"  # this order decides which of several ways is "the first"
MAP_CHARS = "X_ocCmM"
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}")
MOVES_RE = re.compile(r"(?:[0-9]*[udlrUDLR])+")
MOVE_GROUP_RE = re.compile(r"([0-9]*)([udlrUDLR])")


class CommandError(Exception):
    """An error to be reported for the current line."""


def encode_moves(moves):
    """`moves` is a sequence of letters, capital for pushes."""
    parts = []
    start = 0
    for index in range(1, len(moves) + 1):
        if index == len(moves) or moves[index] != moves[start]:
            count = index - start
            parts.append(f"{count if count > 1 else ''}{moves[start]}")
            start = index
    return "".join(parts)


class Level:
    """A map. Cells are numbers in a grid that has a wall border around it."""

    def __init__(self, name, rows):
        self.name = name
        self.height = len(rows)
        self.width = max(len(row) for row in rows)
        self.stride = self.width + 2
        self.steps = (self.stride, -1, 1, -self.stride)  # d l r u
        total = self.stride * (self.height + 2)
        self.wall = [True] * total
        self.goals = set()
        crates = set()
        self.man = None
        for r, row in enumerate(rows, 1):
            for c, char in enumerate(row, 1):
                cell = self.cell(r, c)
                self.wall[cell] = char == "X"
                if char in "oCM":
                    self.goals.add(cell)
                if char in "cC":
                    crates.add(cell)
                if char in "mM":
                    self.man = cell
        self.crates = frozenset(crates)
        self._goal_distances = None

    def cell(self, row, column):
        return row * self.stride + column

    def coordinates(self, cell):
        return divmod(cell, self.stride)

    def rows(self, symbol):
        """The map as text rows, with `symbol(cell)` for every cell."""
        return ["".join(symbol(self.cell(r, c)) for c in range(1, self.width + 1))
                for r in range(1, self.height + 1)]

    def summary(self):
        return (f"level {self.name}: {self.height} rows, {self.width} columns, "
                f"{len(self.crates)} crates")

    def floor_symbol(self, cell):
        if self.wall[cell]:
            return "X"
        return "o" if cell in self.goals else "_"

    def reachable(self, start, crates):
        """Cells the man can walk to, mapped to (previous cell, direction)."""
        wall = self.wall
        came_from = {start: None}
        queue = [start]
        for cell in queue:  # the list grows while it is being walked
            for direction, step in enumerate(self.steps):
                new = cell + step
                if new not in came_from and not wall[new] and new not in crates:
                    came_from[new] = (cell, direction)
                    queue.append(new)
        return came_from

    def walk_moves(self, start, goal, crates):
        """The first shortest walk as a list of letters, or None."""
        came_from = self.reachable(start, crates)
        if goal not in came_from:
            return None
        moves = []
        while goal != start:
            goal, direction = came_from[goal]
            moves.append(LETTERS[direction])
        moves.reverse()
        return moves

    def moves_for_pushes(self, man, crates, pushes):
        """All moves (letters) needed to do the pushes (crate, direction)."""
        crates = set(crates)
        moves = []
        for crate, direction in pushes:
            step = self.steps[direction]
            moves += self.walk_moves(man, crate - step, crates)
            moves.append(LETTERS[direction].upper())
            crates.remove(crate)
            crates.add(crate + step)
            man = crate
        return moves

    def goal_distances(self):
        """For every goal: cell -> pushes needed to bring a lone crate there."""
        if self._goal_distances is None:
            wall = self.wall
            self._goal_distances = []
            for goal in sorted(self.goals):
                distance = {goal: 0}
                queue = deque([goal])
                while queue:
                    cell = queue.popleft()
                    for step in self.steps:
                        before = cell - step
                        if before not in distance and not wall[before] and not wall[before - step]:
                            distance[before] = distance[cell] + 1
                            queue.append(before)
                self._goal_distances.append(distance)
        return self._goal_distances

    def live_cells(self):
        return set().union(*self.goal_distances())

    def bound(self, crates):
        """Least sum of distances with a goal for every crate, or None."""
        best = {0: 0}  # set of used goals -> least sum
        for crate in crates:
            costs = [(1 << i, d[crate]) for i, d in enumerate(self.goal_distances()) if crate in d]
            following = {}
            for used, total in best.items():
                for bit, cost in costs:
                    if not used & bit:
                        new = used | bit
                        if total + cost < following.get(new, 1 << 30):
                            following[new] = total + cost
            best = following
            if not best:
                return None
        return min(best.values())


class Solver:
    """Search for the first of the solutions with the fewest pushes."""

    def __init__(self, level, man, crates):
        self.level = level
        self.man = man
        self.crates = frozenset(crates)
        live = level.live_cells()
        self.nearest = {cell: min(d[cell] for d in level.goal_distances() if cell in d)
                        for cell in live}
        self.bounds = {}

    def solve(self, limit):
        """Return a list of pushes (crate, direction), or None."""
        estimate = self.level.bound(self.crates)
        while estimate is not None and estimate <= limit:
            pushes, estimate = self.search(estimate)
            if pushes is not None:
                return pushes
        return None

    def blocked(self, crate, crates):
        """Is there a 2x2 block around `crate` that can never move again?"""
        level = self.level
        wall, goals = level.wall, level.goals
        for dx in (-1, 1):
            for dy in (-level.stride, level.stride):
                square = (crate, crate + dx, crate + dy, crate + dx + dy)
                if (all(wall[c] or c in crates for c in square)
                        and any(c in crates and c not in goals for c in square)):
                    return True
        return False

    def search(self, bound):
        """Breadth first search that drops positions needing over `bound` pushes.

        Returns (pushes, None) on success, else (None, next bound to try).
        """
        level = self.level
        wall, steps, nearest = level.wall, level.steps, self.nearest
        start_region = level.reachable(self.man, self.crates)
        seen = {(self.crates, min(start_region))}
        frontier = [(self.crates, start_region, None, sum(nearest[c] for c in self.crates))]
        next_bound = None
        depth = 0
        while frontier:
            depth += 1
            following = []
            for crates, region, history, loose in frontier:
                for crate in sorted(crates):
                    for direction, step in enumerate(steps):
                        target = crate + step
                        if (crate - step not in region or wall[target] or target in crates
                                or target not in nearest):
                            continue
                        new_crates = (crates - {crate}) | {target}
                        new_loose = loose - nearest[crate] + nearest[target]
                        need = depth + new_loose
                        if need <= bound:
                            exact = self.bounds.get(new_crates, -1)
                            if exact == -1:
                                exact = self.bounds[new_crates] = level.bound(new_crates)
                            if exact is None:
                                continue
                            need = depth + exact
                        if need > bound:
                            if next_bound is None or need < next_bound:
                                next_bound = need
                            continue
                        if self.blocked(target, new_crates):
                            continue
                        new_history = (history, (crate, direction))
                        if need == depth:  # all crates are on goals
                            return self.unwind(new_history), None
                        new_region = level.reachable(crate, new_crates)
                        key = (new_crates, min(new_region))
                        if key not in seen:
                            seen.add(key)
                            following.append((new_crates, new_region, new_history, new_loose))
            frontier = following
        return None, next_bound

    @staticmethod
    def unwind(history):
        pushes = []
        while history:
            history, push = history
            pushes.append(push)
        pushes.reverse()
        return pushes


class Position:
    """A position that can be changed by moves."""

    def __init__(self, level, man=None, crates=None, history=()):
        self.level = level
        self.man = level.man if man is None else man
        self.crates = set(level.crates if crates is None else crates)
        self.history = list(history)  # letters, capital for pushes
        self.pushes = sum(m.isupper() for m in self.history)

    def solved(self):
        return self.crates <= self.level.goals

    def move(self, direction):
        """Move the man; return None or the reason why he cannot."""
        step = self.level.steps[direction]
        target = self.man + step
        if self.level.wall[target]:
            return "wall"
        letter = LETTERS[direction]
        if target in self.crates:
            behind = target + step
            if self.level.wall[behind] or behind in self.crates:
                return "crate cannot move"
            self.crates.remove(target)
            self.crates.add(behind)
            self.pushes += 1
            letter = letter.upper()
        self.man = target
        self.history.append(letter)
        return None

    def take_back(self):
        letter = self.history.pop()
        step = self.level.steps[LETTERS.index(letter.lower())]
        if letter.isupper():
            self.crates.remove(self.man + step)
            self.crates.add(self.man)
            self.pushes -= 1
        self.man -= step
        return letter

    def symbol(self, cell):
        if cell in self.crates:
            return "C" if cell in self.level.goals else "c"
        if cell == self.man:
            return "M" if cell in self.level.goals else "m"
        return self.level.floor_symbol(cell)


class Game:
    def __init__(self, level):
        self.level = level
        self.position = Position(level)
        self.undone = []  # directions that can be done again
        self.marks = {}


# ---------------------------------------------------------------- fields

def name_field(text):
    if NAME_RE.fullmatch(text):
        return text
    raise CommandError(f"bad field {text}")


def number_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise CommandError(f"bad field {text}")
    return parse


def moves_field(text):
    """Return the directions of all moves."""
    if not MOVES_RE.fullmatch(text):
        raise CommandError(f"bad field {text}")
    directions = []
    for count, letter in MOVE_GROUP_RE.findall(text):
        times = int(count) if count else 1
        if not 1 <= times <= 999:
            raise CommandError(f"bad field {text}")
        directions += [LETTERS.index(letter.lower())] * times
    return directions


COORDINATE = number_field(1, 20)
COUNT = number_field(1, 999)

# command -> parsers of its fields
COMMANDS = {
    "levels": (), "play": (name_field,), "try": (name_field, moves_field),
    "go": (moves_field,), "walk": (COORDINATE,) * 2, "push": (COORDINATE,) * 4,
    "undo": (COUNT,), "redo": (COUNT,), "mark": (name_field,), "back": (name_field,),
    "show": (), "moves": (), "reach": (), "trail": (), "dead": (), "check": (),
    "bound": (), "solve": (number_field(1, 60),), "scores": (),
}
NO_GAME_NEEDED = {"levels", "play", "try", "scores"}


# ---------------------------------------------------------------- commands

class Interpreter:
    def __init__(self, out):
        self.out = out
        self.levels = {}
        self.game = None
        self.solutions = {}  # level name -> list of (moves, pushes)

    def emit(self, text):
        self.out.append(text)

    def execute(self, word, fields):
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        parsers = COMMANDS[word]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        arguments = [parser(field) for parser, field in zip(parsers, fields)]
        if word not in NO_GAME_NEEDED and self.game is None:
            raise CommandError("no level is open")
        getattr(self, "do_" + word)(*arguments)

    # -- levels

    def define_level(self, number, fields, rows, ended):
        """Handle a level block; `rows` holds (line number, text)."""
        line = number
        try:
            if len(fields) != 1:
                raise CommandError("wrong number of fields")
            name = name_field(fields[0])
            if not ended:
                raise CommandError("level without end")
            if name in self.levels:
                raise CommandError(f"level {name} is there already")
            if not rows:
                raise CommandError("map is empty")
            for row_number, text in rows:
                if len(text) > 20 or any(c not in MAP_CHARS for c in text):
                    line = row_number
                    raise CommandError(f"bad row {text}")
            if len(rows) > 20:
                raise CommandError("more than 20 rows")
            everything = "".join(text for _, text in rows)
            men = everything.count("m") + everything.count("M")
            crates = everything.count("c") + everything.count("C")
            goals = sum(everything.count(c) for c in "oCM")
            if men != 1:
                raise CommandError(f"{men} men instead of 1")
            if not crates:
                raise CommandError("no crates")
            if crates > 8:
                raise CommandError("more than 8 crates")
            if crates != goals:
                raise CommandError(f"{crates} crates but {goals} goals")
        except CommandError as error:
            self.emit(f"line {line}: {error}")
            return
        level = self.levels[name] = Level(name, [text for _, text in rows])
        self.emit(level.summary())

    def level_named(self, name):
        if name not in self.levels:
            raise CommandError(f"no level {name}")
        return self.levels[name]

    def do_levels(self):
        self.out.extend([self.levels[n].summary() for n in sorted(self.levels)] or ["no levels"])

    def do_scores(self):
        for name in sorted(self.levels):
            found = self.solutions.get(name)
            if found:
                moves, pushes = min(found)
                self.emit(f"{name}: solved {len(found)} times, best {moves} moves, {pushes} pushes")
            else:
                self.emit(f"{name}: not solved")
        if not self.levels:
            self.emit("no levels")

    # -- playing

    def do_play(self, name):
        self.game = Game(self.level_named(name))

    def do_try(self, name, directions):
        position = Position(self.level_named(name))
        for index, direction in enumerate(directions, 1):
            reason = position.move(direction)
            if reason:
                self.emit(f"stopped at move {index}: {reason}")
                return
        start = "solved" if position.solved() else "not solved"
        self.emit(f"{start} after {len(position.history)} moves, {position.pushes} pushes")

    def play_move(self, direction, messages):
        """Do one move of the game; note a new solution in `messages`."""
        position = self.game.position
        was_solved = position.solved()
        reason = position.move(direction)
        if reason:
            return reason
        self.game.undone.clear()
        if position.history[-1].isupper() and not was_solved and position.solved():
            score = (len(position.history), position.pushes)
            self.solutions.setdefault(self.game.level.name, []).append(score)
            messages.append(f"solved with {score[0]} moves, {score[1]} pushes")
        return None

    def do_go(self, directions):
        for index, direction in enumerate(directions, 1):
            reason = self.play_move(direction, self.out)
            if reason:
                self.emit(f"stopped at move {index}: {reason}")
                return

    def play_letters(self, letters):
        messages = []
        for letter in letters:
            self.play_move(LETTERS.index(letter.lower()), messages)
        return messages

    def cell_on_map(self, row, column):
        level = self.game.level
        if row > level.height or column > level.width:
            raise CommandError(f"no cell {row} {column}")
        return level.cell(row, column)

    def check_free(self, cell, row, column):
        if self.game.level.wall[cell] or cell in self.game.position.crates:
            raise CommandError(f"cell {row} {column} is not free")

    def do_walk(self, row, column):
        cell = self.cell_on_map(row, column)
        self.check_free(cell, row, column)
        position = self.game.position
        moves = self.game.level.walk_moves(position.man, cell, position.crates)
        if moves is None:
            raise CommandError(f"no way to {row} {column}")
        messages = self.play_letters(moves)
        self.emit(f"{len(moves)} moves: {encode_moves(moves)}" if moves else "0 moves")
        self.out.extend(messages)

    def do_push(self, row, column, to_row, to_column):
        start = self.cell_on_map(row, column)
        goal = self.cell_on_map(to_row, to_column)
        position = self.game.position
        if start not in position.crates:
            raise CommandError(f"no crate at {row} {column}")
        self.check_free(goal, to_row, to_column)
        pushes = self.push_route(start, goal)
        if pushes is None:
            raise CommandError(f"crate cannot get to {to_row} {to_column}")
        moves = self.game.level.moves_for_pushes(position.man, position.crates, pushes)
        messages = self.play_letters(moves)
        self.emit(f"{len(pushes)} pushes, {len(moves)} moves: {encode_moves(moves)}")
        self.out.extend(messages)

    def push_route(self, start, goal):
        """The first shortest list of pushes moving one crate to `goal`."""
        level = self.game.level
        others = self.game.position.crates - {start}
        queue = deque([(start, self.game.position.man, ())])
        seen = set()
        while queue:
            crate, man, pushes = queue.popleft()
            region = level.reachable(man, others | {crate})
            for direction, step in enumerate(level.steps):
                target = crate + step
                if crate - step not in region or level.wall[target] or target in others:
                    continue
                if (target, direction) in seen:
                    continue
                seen.add((target, direction))
                route = pushes + ((crate, direction),)
                if target == goal:
                    return route
                queue.append((target, crate, route))
        return None

    # -- going back and forth

    def do_undo(self, count):
        game = self.game
        available = len(game.position.history)
        if count > available:
            raise CommandError(f"only {available} moves to take back")
        for _ in range(count):
            game.undone.append(game.position.take_back())

    def do_redo(self, count):
        game = self.game
        if count > len(game.undone):
            raise CommandError(f"only {len(game.undone)} moves to do again")
        for _ in range(count):
            game.position.move(LETTERS.index(game.undone.pop().lower()))

    def do_mark(self, name):
        position = self.game.position
        self.game.marks[name] = (position.man, frozenset(position.crates), tuple(position.history))

    def do_back(self, name):
        if name not in self.game.marks:
            raise CommandError(f"no mark {name}")
        man, crates, history = self.game.marks[name]
        self.game.position = Position(self.game.level, man, crates, history)
        self.game.undone.clear()

    # -- looking

    def do_show(self):
        position, level = self.game.position, self.game.level
        self.out.extend(level.rows(position.symbol))
        on_goals = len(position.crates & level.goals)
        self.emit(f"{len(position.history)} moves, {position.pushes} pushes, "
                  f"{on_goals} of {len(position.crates)} crates on goals")

    def do_moves(self):
        history = self.game.position.history
        self.emit(f"{len(history)} moves: {encode_moves(history)}" if history else "0 moves")

    def do_reach(self):
        position, level = self.game.position, self.game.level
        cells = set(level.reachable(position.man, position.crates)) - {position.man}
        self.out.extend(level.rows(lambda c: "+" if c in cells else position.symbol(c)))
        self.emit(f"{len(cells)} cells")

    def do_trail(self):
        level = self.game.level
        cell = level.man
        entered = {cell: 1}
        for letter in self.game.position.history:
            cell += level.steps[LETTERS.index(letter.lower())]
            entered[cell] = entered.get(cell, 0) + 1
        self.out.extend(level.rows(
            lambda c: str(min(entered[c], 9)) if c in entered else level.floor_symbol(c)))

    def dead_cells(self):
        level = self.game.level
        live = level.live_cells()
        return {c for c, wall in enumerate(level.wall) if not wall and c not in live}

    def do_dead(self):
        level = self.game.level
        dead = self.dead_cells()
        self.out.extend(level.rows(lambda c: "x" if c in dead else level.floor_symbol(c)))
        self.emit(f"{len(dead)} dead cells")

    def do_check(self):
        position, level = self.game.position, self.game.level
        crates = position.crates
        lines = []
        for crate in sorted(crates & self.dead_cells()):
            row, column = level.coordinates(crate)
            lines.append(f"crate at {row} {column} is on a dead cell")
        for row in range(1, level.height):
            for column in range(1, level.width):
                top = level.cell(row, column)
                square = (top, top + 1, top + level.stride, top + level.stride + 1)
                if (all(level.wall[c] or c in crates for c in square)
                        and any(c in crates and c not in level.goals for c in square)):
                    lines.append(f"block at {row} {column}")
        self.out.extend(lines or ["no trouble"])

    def do_bound(self):
        total = self.game.level.bound(self.game.position.crates)
        self.emit("cannot be solved" if total is None else f"at least {total} pushes")

    def do_solve(self, limit):
        position, level = self.game.position, self.game.level
        if position.solved():
            self.emit("solved already")
            return
        pushes = None
        if position.crates <= level.live_cells():
            pushes = Solver(level, position.man, position.crates).solve(limit)
        if pushes is None:
            self.emit(f"no solution with {limit} pushes")
            return
        moves = level.moves_for_pushes(position.man, position.crates, pushes)
        self.emit(f"{len(pushes)} pushes, {len(moves)} moves: {encode_moves(moves)}")


def main():
    lines = [line.strip(" \r") for line in sys.stdin.read().split("\n")]
    out = []
    interpreter = Interpreter(out)
    index = 0
    while index < len(lines):
        fields = lines[index].split()
        number = index + 1
        index += 1
        if not fields or fields[0].startswith("#"):
            continue
        if fields[0] == "level":
            rows, ended = [], False
            while index < len(lines):
                text = lines[index]
                index += 1
                if text == "end":
                    ended = True
                    break
                if text and not text.startswith("#"):
                    rows.append((index, text))
            interpreter.define_level(number, fields[1:], rows, ended)
            continue
        try:
            interpreter.execute(fields[0], fields[1:])
        except CommandError as error:
            out.append(f"line {number}: {error}")
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
