"""Grade and solve sudoku puzzles of several shapes and variants.

Input is a series of puzzles. Each starts with a header line
    puzzle SIZE [diagonal] [title...]        SIZE is 4, 6 or 9
followed by SIZE rows; '.' or '0' marks an empty cell and spaces are ignored.
The grade depends on the hardest technique a person would need.
"""

import sys
from functools import reduce
from operator import or_

BOXES = {4: (2, 2), 6: (2, 3), 9: (3, 3)}
GRADES = ["trivial", "easy", "medium", "hard", "fiendish"]
NAMES = "ABCDEFGHI"


class PuzzleError(Exception):
    pass


class Contradiction(Exception):
    pass


def bits(mask):
    while mask:
        low = mask & -mask
        yield low.bit_length()
        mask ^= low


def cell_name(cell, size):
    row, col = divmod(cell, size)
    return f"{NAMES[row]}{col + 1}"


class Layout:
    """The units (rows, columns, boxes, diagonals) of one kind of grid."""

    def __init__(self, size, diagonal):
        self.size = size
        height, width = BOXES[size]
        cells = range(size * size)
        rows = [[r * size + c for c in range(size)] for r in range(size)]
        cols = [list(column) for column in zip(*rows)]
        boxes = [
            [rows[top + r][left + c] for r in range(height) for c in range(width)]
            for top in range(0, size, height)
            for left in range(0, size, width)
        ]
        self.units = rows + cols + boxes
        if diagonal:
            self.units.append([i * (size + 1) for i in range(size)])
            self.units.append([(i + 1) * (size - 1) for i in range(size)])
        self.peers = [
            frozenset(p for unit in self.units if cell in unit for p in unit) - {cell}
            for cell in cells
        ]
        self.full = (1 << size) - 1


class Grid:
    def __init__(self, layout, givens):
        self.layout = layout
        self.values = [0] * len(givens)
        self.options = [layout.full] * len(givens)
        for cell, digit in enumerate(givens):
            if digit:
                if not self.options[cell] & 1 << digit - 1:
                    raise PuzzleError(
                        f"the given {digit} at {cell_name(cell, layout.size)} clashes"
                    )
                self.place(cell, digit)

    def place(self, cell, digit):
        bit = 1 << digit - 1
        self.values[cell] = digit
        self.options[cell] = 0
        for peer in self.layout.peers[cell]:
            self.options[peer] &= ~bit

    def check(self):
        for cell, value in enumerate(self.values):
            if not value and not self.options[cell]:
                raise Contradiction(cell)
        for unit in self.layout.units:
            covered = reduce(
                or_,
                (self.options[c] | (1 << self.values[c] >> 1) for c in unit),
                0,
            )
            if covered != self.layout.full:
                raise Contradiction(unit[0])

    @property
    def solved(self):
        return all(self.values)

    # Each technique returns True if it made progress.

    def naked_single(self):
        for cell, mask in enumerate(self.options):
            if mask and not mask & mask - 1:
                self.place(cell, mask.bit_length())
                return True
        return False

    def hidden_single(self):
        for unit in self.layout.units:
            once = twice = 0
            for cell in unit:
                twice |= once & self.options[cell]
                once |= self.options[cell]
            lonely = once & ~twice
            if lonely:
                digit = next(bits(lonely))
                for cell in unit:
                    if self.options[cell] >> digit - 1 & 1:
                        self.place(cell, digit)
                        return True
        return False

    def locked_candidates(self):
        """If a digit's places in one unit all lie inside a second unit,
        it can be struck from the rest of the second unit."""
        changed = False
        for first in self.layout.units:
            for digit in range(1, self.layout.size + 1):
                bit = 1 << digit - 1
                spots = {c for c in first if self.options[c] & bit}
                if len(spots) < 2:
                    continue
                for second in self.layout.units:
                    if second is first or not spots <= set(second):
                        continue
                    for cell in set(second) - set(first):
                        if self.options[cell] & bit:
                            self.options[cell] &= ~bit
                            changed = True
        return changed

    def naked_pairs(self):
        changed = False
        for unit in self.layout.units:
            seen = {}
            for cell in unit:
                mask = self.options[cell]
                if mask.bit_count() != 2:
                    continue
                if mask not in seen:
                    seen[mask] = cell
                    continue
                for other in unit:
                    if other not in (cell, seen[mask]) and self.options[other] & mask:
                        self.options[other] &= ~mask
                        changed = True
        return changed


TECHNIQUES = [
    ("naked single", 0, Grid.naked_single),
    ("hidden single", 1, Grid.hidden_single),
    ("locked candidates", 2, Grid.locked_candidates),
    ("naked pair", 3, Grid.naked_pairs),
]


def apply_logic(grid):
    """Use the cheapest technique that works, over and over."""
    used = {}
    while not grid.solved:
        grid.check()
        for name, level, technique in TECHNIQUES:
            if technique(grid):
                used[name] = used.get(name, 0) + 1
                break
        else:
            break
    hardest = max((lvl for name, lvl, _ in TECHNIQUES if name in used), default=0)
    return used, hardest


def search(layout, values, limit=2):
    """Return up to `limit` solutions and the number of guesses made."""
    solutions = []
    guesses = 0

    def descend(current):
        nonlocal guesses
        grid = Grid(layout, current)
        try:
            while True:
                grid.check()
                if not (grid.naked_single() or grid.hidden_single()):
                    break
        except Contradiction:
            return
        if grid.solved:
            solutions.append(grid.values)
            return
        cell = min(
            (c for c, v in enumerate(grid.values) if not v),
            key=lambda c: (grid.options[c].bit_count(), c),
        )
        for digit in bits(grid.options[cell]):
            guesses += 1
            trial = grid.values.copy()
            trial[cell] = digit
            descend(trial)
            if len(solutions) >= limit:
                return

    descend(values)
    return solutions, guesses


def draw(values, size):
    height, width = BOXES[size]
    lines = []
    for row in range(size):
        if row and row % height == 0:
            lines.append("-+-".join(["-" * (2 * width - 1)] * (size // width)))
        cells = [str(v or ".") for v in values[row * size:(row + 1) * size]]
        groups = [" ".join(cells[i:i + width]) for i in range(0, size, width)]
        lines.append(" | ".join(groups))
    return "\n".join("    " + line for line in lines)


def parse_row(text, size):
    compact = "".join(text.split()).replace(".", "0")
    if len(compact) != size:
        raise PuzzleError(f"row '{text.strip()}' should have {size} cells")
    if any(ch not in "0123456789"[: size + 1] for ch in compact):
        raise PuzzleError(f"row '{text.strip()}' has a bad character")
    return [int(ch) for ch in compact]


def read_puzzles(lines):
    """Yield (title, layout, givens) or (title, None, error message)."""
    blocks = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        if line.split()[0] == "puzzle":
            blocks.append((line.split()[1:], []))
        elif blocks:
            blocks[-1][1].append(line)
        else:
            yield "preamble", None, f"ignored stray line '{line}'"
    for index, (header, rows) in enumerate(blocks, 1):
        title = f"puzzle {index}"
        try:
            if not header or header[0] not in ("4", "6", "9"):
                raise PuzzleError("size must be 4, 6 or 9")
            size, words = int(header[0]), header[1:]
            diagonal = words[:1] == ["diagonal"]
            if diagonal:
                words = words[1:]
            if words:
                title += f" ({' '.join(words)})"
            if len(rows) != size:
                raise PuzzleError(f"expected {size} rows, found {len(rows)}")
            givens = [digit for row in rows for digit in parse_row(row, size)]
            yield title, Layout(size, diagonal), givens
        except PuzzleError as error:
            yield title, None, str(error)


def grade(layout, givens):
    size = layout.size
    grid = Grid(layout, givens)
    clues = sum(map(bool, givens))
    solutions, guesses = search(layout, givens)
    if not solutions:
        return [f"  {clues} clues: no solution"]
    if len(solutions) > 1:
        differ = [
            cell_name(i, size)
            for i, (a, b) in enumerate(zip(*solutions))
            if a != b
        ]
        return [
            f"  {clues} clues: more than one solution",
            f"  they differ at {', '.join(differ[:6])}"
            + (f" and {len(differ) - 6} more" if len(differ) > 6 else ""),
        ]
    used, hardest = apply_logic(grid)
    if not grid.solved:
        hardest = 4
    report = [f"  {clues} clues, grade: {GRADES[hardest]}"]
    steps = ", ".join(f"{name} x{count}" for name, count in used.items())
    report.append(f"  logic: {steps or 'nothing to do'}")
    if not grid.solved:
        left = grid.values.count(0)
        report.append(f"  logic stalls with {left} cells left; {guesses} guess(es)")
    report.append(draw(solutions[0], size))
    return report


def main():
    total = bad = 0
    for title, layout, givens in read_puzzles(sys.stdin.read().splitlines()):
        if layout is None:
            print(f"{title}: {givens}")
            bad += 1
            continue
        total += 1
        print(title)
        try:
            print("\n".join(grade(layout, givens)))
        except PuzzleError as error:
            print(f"  rejected: {error}")
    print(f"graded {total} puzzle(s), {bad} unreadable")


if __name__ == "__main__":
    main()
