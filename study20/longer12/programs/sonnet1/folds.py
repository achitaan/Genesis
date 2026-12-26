#!/usr/bin/env python3
"""Fold a sheet of paper, punch and cut it, and unfold it again.

The table is a dict from a place (row, column) to a tuple of layers, lowest
first.  A layer is (cell, orientation); the orientation (rr, rc, dr, dc) gives
the table directions of the cell's "right" and "down".  Holes, cuts and ink
belong to the sheet and survive unfolding.
"""
import re
import sys

SIDES = ("left", "right", "up", "down")
VECTORS = {"left": (0, -1), "right": (0, 1), "up": (-1, 0), "down": (1, 0)}
FLAT = (0, 1, 1, 0)


class Failure(Exception):
    """An error message to print for the current line."""


def is_front(o):
    rr, rc, dr, dc = o
    return dr * rc - dc * rr > 0


def face_name(o):
    return "front" if is_front(o) else "back"


def mirror_rows(o):
    return (-o[0], o[1], -o[2], o[3])


def mirror_columns(o):
    return (o[0], -o[1], o[2], -o[3])


def quarter_turn(o):
    return (o[1], -o[0], o[3], -o[2])


def bounds(places):
    rows = [p[0] for p in places]
    cols = [p[1] for p in places]
    return min(rows), max(rows), min(cols), max(cols)


class FoldLine:
    """The geometry of folding the K outermost rows or columns at a side."""

    def __init__(self, places, side, k):
        top, bottom, left, right = bounds(places)
        self.axis = 1 if side in ("left", "right") else 0
        low, high = (left, right) if self.axis else (top, bottom)
        self.size = high - low + 1
        if side in ("left", "up"):
            self.first, self.last = low, low + k - 1
            self.total = 2 * (low + k) - 1
        else:
            self.first, self.last = high - k + 1, high
            self.total = 2 * (high - k) + 1

    def folds(self, place):
        return self.first <= place[self.axis] <= self.last

    def reflect(self, place):
        if self.axis:
            return (place[0], self.total - place[1])
        return (self.total - place[0], place[1])


class Sheet:
    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.table = {(r, c): (((r, c), FLAT),)
                      for r in range(1, rows + 1) for c in range(1, cols + 1)}
        self.history = []
        self.holes = set()
        self.cuts = set()
        self.ink = {}

    # ---- paper

    def neighbours(self, cell):
        """Yield (other, step) for the cells joined to cell."""
        r, c = cell
        for dr, dc in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            other = (r + dr, c + dc)
            if (1 <= other[0] <= self.rows and 1 <= other[1] <= self.cols
                    and other not in self.holes and cell not in self.holes
                    and frozenset((cell, other)) not in self.cuts):
                yield other, (dr, dc)

    def positions(self):
        return {cell: (place, level, o)
                for place, stack in self.table.items()
                for level, (cell, o) in enumerate(stack)}

    def need_paper(self):
        if not self.table:
            raise Failure("no paper left")

    def spot(self, r, c):
        """The table place for outline position r,c, which must have paper."""
        top, bottom, left, right = bounds(self.table)
        if r > bottom - top + 1 or c > right - left + 1 or r < 1 or c < 1:
            raise Failure("%d,%d is outside" % (r, c))
        place = (top + r - 1, left + c - 1)
        if place not in self.table:
            raise Failure("%d,%d has no paper" % (r, c))
        return place

    def check_cell(self, cell):
        if not (1 <= cell[0] <= self.rows and 1 <= cell[1] <= self.cols):
            raise Failure("no cell %d,%d" % cell)

    def check_unpunched(self, cell):
        if cell in self.holes:
            raise Failure("%d,%d is punched" % cell)

    # ---- steps

    def fold(self, side, k, way, count):
        self.need_paper()
        line = FoldLine(self.table, side, k)
        if line.size <= k:
            raise Failure("cannot fold %d of %d" % (k, line.size))
        mirror = mirror_columns if line.axis else mirror_rows
        table = dict(self.table)
        moving, staying, packets = set(), set(), []
        for place, stack in self.table.items():
            if not line.folds(place):
                continue
            if count is None or len(stack) <= count:
                moved, kept = stack, ()
            elif way == "over":
                moved, kept = stack[-count:], stack[:-count]
            else:
                moved, kept = stack[:count], stack[count:]
            moving.update(cell for cell, _ in moved)
            staying.update(cell for cell, _ in kept)
            packets.append((line.reflect(place),
                            tuple((cell, mirror(o))
                                  for cell, o in reversed(moved))))
            if kept:
                table[place] = kept
            else:
                del table[place]
        for cell in moving:
            if any(other in staying for other, _ in self.neighbours(cell)):
                raise Failure("the paper would tear")
        for place, packet in packets:
            old = table.get(place, ())
            table[place] = old + packet if way == "over" else packet + old
        self.history.append(self.table)
        self.table = table

    def flip(self):
        self.need_paper()
        self.history.append(self.table)
        self.table = {(r, -c): tuple((cell, mirror_columns(o))
                                     for cell, o in reversed(stack))
                      for (r, c), stack in self.table.items()}

    def turn(self):
        self.need_paper()
        self.history.append(self.table)
        self.table = {(c, -r): tuple((cell, quarter_turn(o))
                                     for cell, o in stack)
                      for (r, c), stack in self.table.items()}

    def unfold(self, count):
        if count is None:
            count = len(self.history)
        if count > len(self.history):
            raise Failure("only %d steps to take back" % len(self.history))
        if not count:
            return
        old = self.history[-count]
        del self.history[-count:]
        self.table = {}
        for place, stack in old.items():
            kept = tuple(x for x in stack if x[0] not in self.holes)
            if kept:
                self.table[place] = kept

    # ---- work on the paper

    def punch(self, r, c):
        self.need_paper()
        stack = self.table.pop(self.spot(r, c))
        self.holes.update(cell for cell, _ in stack)
        return "%d layers punched" % len(stack)

    def cut(self, r, c, side):
        self.need_paper()
        place = self.spot(r, c)
        vector = VECTORS[side]
        beyond = (place[0] + vector[0], place[1] + vector[1])
        edges = set()
        for where, wanted in ((place, vector),
                              (beyond, (-vector[0], -vector[1]))):
            for cell, o in self.table.get(where, ()):
                for other, (dr, dc) in self.neighbours(cell):
                    side_of_edge = (dc * o[0] + dr * o[2], dc * o[1] + dr * o[3])
                    if side_of_edge == wanted:
                        edges.add(frozenset((cell, other)))
        self.cuts |= edges
        return "%d edges cut" % len(edges)

    def write_ink(self, r, c, letter):
        self.need_paper()
        cell, o = self.table[self.spot(r, c)][-1]
        self.ink[cell, is_front(o)] = letter

    def layers(self, r, c):
        self.need_paper()
        stack = self.table[self.spot(r, c)]
        return "%d layers: %s" % (len(stack), ", ".join(
            "%d,%d %s" % (cell + (face_name(o),))
            for cell, o in reversed(stack)))

    def press(self):
        prints = {}
        for stack in self.table.values():
            for (low, low_o), (high, high_o) in zip(stack, stack[1:]):
                a = (low, is_front(low_o))
                b = (high, not is_front(high_o))
                if a in self.ink and b not in self.ink:
                    prints[b] = self.ink[a]
                elif b in self.ink and a not in self.ink:
                    prints[a] = self.ink[b]
        self.ink.update(prints)
        return "%d prints" % len(prints)

    # ---- reports

    def outline(self):
        top, bottom, left, right = bounds(self.table)
        return [[self.table.get((r, c), ()) for c in range(left, right + 1)]
                for r in range(top, bottom + 1)]

    def view(self):
        self.need_paper()

        def char(stack):
            if not stack:
                return "-"
            cell, o = stack[-1]
            blank = "." if is_front(o) else ":"
            return self.ink.get((cell, is_front(o)), blank)

        return ["".join(map(char, row)) for row in self.outline()]

    def thick(self):
        self.need_paper()
        width = len(str(max(map(len, self.table.values()))))
        return [" ".join(str(len(s)).rjust(width) for s in row)
                for row in self.outline()]

    def where(self, cell):
        self.check_cell(cell)
        self.check_unpunched(cell)
        place, level, o = self.positions()[cell]
        top, _, left, _ = bounds(self.table)
        return "%d,%d lies at %d,%d, layer %d, %s up" % (
            cell + (place[0] - top + 1, place[1] - left + 1,
                    len(self.table[place]) - level, face_name(o)))

    def show(self, face):
        front = face == "front"
        cols = range(1, self.cols + 1)
        if not front:
            cols = cols[::-1]
        return ["".join("o" if (r, c) in self.holes
                        else self.ink.get(((r, c), front), ".") for c in cols)
                for r in range(1, self.rows + 1)]

    def creases(self):
        positions = self.positions()

        def edge(a, b):
            if a in self.holes or b in self.holes:
                return "."
            if frozenset((a, b)) in self.cuts:
                return "x"
            place_a, level_a, o_a = positions[a]
            place_b, level_b, o_b = positions[b]
            if place_a != place_b:
                return "."
            lower = o_a if level_a < level_b else o_b
            return "V" if is_front(lower) else "M"

        lines = []
        for r in range(1, self.rows + 1):
            if r > 1:
                lines.append("+".join(edge((r - 1, c), (r, c))
                                      for c in range(1, self.cols + 1)))
            line = ""
            for c in range(1, self.cols + 1):
                if c > 1:
                    line += edge((r, c - 1), (r, c))
                line += "o" if (r, c) in self.holes else "#"
            lines.append(line)
        return lines

    def pieces(self):
        seen, sizes = set(self.holes), []
        for r in range(1, self.rows + 1):
            for c in range(1, self.cols + 1):
                if (r, c) in seen:
                    continue
                seen.add((r, c))
                todo, size = [(r, c)], 0
                while todo:
                    cell = todo.pop()
                    size += 1
                    for other, _ in self.neighbours(cell):
                        if other not in seen:
                            seen.add(other)
                            todo.append(other)
                sizes.append(size)
        if not sizes:
            return "0 pieces"
        sizes.sort(reverse=True)
        return "%d pieces: %s" % (len(sizes), " ".join(map(str, sizes)))

    # ---- meet

    def meet(self, a, b, limit):
        for cell in (a, b):
            self.check_cell(cell)
        for cell in (a, b):
            self.check_unpunched(cell)
        positions = self.positions()
        start = positions[a][0], positions[b][0]
        if start[0] == start[1]:
            return "already together"
        places = set(self.table)
        for depth in range(1, limit + 1):
            found = search_folds(places, start, depth)
            if found:
                return "meet: " + ", ".join("%s %d" % f for f in found)
        return "cannot meet in %d folds" % limit


def search_folds(places, targets, depth):
    """The first list of exactly depth folds that brings the targets together."""
    top, bottom, left, right = bounds(places)
    for side in SIDES:
        size = right - left + 1 if side in ("left", "right") else bottom - top + 1
        for k in range(1, size):
            line = FoldLine(places, side, k)
            moved = tuple(line.reflect(p) if line.folds(p) else p
                          for p in targets)
            if depth == 1:
                if moved[0] == moved[1]:
                    return [(side, k)]
                continue
            after = {line.reflect(p) if line.folds(p) else p for p in places}
            rest = search_folds(after, moved, depth - 1)
            if rest:
                return [(side, k)] + rest
    return None


# ---------------------------------------------------------------- commands

def number(low, high):
    def parse(word):
        if re.fullmatch("[0-9]+", word) and low <= int(word) <= high:
            return int(word)
        raise ValueError
    return parse


def one_of(*choices):
    def parse(word):
        if word in choices:
            return word
        raise ValueError
    return parse


def letter(word):
    if re.fullmatch("[A-Z]", word):
        return word
    raise ValueError


def steps(word):
    return None if word == "all" else number(1, 999)(word)


NUM = number(1, 99)
SIZE = number(1, 30)
SIDE = one_of(*SIDES)

# command: (field parsers, number of optional fields at the end)
COMMANDS = {
    "sheet": ([SIZE, SIZE], 0),
    "fold": ([SIDE, NUM, one_of("over", "under"), number(1, 999)], 1),
    "flip": ([], 0), "turn": ([], 0), "unfold": ([steps], 0),
    "punch": ([NUM, NUM], 0), "cut": ([NUM, NUM, SIDE], 0),
    "ink": ([NUM, NUM, letter], 0), "press": ([], 0), "view": ([], 0),
    "thick": ([], 0), "layers": ([NUM, NUM], 0), "where": ([NUM, NUM], 0),
    "show": ([one_of("front", "back")], 0), "creases": ([], 0),
    "pieces": ([], 0), "meet": ([NUM, NUM, NUM, NUM, number(1, 2)], 0),
}


def parse_command(words):
    command, fields = words[0], words[1:]
    if command not in COMMANDS:
        raise Failure("unknown command " + command)
    parsers, optional = COMMANDS[command]
    if not len(parsers) - optional <= len(fields) <= len(parsers):
        raise Failure("wrong number of fields")
    values = []
    for parser, field in zip(parsers, fields):
        try:
            values.append(parser(field))
        except ValueError:
            raise Failure("bad field " + field)
    return command, values


def execute(sheet, command, args):
    """Run a command on the sheet and return its output lines."""
    if command == "fold":
        sheet.fold(*args, *([None] if len(args) == 3 else []))
        return []
    if command == "ink":
        sheet.write_ink(*args)
        return []
    if command in ("flip", "turn", "unfold"):
        getattr(sheet, command)(*args)
        return []
    if command == "where":
        return [sheet.where(tuple(args))]
    if command == "meet":
        return [sheet.meet((args[0], args[1]), (args[2], args[3]), args[4])]
    result = getattr(sheet, command)(*args)
    return [result] if isinstance(result, str) else result


def main():
    sheet = None
    for line_number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.rstrip("\r").split()
        if not words or words[0].startswith("#"):
            continue
        try:
            command, args = parse_command(words)
            if command == "sheet":
                sheet = Sheet(*args)
                continue
            if sheet is None:
                raise Failure("no sheet")
            for out in execute(sheet, command, args):
                print(out)
        except Failure as error:
            print("line %d: %s" % (line_number, error))


if __name__ == "__main__":
    main()
