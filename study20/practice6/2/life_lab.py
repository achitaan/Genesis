"""Study patterns in Life-like cellular automata on an unbounded plane.

Input:
    rule B3/S23
    pattern NAME                followed by run-length encoded lines ending '!'
    drawing NAME                followed by rows of O and . ending with 'end'
    study NAME GENERATIONS      find still lifes, oscillators and spaceships
    collide NAME NAME DX DY GENERATIONS
    show NAME [GENERATION]
"""

import re
import sys
from collections import Counter

# Cells are complex numbers: real part is the column, imaginary part the row.
NEIGHBOURS = [complex(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
TOKEN = re.compile(r"(\d*)([bo$!])")
RULE = re.compile(r"B([0-8]*)/S([0-8]*)", re.IGNORECASE)
MAX_CELLS = 4000
MAX_GENERATIONS = 2000
WINDOW = 48


class LifeError(Exception):
    pass


def parse_rule(text):
    match = RULE.fullmatch(text)
    if not match:
        raise LifeError(f"rule '{text}' is not in B.../S... form")
    birth, survive = (frozenset(map(int, group)) for group in match.groups())
    if 0 in birth:
        raise LifeError("B0 rules would fill the whole plane")
    return birth, survive


def decode_rle(text):
    cells = set()
    x = y = position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise LifeError(f"unexpected '{text[position]}' in pattern")
        position = match.end()
        count = int(match[1] or 1)
        if count > MAX_CELLS:
            raise LifeError("run is too long")
        tag = match[2]
        if tag == "!":
            return cells
        if tag == "$":
            x, y = 0, y + count
            continue
        if tag == "o":
            cells.update(complex(x + i, y) for i in range(count))
            if len(cells) > MAX_CELLS:
                raise LifeError("pattern is too large")
        x += count
    raise LifeError("pattern has no closing '!'")


def encode_rle(cells):
    if not cells:
        return "!"
    shape, _ = normalise(cells)
    rows = {}
    for cell in shape:
        rows.setdefault(int(cell.imag), set()).add(int(cell.real))
    pieces = []
    previous = 0
    for y in sorted(rows):
        if y > previous:
            pieces.append((y - previous, "$"))
        previous = y
        line = "".join("o" if x in rows[y] else "b" for x in range(max(rows[y]) + 1))
        pieces.extend((len(run.group()), run.group()[0])
                      for run in re.finditer(r"o+|b+", line))
    return "".join(f"{n if n > 1 else ''}{tag}" for n, tag in pieces) + "!"


def step(cells, rule):
    birth, survive = rule
    counts = Counter(cell + offset for cell in cells for offset in NEIGHBOURS)
    born = {c for c, n in counts.items() if n in birth and c not in cells}
    stay = {c for c in cells if counts[c] in survive}
    return born | stay


def bounds(cells):
    xs = [int(c.real) for c in cells]
    ys = [int(c.imag) for c in cells]
    return min(xs), min(ys), max(xs), max(ys)


def normalise(cells):
    """Shift to the origin; return the frozen shape and the shift removed."""
    if not cells:
        return frozenset(), 0j
    left, top, _, _ = bounds(cells)
    corner = complex(left, top)
    return frozenset(c - corner for c in cells), corner


def evolve(cells, rule, generations):
    """Yield (generation, cells) starting with generation 0."""
    for generation in range(generations + 1):
        yield generation, cells
        if len(cells) > MAX_CELLS:
            raise LifeError(f"population exploded at generation {generation}")
        cells = step(cells, rule)


def heading(shift):
    vertical = "north" if shift.imag < 0 else "south" if shift.imag > 0 else ""
    sideways = "west" if shift.real < 0 else "east" if shift.real > 0 else ""
    return vertical + sideways


def classify(cells, rule, generations):
    seen = {}
    peak = len(cells)
    for generation, current in evolve(cells, rule, generations):
        peak = max(peak, len(current))
        if not current:
            return f"dies out at generation {generation} (peak {peak})"
        shape, corner = normalise(current)
        if shape in seen:
            first, origin = seen[shape]
            period = generation - first
            shift = corner - origin
            settled = f" after {first} generation(s)" if first else ""
            if shift:
                distance = int(max(abs(shift.real), abs(shift.imag)))
                speed = f"{distance}c/{period}" if distance > 1 else f"c/{period}"
                return (f"spaceship{settled}: period {period}, speed {speed} "
                        f"heading {heading(shift)}, {len(current)} cells")
            if period == 1:
                return f"still life{settled}: {len(current)} cells (peak {peak})"
            return f"oscillator{settled}: period {period} (peak {peak})"
        seen[shape] = generation, corner
    return f"no repeat within {generations} generations, {len(current)} cells, peak {peak}"


def render(cells):
    if not cells:
        return ["  (empty)"]
    left, top, right, bottom = bounds(cells)
    clipped = right - left >= WINDOW or bottom - top >= WINDOW
    right = min(right, left + WINDOW - 1)
    bottom = min(bottom, top + WINDOW - 1)
    rows = [
        "  " + "".join("O" if complex(x, y) in cells else "."
                       for x in range(left, right + 1))
        for y in range(top, bottom + 1)
    ]
    if clipped:
        rows.append("  (clipped)")
    rows.append(f"  top left at ({left},{top}), rle {encode_rle(cells)}")
    return rows


class Lab:
    def __init__(self):
        self.rule = parse_rule("B3/S23")
        self.library = {}

    def lookup(self, name):
        if name not in self.library:
            raise LifeError(f"no pattern named '{name}'")
        return self.library[name]

    def define(self, name, cells):
        if not cells:
            raise LifeError(f"'{name}' has no live cells")
        self.library[name] = frozenset(cells)
        left, top, right, bottom = bounds(cells)
        print(f"loaded {name}: {len(cells)} cells in {right - left + 1}x{bottom - top + 1}")

    def read_pattern(self, name, lines):
        body = ""
        for line in lines:
            body += line.strip()
            if "!" in body:
                break
        self.define(name, decode_rle(body))

    def read_drawing(self, name, lines):
        rows = []
        for line in lines:
            if line.strip() == "end":
                break
            rows.append(line.strip())
        else:
            raise LifeError(f"drawing '{name}' never ends")
        stray = set("".join(rows)) - {"O", "."}
        if stray:
            raise LifeError(f"drawing '{name}' contains {''.join(sorted(stray))!r}")
        self.define(name, {complex(x, y)
                           for y, row in enumerate(rows)
                           for x, char in enumerate(row) if char == "O"})

    def collide(self, first, second, dx, dy, generations):
        moved = {c + complex(dx, dy) for c in self.lookup(second)}
        a = self.lookup(first)
        if a & moved:
            raise LifeError("the patterns already overlap")
        start = a | moved
        print(f"{first} meets {second} offset ({dx},{dy}):")
        print("  " + classify(start, self.rule, generations))
        for _, final in evolve(start, self.rule, generations):
            pass
        print("\n".join(render(final)))

    def execute(self, words, lines):
        match words:
            case ["rule", text]:
                self.rule = parse_rule(text)
                print(f"rule is now {text.upper()}")
            case ["pattern", name]:
                self.read_pattern(name, lines)
            case ["drawing", name]:
                self.read_drawing(name, lines)
            case ["study", name, limit]:
                cells = self.lookup(name)
                print(f"{name}: {classify(cells, self.rule, generations(limit))}")
            case ["collide", first, second, dx, dy, limit]:
                self.collide(first, second, integer(dx), integer(dy), generations(limit))
            case ["show", name, *rest] if len(rest) <= 1:
                wanted = generations(rest[0]) if rest else 0
                for _, cells in evolve(self.lookup(name), self.rule, wanted):
                    pass
                print(f"{name} at generation {wanted}:")
                print("\n".join(render(cells)))
            case _:
                raise LifeError(f"cannot understand '{' '.join(words)}'")


def integer(text):
    try:
        return int(text)
    except ValueError:
        raise LifeError(f"'{text}' is not an integer") from None


def generations(text):
    value = integer(text)
    if not 0 <= value <= MAX_GENERATIONS:
        raise LifeError(f"generations must be 0 to {MAX_GENERATIONS}")
    return value


def main():
    lab = Lab()
    lines = iter(sys.stdin.read().splitlines())
    for line in lines:
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            # multi-line bodies are consumed from the same iterator
            lab.execute(words, lines)
        except LifeError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
