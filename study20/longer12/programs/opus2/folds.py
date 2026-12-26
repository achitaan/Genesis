"""Fold a sheet of paper, punch, cut and ink it, and unfold it again.

Commands are read from stdin, one per line; results go to stdout.

Cells, places and directions are pairs (row, column).  Cells are counted
from 1; places are positions on an endless table, and only in input and
output are they counted from the corner of the outline.
"""

import re
import sys
from typing import NamedTuple

MAX_SHEET = 30
MAX_PLACE = 99
MAX_COUNT = 999

SIDES = {"left": (0, -1), "right": (0, 1), "up": (-1, 0), "down": (1, 0)}
FRONT, BACK = "front", "back"
RIGHT, DOWN = (0, 1), (1, 0)


class CommandError(Exception):
    """A mistake in one input line; the text is the message to print."""


def add(a, b):
    return a[0] + b[0], a[1] + b[1]


def pair_text(pair):
    return f"{pair[0]},{pair[1]}"


# ---------------------------------------------------------------- layout

class Layer(NamedTuple):
    """One cell as it lies on the table.

    right and down are the directions on the table into which the cell's own
    right and lower edge point (seen in its first position).
    """
    cell: tuple
    face: str
    right: tuple
    down: tuple

    def turned_over(self, axis):
        """The layer mirrored along an axis: 0 for rows, 1 for columns."""
        def mirror(direction):
            row, column = direction
            return (-row, column) if axis == 0 else (row, -column)
        return Layer(self.cell, BACK if self.face == FRONT else FRONT,
                     mirror(self.right), mirror(self.down))

    def rotated(self):
        return Layer(self.cell, self.face,
                     rotate(self.right), rotate(self.down))


def rotate(vector):
    """Turn a place or a direction clockwise by a quarter."""
    row, column = vector
    return column, -row


class Outline(NamedTuple):
    """The smallest rectangle around some places; the ends are included."""
    top: int
    left: int
    bottom: int
    right: int

    @classmethod
    def around(cls, places):
        rows = [row for row, _ in places]
        columns = [column for _, column in places]
        return cls(min(rows), min(columns), max(rows), max(columns))

    def size(self, axis):
        if axis == 0:
            return self.bottom - self.top + 1
        return self.right - self.left + 1

    def rows(self):
        """The places, row by row."""
        for row in range(self.top, self.bottom + 1):
            yield [(row, column)
                   for column in range(self.left, self.right + 1)]


class FoldLine:
    """The line at which the `count` outermost rows or columns are folded."""

    def __init__(self, outline, side, count):
        direction = SIDES[side]
        self.axis = 0 if direction[0] else 1
        self.before = sum(direction) < 0    # the part is left of or above it
        if self.before:
            self.edge = outline[self.axis] + count - 1
            self.mirror_sum = 2 * self.edge + 1
        else:
            self.edge = outline[self.axis + 2] - count + 1
            self.mirror_sum = 2 * self.edge - 1

    def folds(self, place):
        """Whether the place is in the part that is folded."""
        position = place[self.axis]
        return position <= self.edge if self.before else position >= self.edge

    def mirror(self, place):
        row, column = place
        if self.axis == 0:
            return self.mirror_sum - row, column
        return row, self.mirror_sum - column

    def moved(self, place):
        """Where a place comes to when everything there is folded."""
        return self.mirror(place) if self.folds(place) else place


class Layout:
    """How the cells lie on the table.  Layouts are never changed.

    stacks maps each place that has paper to its layers, uppermost first.
    """

    def __init__(self, stacks):
        self.stacks = stacks
        self.positions = {layer.cell: (place, index)
                          for place, stack in stacks.items()
                          for index, layer in enumerate(stack)}

    @classmethod
    def flat(cls, rows, columns):
        return cls({(row, column): (Layer((row, column), FRONT, RIGHT, DOWN),)
                    for row in range(1, rows + 1)
                    for column in range(1, columns + 1)})

    def outline(self):
        return Outline.around(self.stacks)

    def place_of(self, cell):
        return self.positions[cell][0]

    def layer_of(self, cell):
        place, index = self.positions[cell]
        return self.stacks[place][index]

    def without(self, cells):
        stacks = {}
        for place, stack in self.stacks.items():
            rest = tuple(layer for layer in stack if layer.cell not in cells)
            if rest:
                stacks[place] = rest
        return Layout(stacks)

    def flipped(self):
        return Layout({(row, -column): tuple(layer.turned_over(1)
                                             for layer in reversed(stack))
                       for (row, column), stack in self.stacks.items()})

    def turned(self):
        return Layout({rotate(place): tuple(layer.rotated() for layer in stack)
                       for place, stack in self.stacks.items()})

    def folded(self, line, way, limit):
        """Fold at a line; return the new layout and the cells that moved."""
        staying = {}
        moving = {}
        for place, stack in self.stacks.items():
            if not line.folds(place):
                staying[place] = stack
                continue
            count = len(stack) if limit is None else min(limit, len(stack))
            if way == "over":
                part, rest = stack[:count], stack[count:]
            else:
                split = len(stack) - count
                rest, part = stack[:split], stack[split:]
            moving[line.mirror(place)] = tuple(
                layer.turned_over(line.axis) for layer in reversed(part))
            if rest:
                staying[place] = rest
        for place, part in moving.items():
            there = staying.get(place, ())
            staying[place] = part + there if way == "over" else there + part
        moved = {layer.cell for part in moving.values() for layer in part}
        return Layout(staying), moved


# ---------------------------------------------------------------- sheet

class Sheet:
    """A sheet of paper with its holes, cuts and ink, and how it lies."""

    def __init__(self, rows, columns):
        self.rows = rows
        self.columns = columns
        self.layout = Layout.flat(rows, columns)
        self.earlier = []       # the layouts before the steps done
        self.punched = set()    # cells
        self.cuts = set()       # pairs (cell, next cell to the right or below)
        self.letters = {}       # (cell, face): letter

    # -- cells and their connections

    def has_cell(self, cell):
        return 1 <= cell[0] <= self.rows and 1 <= cell[1] <= self.columns

    def cells(self):
        for row in range(1, self.rows + 1):
            for column in range(1, self.columns + 1):
                yield row, column

    def is_joined(self, cell, other):
        """Whether two neighbours, the left or upper one first, are joined."""
        return (self.has_cell(cell) and self.has_cell(other)
                and cell not in self.punched and other not in self.punched
                and (cell, other) not in self.cuts)

    def joined_pairs(self):
        """Yield (cell, other, own direction from cell to other)."""
        for cell in self.cells():
            for direction in (RIGHT, DOWN):
                other = add(cell, direction)
                if self.is_joined(cell, other):
                    yield cell, other, direction

    # -- steps

    def do_step(self, layout):
        self.earlier.append(self.layout)
        self.layout = layout

    def fold(self, side, count, way, limit):
        outline = self.layout.outline()
        line = FoldLine(outline, side, count)
        size = outline.size(line.axis)
        if size <= count:
            raise CommandError(f"cannot fold {count} of {size}")
        layout, moved = self.layout.folded(line, way, limit)
        if limit is not None and self.would_tear(line, moved):
            raise CommandError("the paper would tear")
        self.do_step(layout)

    def would_tear(self, line, moved):
        return any((cell in moved) != (other in moved)
                   and line.folds(self.layout.place_of(cell))
                   and line.folds(self.layout.place_of(other))
                   for cell, other, _ in self.joined_pairs())

    def flip(self):
        self.do_step(self.layout.flipped())

    def turn(self):
        self.do_step(self.layout.turned())

    def unfold(self, count):
        """Take back `count` steps, or all if it is None."""
        steps = len(self.earlier)
        if count is None:
            count = steps
        if count > steps:
            raise CommandError(f"only {steps} steps to take back")
        if count:
            self.layout = self.earlier[-count].without(self.punched)
            del self.earlier[-count:]

    # -- changes at one place

    def find_place(self, row, column):
        """The place on the table for a place of the outline, with paper."""
        outline = self.layout.outline()
        if row > outline.size(0) or column > outline.size(1):
            raise CommandError(f"{row},{column} is outside")
        place = outline.top + row - 1, outline.left + column - 1
        if place not in self.layout.stacks:
            raise CommandError(f"{row},{column} has no paper")
        return place

    def punch(self, place):
        cells = {layer.cell for layer in self.layout.stacks[place]}
        self.punched |= cells
        self.layout = self.layout.without(cells)
        return len(cells)

    def cut(self, place, side):
        """Cut along one edge of a place; return the number of pairs."""
        # An edge is named by the sum of the two places beside it.
        wanted = add(place, add(place, SIDES[side]))
        found = []
        for cell, other, direction in self.joined_pairs():
            own_place = self.layout.place_of(cell)
            layer = self.layout.layer_of(cell)
            towards = layer.right if direction == RIGHT else layer.down
            if add(own_place, add(own_place, towards)) == wanted:
                found.append((cell, other))
        self.cuts.update(found)
        return len(found)

    def ink(self, place, letter):
        top = self.layout.stacks[place][0]
        self.letters[top.cell, top.face] = letter

    def press(self):
        """Print wet ink between touching faces; return the number."""
        printed = {}
        for stack in self.layout.stacks.values():
            for upper, lower in zip(stack, stack[1:]):
                hidden = BACK if upper.face == FRONT else FRONT
                faces = (upper.cell, hidden), (lower.cell, lower.face)
                for source, target in (faces, faces[::-1]):
                    if source in self.letters and target not in self.letters:
                        printed[target] = self.letters[source]
        self.letters.update(printed)
        return len(printed)

    # -- pictures and questions

    def view(self):
        def symbol(place):
            stack = self.layout.stacks.get(place)
            if not stack:
                return "-"
            blank = "." if stack[0].face == FRONT else ":"
            return self.letters.get((stack[0].cell, stack[0].face), blank)
        return ["".join(map(symbol, row))
                for row in self.layout.outline().rows()]

    def thick(self):
        stacks = self.layout.stacks
        width = len(str(max(map(len, stacks.values()))))
        return [" ".join(str(len(stacks.get(place, ()))).rjust(width)
                         for place in row)
                for row in self.layout.outline().rows()]

    def show(self, face):
        lines = []
        for row in range(1, self.rows + 1):
            line = "".join("o" if (row, column) in self.punched
                           else self.letters.get(((row, column), face), ".")
                           for column in range(1, self.columns + 1))
            lines.append(line if face == FRONT else line[::-1])
        return lines

    def crease(self, cell, other):
        """The sign for the edge between two neighbours."""
        if cell in self.punched or other in self.punched:
            return "."
        if (cell, other) in self.cuts:
            return "x"
        place, index = self.layout.positions[cell]
        other_place, other_index = self.layout.positions[other]
        if place != other_place:
            return "."
        upper = self.layout.stacks[place][min(index, other_index)]
        return "V" if upper.face == BACK else "M"

    def creases(self):
        lines = []
        columns = range(1, self.columns + 1)
        for row in range(1, self.rows + 1):
            line = ""
            for column in columns:
                cell = row, column
                line += "o" if cell in self.punched else "#"
                if column < self.columns:
                    line += self.crease(cell, add(cell, RIGHT))
            lines.append(line)
            if row < self.rows:
                lines.append("+".join(
                    self.crease((row, column), (row + 1, column))
                    for column in columns))
        return lines

    def piece_sizes(self):
        """The numbers of cells of the pieces, the greatest first."""
        neighbours = {cell: [] for cell in self.cells()
                      if cell not in self.punched}
        for cell, other, _ in self.joined_pairs():
            neighbours[cell].append(other)
            neighbours[other].append(cell)
        sizes = []
        seen = set()
        for first in neighbours:
            if first in seen:
                continue
            seen.add(first)
            piece = [first]
            for cell in piece:      # grows while it is read
                for other in neighbours[cell]:
                    if other not in seen:
                        seen.add(other)
                        piece.append(other)
            sizes.append(len(piece))
        return sorted(sizes, reverse=True)

    def check_cells(self, cells):
        for cell in cells:
            if not self.has_cell(cell):
                raise CommandError(f"no cell {pair_text(cell)}")
        for cell in cells:
            if cell in self.punched:
                raise CommandError(f"{pair_text(cell)} is punched")

    def meet(self, cell, other, limit):
        """The first shortest list of folds (side, count) that brings two
        cells together, or None if more than `limit` are needed."""
        ends = self.layout.place_of(cell), self.layout.place_of(other)
        if ends[0] == ends[1]:
            return []
        # Only the places with paper matter here, not the layers.
        ways = [([], set(self.layout.stacks), ends)]
        for step in range(1, limit + 1):
            longer = []
            for folds, places, (one, two) in ways:
                outline = Outline.around(places)
                for fold, line in possible_folds(outline):
                    new_ends = line.moved(one), line.moved(two)
                    if new_ends[0] == new_ends[1]:
                        return folds + [fold]
                    if step < limit:
                        longer.append((folds + [fold],
                                       set(map(line.moved, places)), new_ends))
            ways = longer
        return None


def possible_folds(outline):
    """Yield all ((side, count), line) for an outline, in order."""
    for side, direction in SIDES.items():
        size = outline.size(0 if direction[0] else 1)
        for count in range(1, min(size - 1, MAX_PLACE) + 1):
            yield (side, count), FoldLine(outline, side, count)


# ---------------------------------------------------------------- commands

def number_field(low, high):
    def parse(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        raise CommandError(f"bad field {field}")
    return parse


def word_field(*words):
    def parse(field):
        if field in words:
            return field
        raise CommandError(f"bad field {field}")
    return parse


def letter_field(field):
    if re.fullmatch("[A-Z]", field):
        return field
    raise CommandError(f"bad field {field}")


def steps_field(field):
    return None if field == "all" else COUNT(field)


SIZE = number_field(1, MAX_SHEET)
PLACE = number_field(1, MAX_PLACE)
COUNT = number_field(1, MAX_COUNT)
SIDE = word_field(*SIDES)


class Folder:
    """Carries out commands on the sheet that lies on the table."""

    # command: (fields, number of them that may be missing at the end)
    COMMANDS = {
        "sheet": ([SIZE, SIZE], 0),
        "fold": ([SIDE, PLACE, word_field("over", "under"), COUNT], 1),
        "flip": ([], 0),
        "turn": ([], 0),
        "unfold": ([steps_field], 0),
        "punch": ([PLACE, PLACE], 0),
        "cut": ([PLACE, PLACE, SIDE], 0),
        "ink": ([PLACE, PLACE, letter_field], 0),
        "press": ([], 0),
        "view": ([], 0),
        "thick": ([], 0),
        "layers": ([PLACE, PLACE], 0),
        "where": ([PLACE, PLACE], 0),
        "show": ([word_field(FRONT, BACK)], 0),
        "creases": ([], 0),
        "pieces": ([], 0),
        "meet": ([PLACE, PLACE, PLACE, PLACE, number_field(1, 2)], 0),
    }
    NEED_PAPER = {"fold", "flip", "turn", "punch", "cut", "ink", "view",
                  "thick", "layers"}

    def __init__(self):
        self.paper = None

    def run(self, words):
        """Carry out one command and return the lines to print."""
        command, *fields = words
        if command not in self.COMMANDS:
            raise CommandError(f"unknown command {command}")
        parsers, optional = self.COMMANDS[command]
        if not len(parsers) - optional <= len(fields) <= len(parsers):
            raise CommandError("wrong number of fields")
        values = [parse(field) for parse, field in zip(parsers, fields)]
        if command != "sheet":
            if self.paper is None:
                raise CommandError("no sheet")
            if command in self.NEED_PAPER and not self.paper.layout.stacks:
                raise CommandError("no paper left")
        return getattr(self, "do_" + command)(*values) or []

    def do_sheet(self, rows, columns):
        self.paper = Sheet(rows, columns)

    def do_fold(self, side, count, way, limit=None):
        self.paper.fold(side, count, way, limit)

    def do_flip(self):
        self.paper.flip()

    def do_turn(self):
        self.paper.turn()

    def do_unfold(self, count):
        self.paper.unfold(count)

    def do_punch(self, row, column):
        count = self.paper.punch(self.paper.find_place(row, column))
        return [f"{count} layers punched"]

    def do_cut(self, row, column, side):
        count = self.paper.cut(self.paper.find_place(row, column), side)
        return [f"{count} edges cut"]

    def do_ink(self, row, column, letter):
        self.paper.ink(self.paper.find_place(row, column), letter)

    def do_press(self):
        return [f"{self.paper.press()} prints"]

    def do_view(self):
        return self.paper.view()

    def do_thick(self):
        return self.paper.thick()

    def do_layers(self, row, column):
        stack = self.paper.layout.stacks[self.paper.find_place(row, column)]
        layers = ", ".join(f"{pair_text(layer.cell)} {layer.face}"
                           for layer in stack)
        return [f"{len(stack)} layers: {layers}"]

    def do_where(self, row, column):
        cell = row, column
        self.paper.check_cells([cell])
        layout = self.paper.layout
        place, index = layout.positions[cell]
        outline = layout.outline()
        shown = place[0] - outline.top + 1, place[1] - outline.left + 1
        return [f"{pair_text(cell)} lies at {pair_text(shown)}, "
                f"layer {index + 1}, {layout.layer_of(cell).face} up"]

    def do_show(self, face):
        return self.paper.show(face)

    def do_creases(self):
        return self.paper.creases()

    def do_pieces(self):
        sizes = self.paper.piece_sizes()
        if not sizes:
            return ["0 pieces"]
        return [f"{len(sizes)} pieces: " + " ".join(map(str, sizes))]

    def do_meet(self, row, column, other_row, other_column, limit):
        cells = (row, column), (other_row, other_column)
        self.paper.check_cells(cells)
        folds = self.paper.meet(*cells, limit)
        if folds is None:
            return [f"cannot meet in {limit} folds"]
        if not folds:
            return ["already together"]
        return ["meet: " + ", ".join(f"{side} {count}"
                                     for side, count in folds)]


def main():
    folder = Folder()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            output = folder.run(words)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
