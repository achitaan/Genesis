#!/usr/bin/env python3
"""folds: fold a sheet of paper, punch and cut it, and unfold it again.

Every cell of the sheet has a Lie: its place on the table (row, col), its
height z among the layers there, and the table directions (x right, y down)
of the sheet's "right" and "down" vectors.
"""
import re
import sys
from collections import namedtuple

Lie = namedtuple("Lie", "row col z rx ry dx dy")

SIDES = ("left", "right", "up", "down")
SIDE_STEP = {"left": (0, -1), "right": (0, 1), "up": (-1, 0), "down": (1, 0)}


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


def front_up(lie):
    return lie.rx * lie.dy - lie.ry * lie.dx > 0


def mirror_x(lie, col, z):
    return Lie(lie.row, col, z, -lie.rx, lie.ry, -lie.dx, lie.dy)


def mirror_y(lie, row, z):
    return Lie(row, lie.col, z, lie.rx, -lie.ry, lie.dx, -lie.dy)


def bounds(places):
    rows = [p[0] for p in places]
    cols = [p[1] for p in places]
    return min(rows), max(rows), min(cols), max(cols)


def fold_line(box, side, k):
    """The first row/column after the fold line and a test for the part.

    box is (top, bottom, left, right) of the outline.
    """
    top, bottom, left, right = box
    horizontal = side in ("left", "right")
    low, high = (left, right) if horizontal else (top, bottom)
    size = high - low + 1
    if size <= k:
        raise CommandError("cannot fold %d of %d" % (k, size))
    axis = 1 if horizontal else 0
    if side in ("left", "up"):
        line = low + k
        return line, lambda place: place[axis] < line
    line = high - k + 1
    return line, lambda place: place[axis] >= line


def reflect_place(place, side, line):
    row, col = place
    if side in ("left", "right"):
        return row, 2 * line - 1 - col
    return 2 * line - 1 - row, col


class Sheet:
    def __init__(self, rows, cols):
        self.rows = rows
        self.cols = cols
        self.lies = {(r, c): Lie(r, c, 0, 1, 0, 0, 1)
                     for r in range(1, rows + 1) for c in range(1, cols + 1)}
        self.punched = set()
        self.cuts = set()           # frozensets of two cells
        self.letters = {}           # (cell, is_front) -> letter
        self.history = []           # earlier copies of self.lies

    # ----- queries

    def cells(self):
        return [cell for cell in self.lies if cell not in self.punched]

    def place(self, cell):
        lie = self.lies[cell]
        return lie.row, lie.col

    def stacks(self):
        """place -> cells there, uppermost first."""
        stacks = {}
        for cell in self.cells():
            stacks.setdefault(self.place(cell), []).append(cell)
        for stack in stacks.values():
            stack.sort(key=lambda c: -self.lies[c].z)
        return stacks

    def neighbours(self):
        """All neighbouring pairs of the sheet, and whether horizontal."""
        for r in range(1, self.rows + 1):
            for c in range(1, self.cols + 1):
                if c < self.cols:
                    yield (r, c), (r, c + 1), True
                if r < self.rows:
                    yield (r, c), (r + 1, c), False

    def joined(self):
        for a, b, horizontal in self.neighbours():
            if (a not in self.punched and b not in self.punched
                    and frozenset((a, b)) not in self.cuts):
                yield a, b, horizontal

    def require_paper(self):
        if len(self.punched) == len(self.lies):
            raise CommandError("no paper left")

    def outline(self):
        return bounds([self.place(c) for c in self.cells()])

    def stack_at(self, r, c):
        """The absolute place and layers of outline place r,c."""
        top, bottom, left, right = self.outline()
        row, col = top + r - 1, left + c - 1
        if row > bottom or col > right:
            raise CommandError("%d,%d is outside" % (r, c))
        stack = self.stacks().get((row, col))
        if not stack:
            raise CommandError("%d,%d has no paper" % (r, c))
        return (row, col), stack

    def up_letter(self, cell):
        return self.letters.get((cell, front_up(self.lies[cell])))

    # ----- steps

    def fold(self, side, k, over, count):
        stacks = self.stacks()
        line, in_part = fold_line(bounds(stacks), side, k)
        moving = {}
        for place, stack in stacks.items():
            if in_part(place):
                if count is None:
                    moving[place] = stack
                else:
                    moving[place] = stack[:count] if over else stack[-count:]
        moved = {c for stack in moving.values() for c in stack}
        for a, b, _ in self.joined():
            if ((a in moved) != (b in moved)
                    and in_part(self.place(a)) and in_part(self.place(b))):
                raise CommandError("the paper would tear")
        self.history.append(dict(self.lies))
        mirror = mirror_x if side in ("left", "right") else mirror_y
        for place, stack in moving.items():
            target = reflect_place(place, side, line)
            there = [self.lies[c].z for c in stacks.get(target, [])]
            if over:
                base = max(there, default=0) + 1
            else:
                base = min(there, default=0) - len(stack)
            coordinate = target[1] if side in ("left", "right") else target[0]
            # Order reverses: the former uppermost gets the lowest height.
            for index, cell in enumerate(stack):
                self.lies[cell] = mirror(self.lies[cell], coordinate,
                                         base + index)

    def flip(self):
        self.history.append(dict(self.lies))
        for cell, lie in self.lies.items():
            self.lies[cell] = mirror_x(lie, -lie.col, -lie.z)

    def turn(self):
        self.history.append(dict(self.lies))
        for cell, lie in self.lies.items():
            self.lies[cell] = Lie(lie.col, -lie.row, lie.z,
                                  -lie.ry, lie.rx, -lie.dy, lie.dx)

    def unfold(self, count):
        if count is None:
            count = len(self.history)
        elif count > len(self.history):
            raise CommandError("only %d steps to take back"
                               % len(self.history))
        if count:
            self.lies = self.history[-count]
            del self.history[-count:]

    # ----- changing the paper

    def punch(self, r, c):
        _, stack = self.stack_at(r, c)
        self.punched.update(stack)
        return len(stack)

    def cut(self, r, c, side):
        place, _ = self.stack_at(r, c)
        step = SIDE_STEP[side]
        edge = {place, (place[0] + step[0], place[1] + step[1])}
        found = []
        for a, b, horizontal in self.joined():
            lie = self.lies[a]
            x, y = (lie.rx, lie.ry) if horizontal else (lie.dx, lie.dy)
            if {(lie.row, lie.col), (lie.row + y, lie.col + x)} == edge:
                found.append(frozenset((a, b)))
        self.cuts.update(found)
        return len(found)

    def ink(self, r, c, letter):
        _, stack = self.stack_at(r, c)
        top = stack[0]
        self.letters[top, front_up(self.lies[top])] = letter

    def press(self):
        new = {}
        for stack in self.stacks().values():
            for upper, lower in zip(stack, stack[1:]):
                faces = ((upper, not front_up(self.lies[upper])),
                         (lower, front_up(self.lies[lower])))
                for source, target in (faces, faces[::-1]):
                    if source in self.letters and target not in self.letters:
                        new[target] = self.letters[source]
        self.letters.update(new)
        return len(new)

    # ----- pictures

    def grid(self, render):
        """Rows of render(stack) over all places of the outline."""
        top, bottom, left, right = self.outline()
        stacks = self.stacks()
        return [[render(stacks.get((r, c), []))
                 for c in range(left, right + 1)]
                for r in range(top, bottom + 1)]

    def view(self):
        def char(stack):
            if not stack:
                return "-"
            cell = stack[0]
            return (self.up_letter(cell)
                    or ("." if front_up(self.lies[cell]) else ":"))
        return ["".join(row) for row in self.grid(char)]

    def thick(self):
        rows = self.grid(len)
        width = len(str(max(max(row) for row in rows)))
        return [" ".join(str(n).rjust(width) for n in row) for row in rows]

    def show(self, front):
        lines = []
        for r in range(1, self.rows + 1):
            cols = range(1, self.cols + 1)
            lines.append("".join(
                "o" if (r, c) in self.punched
                else self.letters.get(((r, c), front), ".")
                for c in (cols if front else reversed(cols))))
        return lines

    def edge_mark(self, a, b):
        if a in self.punched or b in self.punched:
            return "."
        if frozenset((a, b)) in self.cuts:
            return "x"
        if self.place(a) != self.place(b):
            return "."
        upper = a if self.lies[a].z > self.lies[b].z else b
        return "M" if front_up(self.lies[upper]) else "V"

    def creases(self):
        grid = [["+"] * (2 * self.cols - 1) for _ in range(2 * self.rows - 1)]
        for r, c in self.lies:
            grid[2 * r - 2][2 * c - 2] = "o" if (r, c) in self.punched else "#"
        for a, b, _ in self.neighbours():
            grid[a[0] + b[0] - 2][a[1] + b[1] - 2] = self.edge_mark(a, b)
        return ["".join(row) for row in grid]

    def pieces(self):
        parent = {cell: cell for cell in self.cells()}

        def root(cell):
            while parent[cell] != cell:
                parent[cell] = parent[parent[cell]]
                cell = parent[cell]
            return cell

        for a, b, _ in self.joined():
            parent[root(a)] = root(b)
        sizes = {}
        for cell in parent:
            sizes[root(cell)] = sizes.get(root(cell), 0) + 1
        return sorted(sizes.values(), reverse=True)

    # ----- meet

    def meet(self, first, second, folds):
        for cell in (first, second):
            if cell not in self.lies:
                raise CommandError("no cell %d,%d" % cell)
        for cell in (first, second):
            if cell in self.punched:
                raise CommandError("%d,%d is punched" % cell)
        a, b = self.place(first), self.place(second)
        if a == b:
            return "already together"
        start = ({self.place(c) for c in self.cells()}, a, b)
        for depth in range(1, folds + 1):
            way = search_meet(start, depth)
            if way:
                return "meet: " + ", ".join("%s %d" % step for step in way)
        return "cannot meet in %d folds" % folds


def possible_folds(places):
    """All folds of all layers, in the order of preference."""
    box = bounds(places)
    top, bottom, left, right = box
    for side in SIDES:
        size = (right - left if side in ("left", "right") else bottom - top) + 1
        for k in range(1, size):
            line, in_part = fold_line(box, side, k)
            yield (side, k), line, in_part


def search_meet(state, depth):
    """The first sequence of exactly depth folds that joins the places."""
    places, a, b = state
    for step, line, in_part in possible_folds(places):
        def move(place, side=step[0]):
            return reflect_place(place, side, line) if in_part(place) else place
        new_a, new_b = move(a), move(b)
        if depth == 1:
            if new_a == new_b:
                return [step]
        else:
            rest = search_meet(({move(p) for p in places}, new_a, new_b),
                               depth - 1)
            if rest:
                return [step] + rest
    return None


# --------------------------------------------------------------- commands

def number_in(low, high):
    def parse(field):
        if re.fullmatch(r"[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return parse


def one_of(*words):
    def parse(field):
        return field if field in words else None
    return parse


def letter(field):
    return field if re.fullmatch(r"[A-Z]", field) else None


def unfold_count(field):
    return "all" if field == "all" else number_in(1, 999)(field)


NUM = number_in(1, 99)
SHEET_NUM = number_in(1, 30)
SIDE = one_of(*SIDES)

# command -> (field parsers, number of optional fields at the end)
SYNTAX = {
    "sheet": ([SHEET_NUM, SHEET_NUM], 0),
    "fold": ([SIDE, NUM, one_of("over", "under"), number_in(1, 999)], 1),
    "flip": ([], 0),
    "turn": ([], 0),
    "unfold": ([unfold_count], 0),
    "punch": ([NUM, NUM], 0),
    "cut": ([NUM, NUM, SIDE], 0),
    "ink": ([NUM, NUM, letter], 0),
    "press": ([], 0),
    "view": ([], 0),
    "thick": ([], 0),
    "layers": ([NUM, NUM], 0),
    "where": ([NUM, NUM], 0),
    "show": ([one_of("front", "back")], 0),
    "creases": ([], 0),
    "pieces": ([], 0),
    "meet": ([NUM, NUM, NUM, NUM, number_in(1, 2)], 0),
}
NEEDS_PAPER = {"fold", "flip", "turn", "punch", "cut", "ink", "view",
               "thick", "layers"}


def parse_command(line):
    command, *fields = line.split()
    if command not in SYNTAX:
        raise CommandError("unknown command " + command)
    parsers, optional = SYNTAX[command]
    if not len(parsers) - optional <= len(fields) <= len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for field, parser in zip(fields, parsers):
        value = parser(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return command, values


def run_command(sheet, command, args):
    """Run a command on the sheet and return the lines of output."""
    if command == "fold":
        side, k, way = args[:3]
        sheet.fold(side, k, way == "over", args[3] if len(args) > 3 else None)
    elif command in ("flip", "turn"):
        getattr(sheet, command)()
    elif command == "unfold":
        sheet.unfold(None if args[0] == "all" else args[0])
    elif command == "punch":
        return ["%d layers punched" % sheet.punch(*args)]
    elif command == "cut":
        return ["%d edges cut" % sheet.cut(*args)]
    elif command == "ink":
        sheet.ink(*args)
    elif command == "press":
        return ["%d prints" % sheet.press()]
    elif command in ("view", "thick", "creases"):
        return getattr(sheet, command)()
    elif command == "layers":
        _, stack = sheet.stack_at(*args)
        parts = ["%d,%d %s" % (cell + (
            "front" if front_up(sheet.lies[cell]) else "back",))
            for cell in stack]
        return ["%d layers: %s" % (len(stack), ", ".join(parts))]
    elif command == "where":
        return [where(sheet, tuple(args))]
    elif command == "show":
        return sheet.show(args[0] == "front")
    elif command == "pieces":
        sizes = sheet.pieces()
        if not sizes:
            return ["0 pieces"]
        return ["%d pieces: %s" % (len(sizes), " ".join(map(str, sizes)))]
    elif command == "meet":
        return [sheet.meet(tuple(args[:2]), tuple(args[2:4]), args[4])]
    return []


def where(sheet, cell):
    if cell not in sheet.lies:
        raise CommandError("no cell %d,%d" % cell)
    if cell in sheet.punched:
        raise CommandError("%d,%d is punched" % cell)
    top, _, left, _ = sheet.outline()
    row, col = sheet.place(cell)
    layer = sheet.stacks()[row, col].index(cell) + 1
    return "%d,%d lies at %d,%d, layer %d, %s up" % (
        cell + (row - top + 1, col - left + 1, layer,
                "front" if front_up(sheet.lies[cell]) else "back"))


def main():
    sheet = None
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            command, args = parse_command(line)
            if command == "sheet":
                sheet = Sheet(*args)
                continue
            if sheet is None:
                raise CommandError("no sheet")
            if command in NEEDS_PAPER:
                sheet.require_paper()
            for text in run_command(sheet, command, args):
                print(text)
        except CommandError as error:
            print("line %d: %s" % (number, error))


if __name__ == "__main__":
    main()
