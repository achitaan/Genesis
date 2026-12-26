"""Fold a sheet of paper, punch and cut it, and unfold it again."""

import re
import sys
from typing import NamedTuple

FRONT, BACK = "front", "back"
MAX_FOLD = 99

# Directions on the table and on the sheet, as (rows down, columns right).
SIDES = {"left": (0, -1), "right": (0, 1), "up": (-1, 0), "down": (1, 0)}


class CommandError(Exception):
    """A command that fails; the text is the message to print."""


def opposite(face):
    return BACK if face == FRONT else FRONT


def show_pair(pair):
    return f"{pair[0]},{pair[1]}"


class Layer(NamedTuple):
    """A cell as it lies on the table.

    down and right are the directions on the table in which the next row and
    the next column of the sheet lie, seen from this cell.
    """
    cell: tuple
    face: str           # the face that is up
    down: tuple
    right: tuple

    def moved(self, turn, turned_over):
        """This layer after the directions are changed by the function turn."""
        face = opposite(self.face) if turned_over else self.face
        return Layer(self.cell, face, turn(self.down), turn(self.right))

    def neighbour_at(self, side):
        """The cell that is joined, if any is, at this side on the table."""
        row, column = self.cell
        reverse = (-side[0], -side[1])
        if self.down == side:
            return row + 1, column
        if self.down == reverse:
            return row - 1, column
        if self.right == side:
            return row, column + 1
        return row, column - 1


def mirror_columns(place):
    return place[0], -place[1]


def mirror_rows(place):
    return -place[0], place[1]


def quarter_clockwise(place):
    return place[1], -place[0]


def quarter_back(place):
    return -place[1], place[0]


class Outline(NamedTuple):
    top: int
    left: int
    bottom: int
    right: int

    @property
    def height(self):
        return self.bottom - self.top + 1

    @property
    def width(self):
        return self.right - self.left + 1

    def rows(self):
        """The places, row by row."""
        for y in range(self.top, self.bottom + 1):
            yield [(y, x) for x in range(self.left, self.right + 1)]


def fold_line(side, count, low, high):
    """For a fold of the count outermost lines low..high at this side.

    Returns the first and the last coordinate of the folded part and the sum
    of the coordinates of two places that lie equally far from the line.
    """
    if side in ("left", "up"):
        return low, low + count - 1, 2 * (low + count) - 1
    return high - count + 1, high, 2 * (high - count) + 1


class Sheet:
    """A sheet with its holes, cuts and ink, and how it lies on the table.

    stacks maps every place with paper to its layers, the uppermost first.
    Places keep their coordinates; only the outline makes them 1,1 and so on.
    """

    def __init__(self, rows, columns):
        self.rows = rows
        self.columns = columns
        self.punched = set()
        self.cuts = set()       # frozensets of two cells
        self.ink = {}           # (cell, face) -> letter
        self.steps = []         # functions that take the steps back
        self.stacks = {
            (r, c): (Layer((r, c), FRONT, SIDES["down"], SIDES["right"]),)
            for r in range(1, rows + 1) for c in range(1, columns + 1)}

    # ---- the sheet

    def exists(self, cell):
        return 1 <= cell[0] <= self.rows and 1 <= cell[1] <= self.columns

    def has_paper(self, cell):
        return self.exists(cell) and cell not in self.punched

    def joined(self, a, b):
        """Whether two neighbours in the sheet are joined."""
        return (self.has_paper(a) and self.has_paper(b)
                and frozenset((a, b)) not in self.cuts)

    def joined_neighbours(self, cell):
        for dy, dx in SIDES.values():
            other = cell[0] + dy, cell[1] + dx
            if self.joined(cell, other):
                yield other

    def check_cells(self, cells):
        for cell in cells:
            if not self.exists(cell):
                raise CommandError(f"no cell {show_pair(cell)}")
        for cell in cells:
            if cell in self.punched:
                raise CommandError(f"{show_pair(cell)} is punched")

    def piece_sizes(self):
        """Numbers of cells of all pieces, the greatest first."""
        seen = set(self.punched)
        sizes = []
        for r in range(1, self.rows + 1):
            for c in range(1, self.columns + 1):
                if (r, c) in seen:
                    continue
                seen.add((r, c))
                size = 0
                todo = [(r, c)]
                while todo:
                    cell = todo.pop()
                    size += 1
                    for other in self.joined_neighbours(cell):
                        if other not in seen:
                            seen.add(other)
                            todo.append(other)
                sizes.append(size)
        return sorted(sizes, reverse=True)

    # ---- the table

    def outline(self):
        ys = [y for y, _ in self.stacks]
        xs = [x for _, x in self.stacks]
        return Outline(min(ys), min(xs), max(ys), max(xs))

    def positions(self):
        """For every cell with paper: its place, layer number and layer."""
        return {layer.cell: (place, number, layer)
                for place, stack in self.stacks.items()
                for number, layer in enumerate(stack, 1)}

    def place_in_outline(self, row, column):
        """The place for a row and column of the outline; it has paper."""
        outline = self.outline()
        if row > outline.height or column > outline.width:
            raise CommandError(f"{row},{column} is outside")
        place = outline.top + row - 1, outline.left + column - 1
        if place not in self.stacks:
            raise CommandError(f"{row},{column} has no paper")
        return place

    # ---- steps

    def transform(self, turn, turned_over):
        """Move everything on the table with the function turn."""
        order = -1 if turned_over else 1
        self.stacks = {
            turn(place): tuple(layer.moved(turn, turned_over)
                               for layer in stack[::order])
            for place, stack in self.stacks.items()}

    def flip(self):
        self.transform(mirror_columns, True)
        self.steps.append(lambda: self.transform(mirror_columns, True))

    def turn(self):
        self.transform(quarter_clockwise, False)
        self.steps.append(lambda: self.transform(quarter_back, False))

    def fold(self, side, count, way, limit=None):
        """Fold; limit is the number of layers that move, None for all."""
        outline = self.outline()
        sideways = side in ("left", "right")
        size = outline.width if sideways else outline.height
        if size <= count:
            raise CommandError(f"cannot fold {count} of {size}")
        low = outline.left if sideways else outline.top
        first, last, total = fold_line(side, count, low, low + size - 1)
        axis = 1 if sideways else 0

        moving, staying = {}, {}
        for place, stack in self.stacks.items():
            if first <= place[axis] <= last:
                split = len(stack) if limit is None else min(limit, len(stack))
                if way == "over":
                    moving[place], staying[place] = stack[:split], stack[split:]
                else:
                    split = len(stack) - split
                    staying[place], moving[place] = stack[:split], stack[split:]
        self.check_tearing(moving, staying)

        turn = mirror_columns if sideways else mirror_rows
        changed = dict(staying)
        for place, group in moving.items():
            target = ((place[0], total - place[1]) if sideways
                      else (total - place[0], place[1]))
            turned = tuple(layer.moved(turn, True) for layer in group[::-1])
            there = self.stacks.get(target, ())
            changed[target] = (turned + there if way == "over"
                               else there + turned)
        before = {place: self.stacks.get(place, ()) for place in changed}
        self.put_stacks(changed)
        self.steps.append(lambda: self.put_stacks(before))

    def check_tearing(self, moving, staying):
        left_behind = {layer.cell for stack in staying.values()
                       for layer in stack}
        if not left_behind:
            return
        for group in moving.values():
            for layer in group:
                if any(other in left_behind
                       for other in self.joined_neighbours(layer.cell)):
                    raise CommandError("the paper would tear")

    def put_stacks(self, stacks):
        """Replace the stacks at these places, without punched cells."""
        for place, stack in stacks.items():
            paper = tuple(layer for layer in stack
                          if layer.cell not in self.punched)
            if paper:
                self.stacks[place] = paper
            else:
                self.stacks.pop(place, None)

    def unfold(self, count):
        for _ in range(count):
            self.steps.pop()()

    # ---- changes of the paper

    def punch(self, place):
        stack = self.stacks.pop(place)
        self.punched.update(layer.cell for layer in stack)
        return len(stack)

    def cut(self, place, side):
        dy, dx = SIDES[side]
        beyond = place[0] + dy, place[1] + dx
        pairs = set()
        for where, direction in ((place, (dy, dx)), (beyond, (-dy, -dx))):
            for layer in self.stacks.get(where, ()):
                other = layer.neighbour_at(direction)
                if self.joined(layer.cell, other):
                    pairs.add(frozenset((layer.cell, other)))
        self.cuts |= pairs
        return len(pairs)

    def press(self):
        printed = {}
        for stack in self.stacks.values():
            for upper, lower in zip(stack, stack[1:]):
                a = upper.cell, opposite(upper.face)
                b = lower.cell, lower.face
                if a in self.ink and b not in self.ink:
                    printed[b] = self.ink[a]
                elif b in self.ink and a not in self.ink:
                    printed[a] = self.ink[b]
        self.ink.update(printed)
        return len(printed)


# ---------------------------------------------------------------- meet

class Lines(NamedTuple):
    """One direction of the table, for folds of all layers.

    Such folds change rows and columns independently of each other, so it is
    enough to know which lines have paper and where the two cells are.
    """
    used: frozenset
    a: int
    b: int

    def folds(self, side):
        """All (K, function that moves a coordinate), the smallest K first."""
        low, high = min(self.used), max(self.used)
        for count in range(1, min(MAX_FOLD, high - low) + 1):
            first, last, total = fold_line(side, count, low, high)
            yield count, (lambda z, first=first, last=last, total=total:
                          total - z if first <= z <= last else z)

    def after(self, move):
        return Lines(frozenset(map(move, self.used)),
                     move(self.a), move(self.b))


def find_meeting(lines, folds):
    """The first way with exactly this many folds, as texts, or None.

    lines are the Lines for the rows and for the columns.
    """
    for side in SIDES:
        axis = 1 if side in ("left", "right") else 0
        this, other = lines[axis], lines[1 - axis]
        if folds == 1 and other.a != other.b:
            continue
        for count, move in this.folds(side):
            if folds == 1:
                if move(this.a) == move(this.b):
                    return [f"{side} {count}"]
                continue
            after = list(lines)
            after[axis] = this.after(move)
            rest = find_meeting(after, folds - 1)
            if rest:
                return [f"{side} {count}"] + rest
    return None


# ---------------------------------------------------------------- fields

def number_field(low, high):
    def parse(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return parse


def word_field(*words):
    return lambda field: field if field in words else None


def letter_field(field):
    return field if re.fullmatch("[A-Z]", field) else None


def unfold_field(field):
    return field if field == "all" else number_field(1, 999)(field)


NUMBER = number_field(1, 99)
SIZE = number_field(1, 30)
LAYERS = number_field(1, 999)
SIDE = word_field(*SIDES)
WAY = word_field("over", "under")
FACE = word_field(FRONT, BACK)

# command: (parsers of the fields, how many fields at the end may be missing)
COMMANDS = {
    "sheet": ([SIZE, SIZE], 0),
    "fold": ([SIDE, NUMBER, WAY, LAYERS], 1),
    "flip": ([], 0),
    "turn": ([], 0),
    "unfold": ([unfold_field], 0),
    "punch": ([NUMBER, NUMBER], 0),
    "cut": ([NUMBER, NUMBER, SIDE], 0),
    "ink": ([NUMBER, NUMBER, letter_field], 0),
    "press": ([], 0),
    "view": ([], 0),
    "thick": ([], 0),
    "layers": ([NUMBER, NUMBER], 0),
    "where": ([NUMBER, NUMBER], 0),
    "show": ([FACE], 0),
    "creases": ([], 0),
    "pieces": ([], 0),
    "meet": ([NUMBER, NUMBER, NUMBER, NUMBER, number_field(1, 2)], 0),
}
NEED_PAPER = {"fold", "flip", "turn", "punch", "cut", "ink", "view", "thick",
              "layers"}


def parse_fields(word, fields):
    if word not in COMMANDS:
        raise CommandError(f"unknown command {word}")
    parsers, optional = COMMANDS[word]
    if not len(parsers) - optional <= len(fields) <= len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for parse, field in zip(parsers, fields):
        value = parse(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    return values


# ---------------------------------------------------------------- commands

class Table:
    """Executes commands; every do_ method returns its output lines."""

    def __init__(self):
        self.sheet = None

    def execute(self, line):
        word, *fields = line.split()
        values = parse_fields(word, fields)
        if word != "sheet":
            if self.sheet is None:
                raise CommandError("no sheet")
            if word in NEED_PAPER and not self.sheet.stacks:
                raise CommandError("no paper left")
        return getattr(self, "do_" + word)(*values) or []

    def do_sheet(self, rows, columns):
        self.sheet = Sheet(rows, columns)

    def do_fold(self, side, count, way, limit=None):
        self.sheet.fold(side, count, way, limit)

    def do_flip(self):
        self.sheet.flip()

    def do_turn(self):
        self.sheet.turn()

    def do_unfold(self, count):
        steps = len(self.sheet.steps)
        if count == "all":
            count = steps
        if count > steps:
            raise CommandError(f"only {steps} steps to take back")
        self.sheet.unfold(count)

    def do_punch(self, row, column):
        place = self.sheet.place_in_outline(row, column)
        return [f"{self.sheet.punch(place)} layers punched"]

    def do_cut(self, row, column, side):
        place = self.sheet.place_in_outline(row, column)
        return [f"{self.sheet.cut(place, side)} edges cut"]

    def do_ink(self, row, column, letter):
        top = self.sheet.stacks[self.sheet.place_in_outline(row, column)][0]
        self.sheet.ink[top.cell, top.face] = letter

    def do_press(self):
        return [f"{self.sheet.press()} prints"]

    def do_view(self):
        return ["".join(map(self.view_place, row))
                for row in self.sheet.outline().rows()]

    def view_place(self, place):
        if place not in self.sheet.stacks:
            return "-"
        top = self.sheet.stacks[place][0]
        plain = "." if top.face == FRONT else ":"
        return self.sheet.ink.get((top.cell, top.face), plain)

    def do_thick(self):
        stacks = self.sheet.stacks
        width = len(str(max(map(len, stacks.values()))))
        return [" ".join(str(len(stacks.get(place, ()))).rjust(width)
                         for place in row)
                for row in self.sheet.outline().rows()]

    def do_layers(self, row, column):
        stack = self.sheet.stacks[self.sheet.place_in_outline(row, column)]
        cells = ", ".join(f"{show_pair(layer.cell)} {layer.face}"
                          for layer in stack)
        return [f"{len(stack)} layers: {cells}"]

    def do_where(self, row, column):
        cell = row, column
        self.sheet.check_cells([cell])
        (y, x), number, layer = self.sheet.positions()[cell]
        outline = self.sheet.outline()
        place = y - outline.top + 1, x - outline.left + 1
        return [f"{show_pair(cell)} lies at {show_pair(place)}, "
                f"layer {number}, {layer.face} up"]

    def do_show(self, face):
        sheet = self.sheet
        columns = range(1, sheet.columns + 1)
        if face == BACK:
            columns = columns[::-1]
        return ["".join("o" if (r, c) in sheet.punched
                        else sheet.ink.get(((r, c), face), ".")
                        for c in columns)
                for r in range(1, sheet.rows + 1)]

    def do_creases(self):
        sheet = self.sheet
        positions = sheet.positions()
        lines = []
        for r in range(1, sheet.rows + 1):
            cells = [(r, c) for c in range(1, sheet.columns + 1)]
            text = ""
            below = []
            for r, c in cells:
                if c > 1:
                    text += self.crease((r, c - 1), (r, c), positions)
                text += "o" if (r, c) in sheet.punched else "#"
                below.append(self.crease((r, c), (r + 1, c), positions)
                             if r < sheet.rows else "")
            lines.append(text)
            if r < sheet.rows:
                lines.append("+".join(below))
        return lines

    def crease(self, a, b, positions):
        """The sign between two neighbours in the sheet."""
        if a in self.sheet.punched or b in self.sheet.punched:
            return "."
        if not self.sheet.joined(a, b):
            return "x"
        place_a, number_a, layer_a = positions[a]
        place_b, number_b, layer_b = positions[b]
        if place_a != place_b:
            return "."
        upper = layer_a if number_a < number_b else layer_b
        return "M" if upper.face == FRONT else "V"

    def do_pieces(self):
        sizes = self.sheet.piece_sizes()
        if not sizes:
            return ["0 pieces"]
        return [f"{len(sizes)} pieces: {' '.join(map(str, sizes))}"]

    def do_meet(self, row_a, column_a, row_b, column_b, limit):
        a, b = (row_a, column_a), (row_b, column_b)
        self.sheet.check_cells([a, b])
        positions = self.sheet.positions()
        place_a, place_b = positions[a][0], positions[b][0]
        if place_a == place_b:
            return ["already together"]
        lines = [Lines(frozenset(place[axis] for place in self.sheet.stacks),
                       place_a[axis], place_b[axis]) for axis in (0, 1)]
        for folds in range(1, limit + 1):
            way = find_meeting(lines, folds)
            if way:
                return ["meet: " + ", ".join(way)]
        return [f"cannot meet in {limit} folds"]


def main():
    table = Table()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = table.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
