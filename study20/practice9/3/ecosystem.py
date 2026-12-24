"""Meadow: grass, rabbits and foxes on a wrap-around grid.

Script lines:
    size W H            start a new empty meadow (default 16 x 8)
    seed N              reseed the generator
    set NAME VALUE      change a rule (see RULES)
    rules               print the rules
    put KIND X Y        add one animal (rabbit, fox) or a rock
    scatter KIND N      add N at random free cells
    grow PERCENT        set grass on every cell to a percentage of the maximum
    rain N / drought N  change grass growth for N days
    step [N]            simulate N days
    until KIND OP N     simulate until e.g. 'rabbit < 5' (at most 200 days)
    look X Y            describe one cell
    show, census, chart
"""

import operator
import sys
from collections import Counter
from functools import partial
from inspect import signature

RULES = {
    "grass_max": 5,          # food a cell can hold
    "grass_growth": 1,       # regrowth per cell, on days divisible by grass_every
    "grass_every": 2,
    "rabbit_energy": 6,      # at birth
    "rabbit_breed": 10,      # energy needed to have young
    "rabbit_bite": 3,
    "rabbit_age": 25,
    "fox_energy": 14,
    "fox_breed": 26,
    "fox_meal": 9,
    "fox_age": 40,
}

SYMBOLS = {"rabbit": "r", "fox": "F", "rock": "#"}
GRASS = " .:-=+*"
AROUND = [(0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1)]
COMPARE = {"<": operator.lt, ">": operator.gt, "=": operator.eq}
BARS = "_.-=+*#@"
DAY_LIMIT = 200


def lcg(seed):
    """Endless stream of 16-bit numbers, the same on every machine."""
    state = seed & 0x7FFFFFFF
    while True:
        state = (state * 1103515245 + 12345) & 0x7FFFFFFF
        yield state >> 15


def make_world(width=16, height=8, seed=1, rules=None):
    return {
        "width": width,
        "height": height,
        "day": 0,
        "grass": [[0] * width for _ in range(height)],
        "beings": {},                   # (x, y) -> dict with kind, energy, age
        "rules": dict(rules or RULES),
        "random": lcg(seed),
        "weather": ("fair", 0),
        "history": [],
        "deaths": Counter(),
        "births": Counter(),
    }


def pick(world, items):
    return items[next(world["random"]) % len(items)]


def shuffled(world, items):
    items = list(items)
    for i in range(len(items) - 1, 0, -1):
        j = next(world["random"]) % (i + 1)
        items[i], items[j] = items[j], items[i]
    return items


def neighbours(world, position):
    x, y = position
    w, h = world["width"], world["height"]
    return [((x + dx) % w, (y + dy) % h) for dx, dy in AROUND]


def free_cells(world, cells):
    return [cell for cell in cells if cell not in world["beings"]]


def add(world, kind, position, energy=None):
    if kind == "rock":
        being = {"kind": kind}
    else:
        energy = energy or world["rules"][kind + "_energy"]
        being = {"kind": kind, "energy": energy, "age": 0}
    world["beings"][position] = being
    return being


def population(world):
    return Counter(b["kind"] for b in world["beings"].values())


# --- one day ---------------------------------------------------------------

def grow_grass(world):
    rules = world["rules"]
    weather, left = world["weather"]
    amount = rules["grass_growth"]
    if weather == "rain":
        amount *= 2
    elif weather == "drought":
        amount = 0
    if left:
        world["weather"] = (weather, left - 1) if left > 1 else ("fair", 0)
    if world["day"] % rules["grass_every"]:
        return
    world["grass"] = [
        [min(rules["grass_max"], g + amount) for g in row] for row in world["grass"]
    ]


def move(world, old, new):
    world["beings"][new] = world["beings"].pop(old)
    return new


def rabbit_turn(world, position):
    """Flee from foxes, otherwise go where the grass is best, then eat."""
    beings, grass = world["beings"], world["grass"]
    options = free_cells(world, neighbours(world, position))

    def danger(cell):
        return sum(
            beings.get(n, {}).get("kind") == "fox" for n in neighbours(world, cell)
        )

    def appeal(cell):
        return -danger(cell), grass[cell[1]][cell[0]]

    if options:
        best = max(map(appeal, options))
        if best > appeal(position):
            choice = pick(world, [c for c in options if appeal(c) == best])
            position = move(world, position, choice)
    x, y = position
    bite = min(grass[y][x], world["rules"]["rabbit_bite"])
    grass[y][x] -= bite
    beings[position]["energy"] += bite
    return position


def fox_turn(world, position):
    """Catch a neighbouring rabbit, or wander (towards one if it is near)."""
    beings = world["beings"]

    def has_rabbit(cell):
        return beings.get(cell, {}).get("kind") == "rabbit"

    around = neighbours(world, position)
    prey = [c for c in around if has_rabbit(c)]
    if prey:
        victim = pick(world, prey)
        del beings[victim]
        world["deaths"]["rabbit eaten"] += 1
        beings[position]["energy"] += world["rules"]["fox_meal"]
        return move(world, position, victim)
    options = free_cells(world, around)
    if not options:
        return position
    scent = [c for c in options if any(map(has_rabbit, neighbours(world, c)))]
    return move(world, position, pick(world, scent or options))


TURNS = {"rabbit": rabbit_turn, "fox": fox_turn}


def live(world, position):
    being = world["beings"][position]
    kind, rules = being["kind"], world["rules"]
    being["energy"] -= 1
    being["age"] += 1
    cause = None
    if being["energy"] <= 0:
        cause = "starved"
    elif being["age"] > rules[kind + "_age"]:
        cause = "of old age"
    if cause:
        del world["beings"][position]
        world["deaths"][f"{kind} {cause}"] += 1
        return
    position = TURNS[kind](world, position)
    if being["energy"] >= rules[kind + "_breed"]:
        nest = free_cells(world, neighbours(world, position))
        if nest:
            being["energy"] //= 2
            add(world, kind, pick(world, nest), being["energy"])
            world["births"][kind] += 1


def one_day(world):
    world["day"] += 1
    grow_grass(world)
    order = [(p, b) for p, b in world["beings"].items() if b["kind"] in TURNS]
    for position, being in shuffled(world, order):
        # a rabbit may have been eaten since the order was drawn up
        if world["beings"].get(position) is being:
            live(world, position)
    counts = population(world)
    total = sum(map(sum, world["grass"]))
    world["history"].append((counts["rabbit"], counts["fox"], total))


def advance(world, days, stop=lambda world: False):
    """Run up to `days` days; report extinctions as they happen."""
    for _ in range(days):
        if stop(world):
            return True
        before = population(world)
        one_day(world)
        after = population(world)
        for kind in TURNS:
            if before[kind] and not after[kind]:
                print(f"day {world['day']}: the last {kind} is gone")
    return stop(world)


# --- output ----------------------------------------------------------------

def draw(world):
    top = world["rules"]["grass_max"]
    for y, row in enumerate(world["grass"]):
        line = ""
        for x, grass in enumerate(row):
            being = world["beings"].get((x, y))
            if being:
                line += SYMBOLS[being["kind"]]
            else:
                line += GRASS[-(-grass * (len(GRASS) - 1) // top)]
        print(f"|{line}|")


def summary(world):
    counts = population(world)
    weather, left = world["weather"]
    note = f", {weather} for {left} more day(s)" if left else ""
    return (f"day {world['day']}: {counts['rabbit']} rabbit(s), {counts['fox']} fox(es), "
            f"grass {sum(map(sum, world['grass']))}{note}")


def census(world):
    print(summary(world))
    for kind in TURNS:
        group = [b for b in world["beings"].values() if b["kind"] == kind]
        if group:
            energy = sum(b["energy"] for b in group) / len(group)
            oldest = max(b["age"] for b in group)
            print(f"  {kind}: mean energy {energy:.1f}, oldest {oldest}")
    for title in ("births", "deaths"):
        tally = world[title]
        if tally:
            print(f"  {title}: " + ", ".join(f"{n} {k}" for k, n in sorted(tally.items())))


def chart(world, columns=60):
    """One line per series, a character per day, scaled to its own peak."""
    recent = world["history"][-columns:]
    if not recent:
        print("no history yet")
        return
    for name, series in zip(("rabbit", "fox", "grass"), zip(*recent)):
        peak = max(series) or 1
        bars = "".join(BARS[v * (len(BARS) - 1) // peak] for v in series)
        print(f"{name:>6} {bars} peak {max(series)}")


# --- script ----------------------------------------------------------------

def need(condition, message):
    if not condition:
        raise ValueError(message)


def number(text, low=0, high=10_000):
    try:
        value = int(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a whole number") from None
    need(low <= value <= high, f"{value} is not between {low} and {high}")
    return value


def kind_name(text):
    need(text in SYMBOLS, f"unknown kind {text!r}")
    return text


def cell(world, x, y):
    return number(x, 0, world["width"] - 1), number(y, 0, world["height"] - 1)


def cmd_size(world, width, height):
    fresh = make_world(number(width, 3, 60), number(height, 3, 30), rules=world["rules"])
    fresh["random"] = world["random"]
    world.update(fresh)


def cmd_seed(world, seed):
    world["random"] = lcg(number(seed, 0, 2**31 - 1))


def cmd_set(world, name, value):
    need(name in world["rules"], f"no rule called {name!r}")
    world["rules"][name] = number(value, 1, 1000)
    if name == "grass_max":
        limit = world["rules"][name]
        world["grass"] = [[min(g, limit) for g in row] for row in world["grass"]]


def cmd_rules(world):
    for name, value in world["rules"].items():
        changed = "" if value == RULES[name] else f"  (was {RULES[name]})"
        print(f"  {name:<14}{value:>4}{changed}")


def cmd_put(world, kind, x, y):
    kind, position = kind_name(kind), cell(world, x, y)
    taken = world["beings"].get(position)
    need(not taken, f"cell {x},{y} already holds a {taken and taken['kind']}")
    add(world, kind, position)


def cmd_scatter(world, kind, count):
    kind, count = kind_name(kind), number(count, 1)
    cells = [(x, y) for y in range(world["height"]) for x in range(world["width"])]
    free = free_cells(world, cells)
    need(count <= len(free), f"only {len(free)} free cells")
    for position in shuffled(world, free)[:count]:
        add(world, kind, position)


def cmd_grow(world, percent):
    level = world["rules"]["grass_max"] * number(percent, 0, 100) // 100
    world["grass"] = [[level] * world["width"] for _ in range(world["height"])]


def set_weather(kind, world, days):
    world["weather"] = (kind, number(days, 1, 1000))


def cmd_step(world, days="1"):
    advance(world, number(days, 1, DAY_LIMIT))
    print(summary(world))


def cmd_until(world, kind, op, target):
    kind = kind_name(kind)
    need(op in COMPARE, f"unknown comparison {op!r}")
    target = number(target)
    reached = advance(world, DAY_LIMIT, lambda w: COMPARE[op](population(w)[kind], target))
    print(summary(world) if reached else f"gave up after {DAY_LIMIT} days")


def cmd_look(world, x, y):
    x, y = cell(world, x, y)
    being = world["beings"].get((x, y), {"kind": "nothing"})
    detail = ", ".join(f"{k} {v}" for k, v in being.items() if k != "kind")
    print(f"{x},{y}: grass {world['grass'][y][x]}, {being['kind']}"
          + (f" ({detail})" if detail else ""))


COMMANDS = {
    name[4:]: function for name, function in globals().items() if name.startswith("cmd_")
}
COMMANDS |= {
    "rain": partial(set_weather, "rain"),
    "drought": partial(set_weather, "drought"),
    "show": draw,
    "census": census,
    "chart": lambda world: chart(world),
}


def main():
    world = make_world()
    for line_number, line in enumerate(sys.stdin, 1):
        name, *args = line.split("//")[0].split() or [""]
        if not name:
            continue
        print(">", name, *args)
        try:
            if name not in COMMANDS:
                raise ValueError(f"unknown command {name!r}")
            run = COMMANDS[name]
            try:
                signature(run).bind(world, *args)
            except TypeError:
                raise ValueError(f"wrong arguments for {name}") from None
            run(world, *args)
        except ValueError as problem:
            print(f"  line {line_number}: {problem}")


if __name__ == "__main__":
    main()
