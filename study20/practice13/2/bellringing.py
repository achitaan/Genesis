"""Change ringing: proves methods and touches for church bells.

Methods are written in place notation: 'x' or '-' swaps every pair, digits
name the places in which bells stay put, '.' separates changes.  A block
starting with '&' is rung forwards and then backwards, and ',' joins blocks.

    method Plain Bob on 6 = &x1x1x1,2
    bob 4                          changes used at the lead end instead
    single 234
    lead Plain Bob                 print one plain lead with the treble's path
    course Plain Bob               lead ends, length and truth of the course
    touch Plain Bob = (ppb) x3     p plain, b bob, s single; whole touch x N
    music = 56* *56 *5?6           row patterns to count in later touches

Bells above nine are written 0, E and T.
"""

import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field

BELLS = "1234567890ET"
STAGES = {4: "Minimus", 5: "Doubles", 6: "Minor", 7: "Triples", 8: "Major",
          9: "Caters", 10: "Royal", 11: "Cinques", 12: "Maximus"}
MAX_CHANGES = 6000

Row = tuple[int, ...]       # the bell (from 0) in each position
Change = tuple[int, ...]    # the position which each position takes its bell from


class RingingError(Exception):
    pass


def rounds(stage: int) -> Row:
    return tuple(range(stage))


def spell(row: Row) -> str:
    return "".join(BELLS[bell] for bell in row)


def ring(row: Row, change: Change) -> Row:
    return tuple(row[position] for position in change)


# ----------------------------------------------------------- place notation

def parse_change(text: str, stage: int) -> Change:
    """Turn one change such as 'x' or '14' into a permutation of positions.

    Outside places may be left out when they can be deduced: on six bells
    '2' means 12 and '4' means 14, as otherwise the outer bells could not
    swap in pairs.
    """
    if text in ("x", "-"):
        if stage % 2:
            raise RingingError(f"'{text}' cannot be rung on {stage} bells")
        places: list[int] = []
    else:
        places = [BELLS.index(symbol) for symbol in text]
        if places != sorted(set(places)):
            raise RingingError(f"places in '{text}' must increase")
        if places[-1] >= stage:
            raise RingingError(f"'{text}' has a place beyond bell {BELLS[stage - 1]}")
        if places[0] % 2:
            places.insert(0, 0)
        if (stage - 1 - places[-1]) % 2:
            places.append(stage - 1)

    change = list(range(stage))
    position = 0
    while position < stage:
        if position in places:
            position += 1
        elif position + 1 < stage and position + 1 not in places:
            change[position], change[position + 1] = position + 1, position
            position += 2
        else:
            raise RingingError(f"'{text}' leaves bell {BELLS[position]} without a partner")
    return tuple(change)


def parse_block(text: str, stage: int) -> list[Change]:
    symmetric = text.startswith("&")
    body = text.removeprefix("&")
    parts = re.findall(rf"[x-]|[{BELLS}]+|\.", body)
    if "".join(parts) != body or not body:
        raise RingingError(f"bad place notation '{text}'")
    changes = [parse_change(part, stage) for part in parts if part != "."]
    if not changes:
        raise RingingError(f"no changes in '{text}'")
    if symmetric:
        changes += changes[-2::-1]
    return changes


def parse_notation(text: str, stage: int) -> list[Change]:
    compact = "".join(text.split())
    return [change for block in compact.split(",") for change in parse_block(block, stage)]


# ------------------------------------------------------------------ methods

@dataclass
class Method:
    name: str
    stage: int
    lead: list[Change]
    calls: dict[str, Change] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return f"{self.name} {STAGES[self.stage]}"

    def lead_changes(self, call: str) -> list[Change]:
        """The changes of one lead; a call replaces the last of them."""
        if call == "p":
            return self.lead
        if call not in self.calls:
            wanted = "bob" if call == "b" else "single"
            raise RingingError(f"no {wanted} is defined for {self.title}")
        return [*self.lead[:-1], self.calls[call]]

    def ring_lead(self, start: Row, call: str = "p") -> list[Row]:
        """The rows of a lead, without the starting row."""
        rows = []
        row = start
        for change in self.lead_changes(call):
            row = ring(row, change)
            rows.append(row)
        return rows


@dataclass
class Touch:
    """What came out of ringing a sequence of leads from rounds."""

    rows: list[Row]
    lead_ends: list[tuple[str, Row]]
    came_round: bool
    unused_calls: int

    def repeated(self) -> dict[Row, list[int]]:
        """Rows rung more than once, with the change numbers of each."""
        seen = defaultdict(list)
        for number, row in enumerate(self.rows, 1):
            seen[row].append(number)
        return {row: numbers for row, numbers in seen.items() if len(numbers) > 1}


def ring_touch(method: Method, calls: str) -> Touch:
    """Ring the calls in order, stopping as soon as rounds comes up."""
    home = rounds(method.stage)
    rows: list[Row] = []
    lead_ends = []
    row = home
    for index, call in enumerate(calls):
        lead = method.ring_lead(row, call)
        if home in lead:
            finish = lead.index(home) + 1
            rows += lead[:finish]
            lead_ends.append((call, home))
            return Touch(rows, lead_ends, True, len(calls) - index - 1)
        rows += lead
        if len(rows) > MAX_CHANGES:
            raise RingingError(f"stopped after {MAX_CHANGES} changes")
        row = lead[-1]
        lead_ends.append((call, row))
    return Touch(rows, lead_ends, False, 0)


def cycles(row: Row) -> str:
    """Describe a lead end as the cycles in which bells follow each other."""
    remaining = set(row)
    found = []
    while remaining:
        bell = start = min(remaining)
        cycle = []
        while True:
            cycle.append(bell)
            remaining.discard(bell)
            bell = row[bell]
            if bell == start:
                break
        found.append(f"({spell(tuple(cycle))})")
    return "".join(found)


# ----------------------------------------------------------------- commands

class Tower:
    """Keeps the known methods and carries out the commands."""

    def __init__(self) -> None:
        self.methods: dict[str, Method] = {}
        self.latest: Method | None = None
        self.music: list[str] = []

    def execute(self, line: str) -> None:
        keyword, _, rest = line.partition(" ")
        handlers = {
            "method": self.define_method,
            "bob": lambda text: self.define_call("b", text),
            "single": lambda text: self.define_call("s", text),
            "music": self.choose_music,
            "lead": self.show_lead,
            "course": self.show_course,
            "touch": self.show_touch,
        }
        if keyword not in handlers:
            raise RingingError(f"unknown command '{keyword}'")
        handlers[keyword](rest.strip())

    def find(self, name: str) -> Method:
        if name not in self.methods:
            raise RingingError(f"unknown method '{name}'")
        return self.methods[name]

    def define_method(self, text: str) -> None:
        # A faulty method must not leave its bobs to the one before it.
        self.latest = None
        match = re.fullmatch(r"(.+?) on (\d+) = (.+)", text)
        if not match:
            raise RingingError("write 'method NAME on BELLS = NOTATION'")
        name, stage = match[1], int(match[2])
        if stage not in STAGES:
            raise RingingError(f"methods need from 4 to 12 bells, not {stage}")
        if name in self.methods:
            raise RingingError(f"method '{name}' is already defined")
        self.latest = Method(name, stage, parse_notation(match[3], stage))
        self.methods[name] = self.latest

    def define_call(self, call: str, text: str) -> None:
        if self.latest is None:
            raise RingingError("a call must follow a correct method")
        changes = parse_notation(text, self.latest.stage)
        if len(changes) != 1:
            raise RingingError("a call must be a single change")
        self.latest.calls[call] = changes[0]

    def choose_music(self, text: str) -> None:
        patterns = text.removeprefix("=").split()
        for pattern in patterns:
            if not re.fullmatch(rf"[{BELLS}?*]+", pattern) or pattern.count("*") > 1:
                raise RingingError(f"bad music pattern '{pattern}'")
        self.music = patterns

    def show_lead(self, name: str) -> None:
        method = self.find(name)
        print(f"{method.title}, {len(method.lead)} changes to a lead")
        start = rounds(method.stage)
        previous = 0
        print(f"  {spell(start)}  *")
        lead = method.ring_lead(start)
        for row in lead:
            place = row.index(0)
            mark = "\\" if place > previous else "/" if place < previous else "|"
            print(f"  {spell(row)}  {' ' * place}{mark}")
            previous = place
        print(f"lead end moves the bells {cycles(lead[-1])}")

    def show_course(self, name: str) -> None:
        method = self.find(name)
        home = rounds(method.stage)
        row, leads = method.ring_lead(home)[-1], 1
        while row != home:
            row, leads = method.ring_lead(row)[-1], leads + 1
        print(f"{method.title}, plain course of {leads} leads")
        self.report(method, ring_touch(method, "p" * leads))

    def show_touch(self, text: str) -> None:
        match = re.fullmatch(r"(.+?) = \(?([pbs ]+)\)?(?: *x(\d+))?", text)
        if not match:
            raise RingingError("write 'touch NAME = CALLS' or 'touch NAME = (CALLS) xN'")
        method = self.find(match[1])
        repeats = int(match[3] or 1)
        calls = match[2].replace(" ", "")
        if len(calls) * repeats * len(method.lead) > MAX_CHANGES:
            raise RingingError(f"a touch may have at most {MAX_CHANGES} changes")
        if not calls or not repeats:
            raise RingingError("the touch has no leads")
        touch = ring_touch(method, calls * repeats)
        print(f"{method.title}, touch {calls}" + (f" x{repeats}" if repeats > 1 else ""))
        self.report(method, touch)

    def report(self, method: Method, touch: Touch) -> None:
        names = {"p": " ", "b": "-", "s": "s"}
        for call, row in touch.lead_ends:
            print(f"  {names[call]} {spell(row)}")

        repeated = touch.repeated()
        truth = "FALSE" if repeated else "true"
        ending = "comes round" if touch.came_round else "does not come round"
        print(f"{len(touch.rows)} changes, {truth}, {ending}")
        if touch.unused_calls:
            print(f"rounds came early, {touch.unused_calls} leads not rung")
        if repeated:
            # Repeats usually come in long runs, one example is enough.
            row, numbers = next(iter(repeated.items()))
            listed = " and ".join(map(str, numbers))
            print(f"{len(repeated)} rows repeat, first {spell(row)} at changes {listed}")
        self.report_backstrokes(touch)
        self.report_music(touch)

    def report_backstrokes(self, touch: Touch) -> None:
        tenor = len(touch.rows[0]) - 1
        behind = sum(row[-1] == tenor for row in touch.rows)
        leads = Counter(row[0] for row in touch.rows)
        busiest, count = max(leads.items(), key=lambda item: (item[1], -item[0]))
        print(f"tenor behind {behind} times, bell {BELLS[busiest]} leads most ({count})")

    def report_music(self, touch: Touch) -> None:
        spelled = [spell(row) for row in touch.rows]
        for pattern in self.music:
            regex = re.compile(pattern.replace("?", ".").replace("*", ".*"))
            print(f"music {pattern}: {sum(bool(regex.fullmatch(row)) for row in spelled)}")


def main() -> None:
    tower = Tower()
    errors = 0
    for number, raw in enumerate(sys.stdin, 1):
        line = " ".join(raw.partition("#")[0].split())
        if not line:
            continue
        try:
            tower.execute(line)
        except RingingError as error:
            errors += 1
            print(f"line {number}: {error}")
    print(f"{len(tower.methods)} methods, {errors} errors")


if __name__ == "__main__":
    main()
