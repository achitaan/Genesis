# Tile a board with polyominoes, using Knuth's dancing links.
#
# The input holds any number of puzzles. Each one looks like this:
#
#     puzzle Title words
#     option fixed            (pieces may not be turned)
#     option noflip           (pieces may be turned but not flipped)
#     option limit 50         (stop counting after this many)
#     board
#     ....#
#     .....
#     piece A 2               (name, and how many copies; default 1)
#     XX
#     X.
#     end
#
# In a board, '.' is a cell to cover and '#' a hole. For each puzzle the program
# prints the number of ways to cover the board with all the pieces, and the first
# way found.

import sys
from collections import defaultdict


class DancingLinks:
    """Exact cover on a sparse matrix held in parallel lists."""

    def __init__(self, column_count):
        n = column_count
        self.left = [n] + list(range(n))
        self.right = list(range(1, n + 1)) + [0]
        self.up = list(range(n + 1))
        self.down = list(range(n + 1))
        self.column = list(range(n + 1))
        self.size = [0] * (n + 1)
        self.row_of = [None] * (n + 1)
        self.steps = 0

    def add_row(self, label, columns):
        first = None
        for c in columns:
            c += 1                      # column 0 is the root
            node = len(self.column)
            self.column.append(c)
            self.row_of.append(label)
            self.up.append(self.up[c])
            self.down.append(c)
            self.down[self.up[c]] = node
            self.up[c] = node
            self.size[c] += 1
            if first is None:
                first = node
                self.left.append(node)
                self.right.append(node)
            else:
                self.left.append(self.left[first])
                self.right.append(first)
                self.right[self.left[first]] = node
                self.left[first] = node

    def cover(self, c):
        left, right, up, down = self.left, self.right, self.up, self.down
        right[left[c]] = right[c]
        left[right[c]] = left[c]
        i = down[c]
        while i != c:
            j = right[i]
            while j != i:
                down[up[j]] = down[j]
                up[down[j]] = up[j]
                self.size[self.column[j]] -= 1
                j = right[j]
            i = down[i]

    def uncover(self, c):
        left, right, up, down = self.left, self.right, self.up, self.down
        i = up[c]
        while i != c:
            j = left[i]
            while j != i:
                self.size[self.column[j]] += 1
                down[up[j]] = j
                up[down[j]] = j
                j = left[j]
            i = up[i]
        right[left[c]] = c
        left[right[c]] = c

    def smallest_column(self):
        best = c = self.right[0]
        while c:
            if self.size[c] < self.size[best]:
                best = c
            c = self.right[c]
        return best

    def solutions(self, supply, chosen=None):
        """Yield lists of row labels; supply says how often each name may be used."""
        if chosen is None:
            chosen = []
        if self.right[0] == 0:
            yield list(chosen)
            return
        c = self.smallest_column()
        if self.size[c] == 0:
            return
        self.cover(c)
        r = self.down[c]
        while r != c:
            label = self.row_of[r]
            if supply[label[0]] == 0:
                r = self.down[r]
                continue
            self.steps += 1
            supply[label[0]] -= 1
            chosen.append(label)
            j = self.right[r]
            while j != r:
                self.cover(self.column[j])
                j = self.right[j]
            yield from self.solutions(supply, chosen)
            j = self.left[r]
            while j != r:
                self.uncover(self.column[j])
                j = self.left[j]
            chosen.pop()
            supply[label[0]] += 1
            r = self.down[r]
        self.uncover(c)


# ---------------------------------------------------------------- shapes

def normalise(cells):
    top = min(r for r, _ in cells)
    side = min(c for _, c in cells)
    return tuple(sorted((r - top, c - side) for r, c in cells))


def orientations(cells, turn=True, flip=True):
    """All different ways to lay the shape, in a fixed order."""
    found = {normalise(cells)}
    current = list(cells)
    for _ in range(2 if turn and flip else 1):
        if turn:
            for _ in range(4):
                current = [(c, -r) for r, c in current]
                found.add(normalise(current))
        current = [(r, -c) for r, c in current]
    return sorted(found)


def is_connected(cells):
    todo = [next(iter(cells))]
    seen = set(todo)
    while todo:
        r, c = todo.pop()
        for near in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if near in cells and near not in seen:
                seen.add(near)
                todo.append(near)
    return len(seen) == len(cells)


def read_grid(rows, mark):
    return {(r, c) for r, row in enumerate(rows)
            for c, ch in enumerate(row) if ch == mark}


# ---------------------------------------------------------------- puzzles

class Puzzle:
    def __init__(self, title):
        self.title = title
        self.board_rows = []
        self.pieces = {}            # name -> [copies, rows]
        self.turn = self.flip = True
        self.limit = 10000
        self.problems = []

    def complaints(self):
        """Yield every reason why the puzzle cannot even be tried."""
        yield from self.problems
        odd = sorted(set("".join(self.board_rows)) - set(".#"))
        if odd:
            yield "board has strange characters: " + " ".join(odd)
        if not read_grid(self.board_rows, "."):
            yield "board has no cells"
        if not self.pieces:
            yield "there are no pieces"
        for name, (copies, rows) in self.pieces.items():
            cells = read_grid(rows, "X")
            if not cells:
                yield f"piece {name} is empty"
            elif not is_connected(cells):
                yield f"piece {name} is not connected"

    def area(self):
        return sum(copies * len(read_grid(rows, "X"))
                   for copies, rows in self.pieces.values())

    def build(self):
        """Columns are the board cells, then one for each piece used just once.
        Repeated pieces have no column: the supply given to the search and the
        equal areas together make sure that the right number are used."""
        cells = sorted(read_grid(self.board_rows, "."))
        index = {cell: i for i, cell in enumerate(cells)}
        singles = [name for name, (count, _) in self.pieces.items() if count == 1]
        links = DancingLinks(len(cells) + len(singles))
        for name, (count, rows) in self.pieces.items():
            own = [len(cells) + singles.index(name)] if count == 1 else []
            for shape in orientations(read_grid(rows, "X"), self.turn, self.flip):
                for r, c in cells:
                    # every shape is sorted, so its first cell has row 0
                    dc = shape[0][1]
                    placed = [(r + y, c + x - dc) for y, x in shape]
                    if all(p in index for p in placed):
                        links.add_row((name, placed), [index[p] for p in placed] + own)
        return links

    def solve(self):
        """Return (number of solutions, first solution, finished?, steps)."""
        links = self.build()
        supply = {name: copies for name, (copies, _) in self.pieces.items()}
        total = 0
        first = None
        for solution in links.solutions(supply):
            if total == self.limit:
                return total, first, False, links.steps
            total += 1
            if first is None:
                first = solution
        return total, first, True, links.steps

    def picture(self, solution):
        """Draw the solution; repeated pieces alternate upper and lower case."""
        canvas = [list(row) for row in self.board_rows]
        drawn = defaultdict(int)
        for name, placed in solution:
            letter = name[0] if drawn[name] % 2 == 0 else name[0].swapcase()
            drawn[name] += 1
            for r, c in placed:
                canvas[r][c] = letter
        return ["".join(row) for row in canvas]


def parse(lines):
    puzzles = []
    puzzle = None
    grid = None                     # the list that grid rows go to just now
    stray = 0

    for raw in lines:
        line = raw.rstrip()
        word, _, rest = line.strip().partition(" ")
        rest = rest.strip()
        if word == "puzzle":
            puzzle = Puzzle(rest or "untitled")
            puzzles.append(puzzle)
            grid = None
        elif puzzle is None:
            stray += bool(word)
        elif word == "end":
            puzzle = grid = None
        elif word == "board":
            if puzzle.board_rows:
                puzzle.problems.append("more than one board")
            grid = puzzle.board_rows
        elif word == "piece":
            grid = start_piece(puzzle, rest.split())
        elif word == "option":
            grid = None
            set_option(puzzle, rest.split())
        elif not word:
            grid = None
        elif grid is None:
            puzzle.problems.append(f"unexpected line {line!r}")
        else:
            grid.append(line)
    return puzzles, stray


def start_piece(puzzle, words):
    rows = []
    name = words[0] if words else "?"
    count = words[1] if len(words) > 1 else "1"
    if not words:
        puzzle.problems.append("a piece has no name")
    elif name in puzzle.pieces:
        puzzle.problems.append(f"piece {name} is given twice")
    elif not count.isdigit() or int(count) < 1:
        puzzle.problems.append(f"piece {name} has a bad count {count!r}")
    else:
        puzzle.pieces[name] = [int(count), rows]
    return rows


def set_option(puzzle, words):
    if words == ["fixed"]:
        puzzle.turn = puzzle.flip = False
    elif words == ["noflip"]:
        puzzle.flip = False
    elif len(words) == 2 and words[0] == "limit" and words[1].isdigit() and int(words[1]):
        puzzle.limit = int(words[1])
    else:
        puzzle.problems.append("unknown option " + (" ".join(words) or "(blank)"))


def describe(puzzle):
    print(f"== {puzzle.title} ==")
    complaints = list(puzzle.complaints())
    if complaints:
        for text in complaints:
            print("  problem:", text)
        return "invalid"

    cells = len(read_grid(puzzle.board_rows, "."))
    area = puzzle.area()
    count_text = ", ".join(f"{name}x{copies}" if copies > 1 else name
                           for name, (copies, _) in puzzle.pieces.items())
    print(f"  {cells} cells, pieces {count_text}")
    if area != cells:
        print(f"  impossible: the pieces cover {area} cells")
        return "impossible"
    total, first, finished, steps = puzzle.solve()
    if not total:
        print(f"  no solution ({steps} placements tried)")
        return "impossible"
    amount = str(total) if finished else f"more than {total}"
    print(f"  {amount} solution{'s' if total != 1 or not finished else ''}"
          f" ({steps} placements tried)")
    for row in puzzle.picture(first):
        print("   ", row)
    return "solved"


def main():
    puzzles, stray = parse(sys.stdin)
    if stray:
        print(f"note: {stray} line(s) outside any puzzle were skipped")
    tally = defaultdict(int)
    for puzzle in puzzles:
        tally[describe(puzzle)] += 1
    print("summary:", ", ".join(f"{n} {what}" for what, n in sorted(tally.items()))
          or "no puzzles")


main()
