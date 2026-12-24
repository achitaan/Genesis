"""Crossword workshop: check grids, look up candidates and fill them in.

The input mixes two kinds of block with one-line commands ('#' may only start
a comment at the beginning of a line outside a grid):

    grid                  followed by rows of '#' (block), '.' (empty) or letters,
    ...                   closed by a line saying 'end'
    end

    words [SCORE]         followed by words, several to a line, each optionally
    ...                   WORD:SCORE with a score from 1 to 100 (default 50),
    end                   closed by 'end'; lists add up

    check                 symmetry, connection, short words, repeated words
    slots                 every slot with its length and current pattern
    candidates SLOT       words that fit a slot such as 3d, best first
    put SLOT WORD         write a word; crossing letters must agree
    erase SLOT            remove letters not needed by finished crossing words
    fill [MINSCORE]       complete the grid from the word list
    clue SLOT TEXT        attach a clue
    print                 the grid, with clue numbers in empty starting cells
    clues                 clue lists for a finished puzzle
"""

import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property

Cell = tuple[int, int]

BLOCK = "#"
EMPTY = "."
DEFAULT_SCORE = 50
MAX_SIZE = 21
SEARCH_LIMIT = 20_000
SHOWN_CANDIDATES = 8
DIRECTIONS = {"a": (0, 1), "d": (1, 0)}


class CrosswordError(Exception):
    pass


@dataclass(frozen=True)
class Slot:
    number: int
    direction: str
    cells: tuple[Cell, ...]

    @property
    def label(self) -> str:
        return f"{self.number}{self.direction}"

    def __len__(self) -> int:
        return len(self.cells)


class Lexicon:
    """Scored words, indexed by (length, position, letter) for pattern lookup."""

    def __init__(self) -> None:
        self.scores: dict[str, int] = {}
        self.by_length: defaultdict[int, set[str]] = defaultdict(set)
        self.by_letter: defaultdict[tuple[int, int, str], set[str]] = defaultdict(set)

    def add(self, word: str, score: int) -> None:
        self.scores[word] = max(score, self.scores.get(word, 0))
        self.by_length[len(word)].add(word)
        for position, letter in enumerate(word):
            self.by_letter[len(word), position, letter].add(word)

    def matching(self, pattern: str, minimum: int = 0) -> list[str]:
        """Words fitting a pattern, highest score first and then alphabetical."""
        length = len(pattern)
        sets = [
            self.by_letter.get((length, position, letter), set())
            for position, letter in enumerate(pattern)
            if letter != EMPTY
        ]
        if sets:
            sets.sort(key=len)
            found = sets[0].intersection(*sets[1:])
        else:
            found = self.by_length.get(length, set())
        good = (word for word in found if self.scores[word] >= minimum)
        return sorted(good, key=lambda word: (-self.scores[word], word))


class Grid:
    """A rectangular grid; blocks are fixed, letters may change."""

    def __init__(self, rows: list[str]) -> None:
        self.height = len(rows)
        self.width = len(rows[0])
        self.letters: dict[Cell, str] = {
            (r, c): text
            for r, row in enumerate(rows)
            for c, text in enumerate(row)
            if text != BLOCK
        }

    @cached_property
    def slots(self) -> dict[str, Slot]:
        """Slots by label, numbered in reading order as in a printed puzzle."""
        found = {}
        number = 0
        for r, c in sorted(self.letters):
            starting = [
                (direction, self.run_from((r, c), step))
                for direction, step in DIRECTIONS.items()
                if (r - step[0], c - step[1]) not in self.letters
            ]
            starting = [(direction, cells) for direction, cells in starting if len(cells) > 1]
            if starting:
                number += 1
            for direction, cells in starting:
                slot = Slot(number, direction, cells)
                found[slot.label] = slot
        return found

    @cached_property
    def crossings(self) -> dict[Cell, list[Slot]]:
        result = defaultdict(list)
        for slot in self.slots.values():
            for cell in slot.cells:
                result[cell].append(slot)
        return dict(result)

    @cached_property
    def numbers(self) -> dict[Cell, int]:
        return {slot.cells[0]: slot.number for slot in self.slots.values()}

    def run_from(self, start: Cell, step: tuple[int, int]) -> tuple[Cell, ...]:
        cells = []
        r, c = start
        while (r, c) in self.letters:
            cells.append((r, c))
            r, c = r + step[0], c + step[1]
        return tuple(cells)

    def pattern(self, slot: Slot) -> str:
        return "".join(self.letters[cell] for cell in slot.cells)

    def is_full(self, slot: Slot) -> bool:
        return EMPTY not in self.pattern(slot)

    def write(self, slot: Slot, word: str) -> list[Cell]:
        """Write a word that fits, returning the cells that were empty."""
        changed = [cell for cell in slot.cells if self.letters[cell] == EMPTY]
        self.letters.update(zip(slot.cells, word))
        return changed

    def blank(self, cells: Iterable[Cell]) -> None:
        self.letters.update(dict.fromkeys(cells, EMPTY))

    def is_symmetric(self) -> bool:
        return all(
            (self.height - 1 - r, self.width - 1 - c) in self.letters for r, c in self.letters
        )

    def regions(self) -> int:
        """Number of separate areas of white cells."""
        unseen = set(self.letters)
        count = 0
        while unseen:
            count += 1
            stack = [unseen.pop()]
            while stack:
                r, c = stack.pop()
                near = {(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)} & unseen
                unseen -= near
                stack.extend(near)
        return count


class Filler:
    """Backtracking search that always works on the most constrained slot."""

    def __init__(self, grid: Grid, lexicon: Lexicon, minimum: int) -> None:
        self.grid = grid
        self.lexicon = lexicon
        self.minimum = minimum
        self.steps = 0
        self.used = {grid.pattern(slot) for slot in grid.slots.values() if grid.is_full(slot)}

    def options(self, slot: Slot) -> list[str]:
        found = self.lexicon.matching(self.grid.pattern(slot), self.minimum)
        return [word for word in found if word not in self.used]

    def solve(self) -> bool:
        pending = [slot for slot in self.grid.slots.values() if not self.grid.is_full(slot)]
        if not pending:
            return True
        choices = {slot: self.options(slot) for slot in pending}
        slot = min(pending, key=lambda s: (len(choices[s]), -len(s)))
        for word in choices[slot]:
            self.steps += 1
            if self.steps > SEARCH_LIMIT:
                raise CrosswordError(f"gave up filling after {SEARCH_LIMIT} tries")
            changed = self.grid.write(slot, word)
            completed = self.completed_by(changed)
            if self.acceptable(completed):
                self.used.update(completed)
                if self.solve():
                    return True
                self.used.difference_update(completed)
            self.grid.blank(changed)
        return False

    def completed_by(self, changed: list[Cell]) -> list[str]:
        """Words that became complete when the given cells were written."""
        touched = {slot for cell in changed for slot in self.grid.crossings[cell]}
        return [self.grid.pattern(slot) for slot in touched if self.grid.is_full(slot)]

    def acceptable(self, words: list[str]) -> bool:
        return (
            len(set(words)) == len(words)
            and self.used.isdisjoint(words)
            and all(self.lexicon.scores.get(word, -1) >= self.minimum for word in words)
        )


# --- reading blocks and commands ---------------------------------------------


class Lines:
    """Iterator over input lines that remembers the current line number."""

    def __init__(self, source: Iterable[str]) -> None:
        self.source = enumerate((line.rstrip("\n") for line in source), start=1)
        self.number = 0

    def __iter__(self) -> Iterator[str]:
        for self.number, line in self.source:
            yield line

    def block(self) -> Iterator[str]:
        """Lines up to 'end'; blank ones are skipped."""
        for line in self:
            text = line.strip()
            if text == "end":
                return
            if text:
                yield text
        self.report("the block is not closed with 'end'")

    def report(self, problem: object) -> None:
        print(f"line {self.number}: {problem}")


def parse_score(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= 100:
        raise CrosswordError(f"a score is 1 to 100, not '{text}'")
    return int(text)


class Workshop:
    def __init__(self, lines: Lines) -> None:
        self.lines = lines
        self.lexicon = Lexicon()
        self.current: Grid | None = None
        self.clues: dict[str, str] = {}

    @property
    def grid(self) -> Grid:
        if self.current is None:
            raise CrosswordError("there is no grid yet")
        return self.current

    def slot(self, label: str) -> Slot:
        try:
            return self.grid.slots[label.lower()]
        except KeyError:
            raise CrosswordError(f"there is no slot '{label}'") from None

    def run(self) -> None:
        for line in self.lines:
            words = line.split()
            if not words or line.startswith("#"):
                continue
            try:
                self.execute(words)
            except CrosswordError as problem:
                self.lines.report(problem)

    def execute(self, words: list[str]) -> None:
        match words:
            case ["grid"]:
                self.read_grid()
            case ["words"]:
                self.read_words(DEFAULT_SCORE)
            case ["words", score]:
                self.read_words(parse_score(score))
            case ["check"]:
                self.check()
            case ["slots"]:
                self.list_slots()
            case ["candidates", label]:
                self.candidates(self.slot(label))
            case ["put", label, word]:
                self.put(self.slot(label), word.upper())
            case ["erase", label]:
                self.erase(self.slot(label))
            case ["fill"]:
                self.fill(0)
            case ["fill", score]:
                self.fill(parse_score(score))
            case ["clue", label, _, *_]:
                self.clues[self.slot(label).label] = " ".join(words[2:])
            case ["print"]:
                self.print_grid()
            case ["clues"]:
                self.print_clues()
            case [command, *_]:
                raise CrosswordError(f"cannot understand '{command}' with these arguments")

    def read_grid(self) -> None:
        rows: list[str] = []
        failed = False
        for text in self.lines.block():
            row = text.upper()
            if not re.fullmatch(r"[#.A-Z]+", row):
                self.lines.report("a row may only hold '#', '.' and letters")
                failed = True
            elif rows and len(row) != len(rows[0]):
                self.lines.report(f"row has {len(row)} cells, expected {len(rows[0])}")
                failed = True
            else:
                rows.append(row)
        if failed or not rows:
            raise CrosswordError("grid ignored")
        if max(len(rows), len(rows[0])) > MAX_SIZE:
            raise CrosswordError(f"a grid can be at most {MAX_SIZE} cells each way")
        self.current = Grid(rows)
        self.clues.clear()
        print(f"grid {len(rows[0])} x {len(rows)} with {len(self.grid.slots)} slots")

    def read_words(self, default: int) -> None:
        before = len(self.lexicon.scores)
        for text in self.lines.block():
            for item in text.split():
                word, colon, score = item.partition(":")
                try:
                    if not re.fullmatch(r"[A-Za-z]{2,}", word):
                        raise CrosswordError(f"'{word}' is not a usable word")
                    self.lexicon.add(word.upper(), parse_score(score) if colon else default)
                except CrosswordError as problem:
                    self.lines.report(problem)
        total = len(self.lexicon.scores)
        print(f"{total - before} new words, {total} in all")

    def check(self) -> None:
        grid = self.grid
        problems = []
        if not grid.is_symmetric():
            problems.append("blocks are not symmetric")
        if (regions := grid.regions()) != 1:
            problems.append(f"white cells form {regions} separate areas")
        for slot in grid.slots.values():
            if len(slot) == 2:
                problems.append(f"{slot.label} has only two letters")
        if lonely := sum(cell not in grid.crossings for cell in grid.letters):
            problems.append(f"{lonely} cell(s) belong to no word")
        entries = Counter(grid.pattern(slot) for slot in grid.slots.values() if grid.is_full(slot))
        for word, times in sorted(entries.items()):
            if times > 1:
                problems.append(f"{word} is used {times} times")
            if word not in self.lexicon.scores:
                problems.append(f"{word} is not in the word list")
        print("check:", "no problems" if not problems else f"{len(problems)} problem(s)")
        for problem in problems:
            print(f"  {problem}")
        blocks = grid.width * grid.height - len(grid.letters)
        print(f"  {blocks} blocks, {blocks / (grid.width * grid.height):.0%} of the grid")

    def list_slots(self) -> None:
        for direction, title in (("a", "across"), ("d", "down")):
            print(title)
            for slot in self.grid.slots.values():
                if slot.direction == direction:
                    pattern = self.grid.pattern(slot)
                    fits = len(self.lexicon.matching(pattern))
                    print(f"  {slot.label:>3} {pattern} ({len(slot)}) {fits} fit")

    def candidates(self, slot: Slot) -> None:
        pattern = self.grid.pattern(slot)
        found = self.lexicon.matching(pattern)
        shown = [f"{word}:{self.lexicon.scores[word]}" for word in found[:SHOWN_CANDIDATES]]
        if len(found) > SHOWN_CANDIDATES:
            shown.append(f"and {len(found) - SHOWN_CANDIDATES} more")
        print(f"{slot.label} {pattern}: {' '.join(shown) or 'nothing fits'}")

    def put(self, slot: Slot, word: str) -> None:
        if not re.fullmatch(r"[A-Z]+", word) or len(word) != len(slot):
            raise CrosswordError(f"{slot.label} needs {len(slot)} letters, not '{word}'")
        pattern = self.grid.pattern(slot)
        for position, (old, new) in enumerate(zip(pattern, word), start=1):
            if old not in (EMPTY, new):
                raise CrosswordError(f"letter {position} of {slot.label} is already {old}")
        self.grid.write(slot, word)

    def erase(self, slot: Slot) -> None:
        def needed(cell: Cell) -> bool:
            others = (other for other in self.grid.crossings[cell] if other != slot)
            return any(self.grid.is_full(other) for other in others)

        self.grid.blank([cell for cell in slot.cells if not needed(cell)])

    def fill(self, minimum: int) -> None:
        filler = Filler(self.grid, self.lexicon, minimum)
        before = dict(self.grid.letters)
        try:
            solved = filler.solve()
        except CrosswordError:
            self.grid.letters.update(before)
            raise
        if not solved:
            raise CrosswordError(f"no fill exists ({filler.steps} words tried)")
        words = [self.grid.pattern(slot) for slot in self.grid.slots.values()]
        average = sum(self.lexicon.scores.get(word, 0) for word in words) / max(1, len(words))
        print(f"filled after {filler.steps} tries, average score {average:.1f}")

    def print_grid(self) -> None:
        grid = self.grid
        for r in range(grid.height):
            cells = []
            for c in range(grid.width):
                letter = grid.letters.get((r, c), BLOCK * 2)
                if letter == EMPTY:
                    letter = str(grid.numbers.get((r, c), EMPTY))
                cells.append(f"{letter:>2}")
            print("  " + " ".join(cells))

    def print_clues(self) -> None:
        unfinished = [s.label for s in self.grid.slots.values() if not self.grid.is_full(s)]
        if unfinished:
            raise CrosswordError(f"still to fill: {', '.join(unfinished)}")
        for direction, title in (("a", "Across"), ("d", "Down")):
            print(title)
            for slot in self.grid.slots.values():
                if slot.direction == direction:
                    clue = self.clues.get(slot.label, "(no clue)")
                    print(f"  {slot.number}. {clue} ({len(slot)}) {self.grid.pattern(slot)}")


def main() -> None:
    Workshop(Lines(sys.stdin)).run()


if __name__ == "__main__":
    main()
