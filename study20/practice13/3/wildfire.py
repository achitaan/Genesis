"""Deterministic wildfire spread on a grid map.

Input:
    wind DIR STRENGTH     DIR is N, E, S, W or calm; STRENGTH 0..3
    moisture PERCENT      wetter fuel takes longer to catch
    map                   followed by rows of terrain, then 'end'
    ignite ROW COL        start a fire before the next step
    break ROW COL LENGTH h|v   cut a firebreak
    drop ROW COL          water drop on a 3x3 area
    run N                 advance N hours
    show                  print the map

Terrain: '.' grass, 'p' pine, 'o' oak, '#' rock, '~' water, 'H' house.
"""

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Fuel:
    name: str
    resistance: int  # heat needed to ignite
    burn_hours: int


FUELS = {
    ".": Fuel("grass", 2, 1),
    "p": Fuel("pine", 4, 3),
    "o": Fuel("oak", 6, 4),
    "H": Fuel("house", 5, 2),
}
BARRIERS = {"#": "rock", "~": "water", "=": "firebreak"}
BURNING = "*"
ASH = "x"
DIRECTIONS = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}
NEIGHBOURS = list(DIRECTIONS.values())


class CommandError(Exception):
    pass


class Forest:
    def __init__(self, rows):
        self.height = len(rows)
        self.width = len(rows[0])
        self.terrain = [list(row) for row in rows]
        self.original = [row[:] for row in self.terrain]
        self.heat = {}
        self.fires = {}  # cell -> hours of fuel left
        self.hour = 0
        self.wind = None
        self.strength = 0
        self.moisture = 0
        self.lost = []

    def inside(self, row, col):
        return 0 <= row < self.height and 0 <= col < self.width

    def require_inside(self, row, col):
        if not self.inside(row, col):
            raise CommandError(f"({row},{col}) is off the map")

    def ignite(self, row, col):
        self.require_inside(row, col)
        kind = self.terrain[row][col]
        if kind not in FUELS:
            what = BARRIERS.get(kind, "burning or burnt ground")
            raise CommandError(f"cannot ignite {what} at ({row},{col})")
        self.terrain[row][col] = BURNING
        self.fires[(row, col)] = FUELS[kind].burn_hours
        self.heat.pop((row, col), None)
        if kind == "H":
            self.lost.append((self.hour, row, col))

    def cut_break(self, row, col, length, axis):
        if length < 1:
            raise CommandError("break length must be positive")
        d_row, d_col = (0, 1) if axis == "h" else (1, 0)
        cells = [(row + d_row * i, col + d_col * i) for i in range(length)]
        for cell in cells:
            self.require_inside(*cell)
        cut = 0
        for r, c in cells:
            if self.terrain[r][c] in FUELS and self.terrain[r][c] != "H":
                self.terrain[r][c] = "="
                self.heat.pop((r, c), None)
                cut += 1
        return cut

    def water_drop(self, row, col):
        self.require_inside(row, col)
        doused = 0
        for r in range(row - 1, row + 2):
            for c in range(col - 1, col + 2):
                if not self.inside(r, c):
                    continue
                # A drop wipes stored heat and takes an hour off each fire.
                self.heat.pop((r, c), None)
                if (r, c) in self.fires:
                    self.fires[(r, c)] -= 1
                    if self.fires[(r, c)] <= 0:
                        self._burn_out((r, c))
                    doused += 1
        return doused

    def _burn_out(self, cell):
        del self.fires[cell]
        self.terrain[cell[0]][cell[1]] = ASH

    def heat_from(self, source, target):
        """Heat one burning cell sends into a neighbour in one hour."""
        offset = (target[0] - source[0], target[1] - source[1])
        heat = 2
        if self.wind:
            downwind = DIRECTIONS[self.wind]
            # The wind is named for where it comes from, so it pushes away.
            if offset == (-downwind[0], -downwind[1]):
                heat += self.strength
            elif offset == downwind:
                heat -= self.strength
        return max(heat, 0)

    def step(self):
        gained = {}
        for row, col in sorted(self.fires):
            for d_row, d_col in NEIGHBOURS:
                target = (row + d_row, col + d_col)
                if self.inside(*target) and self.terrain[target[0]][target[1]] in FUELS:
                    heat = self.heat_from((row, col), target)
                    gained[target] = gained.get(target, 0) + heat
        for cell in list(self.fires):
            self.fires[cell] -= 1
            if self.fires[cell] == 0:
                self._burn_out(cell)
        self.hour += 1
        caught = 0
        for (row, col), heat in sorted(gained.items()):
            total = self.heat.get((row, col), 0) + heat
            fuel = FUELS[self.terrain[row][col]]
            needed = fuel.resistance + self.moisture // 20
            if total >= needed:
                self.ignite(row, col)
                caught += 1
            else:
                self.heat[(row, col)] = total
        return caught

    def render(self):
        header = "    " + "".join(str(c % 10) for c in range(self.width))
        body = [f"{r:>3} " + "".join(row) for r, row in enumerate(self.terrain)]
        return "\n".join([header, *body])

    def damage_report(self):
        totals, burnt = {}, {}
        for original_row, row in zip(self.original, self.terrain):
            for before, after in zip(original_row, row):
                if before not in FUELS:
                    continue
                totals[before] = totals.get(before, 0) + 1
                if after in (ASH, BURNING):
                    burnt[before] = burnt.get(before, 0) + 1
        for kind, fuel in FUELS.items():
            if kind in totals:
                count = burnt.get(kind, 0)
                share = 100 * count / totals[kind]
                yield f"{fuel.name:<6} {count:>3}/{totals[kind]:<3} {share:5.1f}%"


def parse_int(text):
    try:
        return int(text)
    except ValueError:
        raise CommandError(f"not a whole number: {text}") from None


def set_wind(forest, args):
    direction = args[0].upper()
    if direction == "CALM" and len(args) == 1:
        forest.wind, forest.strength = None, 0
        return
    if direction not in DIRECTIONS or len(args) != 2:
        raise CommandError("usage: wind N|E|S|W STRENGTH, or wind calm")
    strength = parse_int(args[1])
    if not 0 <= strength <= 3:
        raise CommandError("wind strength must be 0..3")
    forest.wind, forest.strength = direction, strength


def set_moisture(forest, args):
    value = parse_int(args[0])
    if not 0 <= value <= 100:
        raise CommandError("moisture must be 0..100")
    forest.moisture = value


def run_hours(forest, args):
    hours = parse_int(args[0])
    if not 1 <= hours <= 200:
        raise CommandError("run takes 1..200 hours")
    for _ in range(hours):
        if not forest.fires:
            print(f"hour {forest.hour}: no active fire")
            return
        caught = forest.step()
        print(f"hour {forest.hour}: {caught} new, {len(forest.fires)} burning")


def execute(forest, command, args):
    if command == "wind" and args:
        set_wind(forest, args)
    elif command == "moisture" and len(args) == 1:
        set_moisture(forest, args)
    elif command == "ignite" and len(args) == 2:
        forest.ignite(parse_int(args[0]), parse_int(args[1]))
    elif command == "break" and len(args) == 4 and args[3] in ("h", "v"):
        row, col, length = map(parse_int, args[:3])
        print(f"firebreak: {forest.cut_break(row, col, length, args[3])} cells cleared")
    elif command == "drop" and len(args) == 2:
        row, col = map(parse_int, args)
        print(f"water drop: {forest.water_drop(row, col)} fires hit")
    elif command == "run" and len(args) == 1:
        run_hours(forest, args)
    elif command == "show" and not args:
        print(forest.render())
    else:
        raise CommandError(f"unknown command or wrong arguments: {command}")


def read_map(numbered_lines):
    rows = []
    for number, line in numbered_lines:
        text = line.strip()
        if text == "end":
            break
        unknown = set(text) - set(FUELS) - set(BARRIERS)
        if unknown:
            raise CommandError(f"line {number}: unknown terrain {''.join(sorted(unknown))!r}")
        rows.append(text)
    else:
        raise CommandError("map is missing 'end'")
    if not rows or not rows[0] or any(len(r) != len(rows[0]) for r in rows):
        raise CommandError("map rows must be non-empty and of equal length")
    return rows


def main():
    lines = enumerate(sys.stdin.read().splitlines(), 1)
    forest = None
    pending = []  # settings given before the map
    for number, line in lines:
        words = line.split()
        if not words or words[0].startswith("//"):
            continue
        command, args = words[0], words[1:]
        try:
            if command == "map":
                if forest:
                    raise CommandError("a map is already loaded")
                forest = Forest(read_map(lines))
                for earlier, name, earlier_args in pending:
                    execute(forest, name, earlier_args)
            elif forest:
                execute(forest, command, args)
            elif command in ("wind", "moisture"):
                pending.append((number, command, args))
            else:
                raise CommandError("no map loaded yet")
        except CommandError as exc:
            print(f"error on line {number}: {exc}")
    if forest:
        print(f"-- after {forest.hour} hours")
        print(forest.render())
        for row in forest.damage_report():
            print(row)
        for hour, row, col in forest.lost:
            print(f"house at ({row},{col}) caught fire in hour {hour}")


if __name__ == "__main__":
    main()
