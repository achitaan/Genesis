"""Theatre lighting patch and cue sheet.

    fixture TYPE CHANNELS WATTS          define a fixture type
    patch UNIT TYPE UNIVERSE.ADDRESS CIRCUIT
    circuit NAME AMPS                    supply circuit rating
    group NAME UNIT...
    cue NUMBER FADE_SECONDS LABEL...
    set UNIT-or-GROUP LEVEL              level 0-100, within the last cue

Levels track: a unit keeps its level until a later cue changes it.
"""
import sys
from decimal import Decimal, InvalidOperation

VOLTS = 230
UNIVERSE_SIZE = 512
HEADROOM = 0.8


class PatchError(ValueError):
    pass


def parse_int(text, what, low, high):
    if not (text.isascii() and text.isdigit()):
        raise PatchError(f"{what} must be a whole number, got '{text}'")
    value = int(text)
    if not low <= value <= high:
        raise PatchError(f"{what} {value} outside {low}-{high}")
    return value


def parse_decimal(text, what):
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise PatchError(f"{what} '{text}' is not a number") from None
    if not value.is_finite() or value < 0:
        raise PatchError(f"{what} must be zero or more")
    return value


class Show:
    def __init__(self):
        self.types = {}      # name -> (channels, watts)
        self.units = {}      # unit -> dict
        self.circuits = {}   # name -> amps
        self.groups = {}     # name -> list of units
        self.cues = {}       # number -> dict
        self.current = None

    def add_fixture(self, name, channels, watts):
        if name in self.types:
            raise PatchError(f"fixture type {name} already defined")
        self.types[name] = (parse_int(channels, "channel count", 1, 64),
                            parse_int(watts, "wattage", 1, 10000))

    def add_circuit(self, name, amps):
        self.circuits[name] = parse_int(amps, "amps", 1, 125)

    def add_patch(self, unit, kind, address, circuit):
        if unit in self.units:
            raise PatchError(f"unit {unit} is already patched")
        if kind not in self.types:
            raise PatchError(f"unknown fixture type {kind}")
        if circuit not in self.circuits:
            raise PatchError(f"unknown circuit {circuit}")
        universe_text, dot, start_text = address.partition(".")
        if not dot:
            raise PatchError(f"address '{address}' should be U.A")
        universe = parse_int(universe_text, "universe", 1, 16)
        start = parse_int(start_text, "address", 1, UNIVERSE_SIZE)
        end = start + self.types[kind][0] - 1
        if end > UNIVERSE_SIZE:
            raise PatchError(f"unit {unit} runs past channel {UNIVERSE_SIZE}")
        for other, data in self.units.items():
            if (data["universe"] == universe
                    and start <= data["end"] and data["start"] <= end):
                raise PatchError(f"unit {unit} overlaps unit {other}")
        self.units[unit] = {"type": kind, "universe": universe,
                            "start": start, "end": end, "circuit": circuit}

    def add_group(self, name, *members):
        if not members:
            raise PatchError("a group needs at least one unit")
        if name in self.units:
            raise PatchError(f"{name} is already a unit number")
        missing = [m for m in members if m not in self.units]
        if missing:
            raise PatchError(f"unpatched unit(s) {', '.join(missing)}")
        self.groups[name] = list(dict.fromkeys(members))

    def add_cue(self, number, fade, *label):
        self.current = None
        key = parse_decimal(number, "cue number")
        if key in self.cues:
            raise PatchError(f"cue {number} already exists")
        self.current = {"fade": parse_decimal(fade, "fade time"),
                        "label": " ".join(label), "changes": {}}
        self.cues[key] = self.current

    def set_level(self, target, level):
        if self.current is None:
            raise PatchError("set without a valid cue")
        if target in self.groups:
            members = self.groups[target]
        elif target in self.units:
            members = [target]
        else:
            raise PatchError(f"no unit or group called {target}")
        value = parse_int(level, "level", 0, 100)
        for unit in members:
            self.current["changes"][unit] = value

    def watts(self, unit):
        return self.types[self.units[unit]["type"]][1]

    def states(self):
        """Yield (number, cue, levels) in cue order, tracking changes."""
        levels = dict.fromkeys(self.units, 0)
        for number in sorted(self.cues):
            cue = self.cues[number]
            levels = {**levels, **cue["changes"]}
            yield number, cue, levels


COMMANDS = {
    "fixture": (Show.add_fixture, 3, 3),
    "circuit": (Show.add_circuit, 2, 2),
    "patch": (Show.add_patch, 4, 4),
    "group": (Show.add_group, 1, None),
    "cue": (Show.add_cue, 2, None),
    "set": (Show.set_level, 2, 2),
}


def read_show(lines):
    show = Show()
    problems = []
    for number, line in enumerate(lines, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        name, args = words[0], words[1:]
        try:
            if name not in COMMANDS:
                raise PatchError(f"unknown command '{name}'")
            handler, low, high = COMMANDS[name]
            if len(args) < low or (high is not None and len(args) > high):
                raise PatchError(f"wrong number of arguments for {name}")
            handler(show, *args)
        except PatchError as error:
            problems.append(f"line {number}: {error}")
    return show, problems


def print_patch(show):
    print("PATCH SHEET")
    ordered = sorted(show.units.items(),
                     key=lambda kv: (kv[1]["universe"], kv[1]["start"]))
    for unit, data in ordered:
        print(f"  {data['universe']}.{data['start']:03}-{data['end']:03}  "
              f"unit {unit:<4} {data['type']:<10} {data['circuit']}")
    for universe in sorted({d["universe"] for d in show.units.values()}):
        used = sum(d["end"] - d["start"] + 1 for d in show.units.values()
                   if d["universe"] == universe)
        print(f"  universe {universe}: {used}/{UNIVERSE_SIZE} channels used")


def print_loads(show):
    print("\nCIRCUIT LOADS (everything at full)")
    for circuit, amps in sorted(show.circuits.items()):
        watts = sum(show.watts(u) for u, d in show.units.items()
                    if d["circuit"] == circuit)
        current = watts / VOLTS
        if current > amps:
            status = "OVERLOAD"
        elif current > amps * HEADROOM:
            status = "near limit"
        else:
            status = "ok"
        print(f"  {circuit:<6} {watts:6} W {current:6.1f} A of {amps:3} A  {status}")


def print_cues(show):
    print("\nCUE SHEET")
    previous = dict.fromkeys(show.units, 0)
    peak = (0, None)
    running = Decimal(0)
    for number, cue, levels in show.states():
        up = [u for u in levels if levels[u] > previous[u]]
        down = [u for u in levels if levels[u] < previous[u]]
        power = sum(show.watts(u) * levels[u] / 100 for u in levels)
        print(f"  Q{number} ({cue['fade']}s) {cue['label'] or '-'}")
        for title, units in (("up", up), ("down", down)):
            if units:
                detail = ", ".join(f"{u}@{levels[u]}" for u in units)
                print(f"      {title:<4} {detail}")
        if not up and not down:
            print("      (no change)")
        print(f"      load {power / 1000:.2f} kW")
        if power > peak[0]:
            peak = (power, number)
        running += cue["fade"]
        previous = levels
    if peak[1] is not None:
        print(f"  peak {peak[0] / 1000:.2f} kW in Q{peak[1]}; "
              f"total fade time {running}s")
    dark = [u for u in show.units
            if not any(c["changes"].get(u) for c in show.cues.values())]
    if dark:
        print(f"  never lit: {', '.join(dark)}")
    if any(previous.values()):
        print("  warning: the last cue leaves lights on")


def main():
    show, problems = read_show(sys.stdin)
    for problem in problems:
        print(problem)
    if problems:
        print()
    if not show.units:
        print("nothing patched")
        return
    print_patch(show)
    print_loads(show)
    print_cues(show)


if __name__ == "__main__":
    main()
