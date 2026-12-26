"""Workbench for Turing machines and cellular automata, as a command shell.

Built on cmd.Cmd, so "help" lists the commands and "help NAME" explains one.
Machines and grids are entered as blocks that end with a line "end".
"""

import cmd
import itertools
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field

BLANK = "_"
WILDCARD = "*"
MOVES = {"L": -1, "R": 1, "S": 0}
MAX_STEPS = 100_000
MAX_WIDTH = 120
NEIGHBOURS = [d for d in itertools.product((-1, 0, 1), repeat=2) if d != (0, 0)]


class WorkbenchError(Exception):
    pass


# --- Turing machines -------------------------------------------------------

@dataclass(frozen=True)
class Rule:
    write: str
    move: int
    target: str


@dataclass
class TuringMachine:
    """Rules read 'STATE SYMBOL -> WRITE MOVE STATE'; '*' matches any symbol."""

    start: str = ""
    halting: frozenset[str] = frozenset({"accept", "reject", "halt"})
    rules: dict[tuple[str, str], Rule] = field(default_factory=dict)

    RULE = re.compile(r"(\w+)\s+(\S)\s*->\s*(\S)\s+([LRS])\s+(\w+)")

    @classmethod
    def parse(cls, lines):
        machine = cls()
        for line in lines:
            if (found := cls.RULE.fullmatch(line)) is None:
                raise WorkbenchError(f"bad rule: {line}")
            state, symbol, write, move, target = found.groups()
            if (state, symbol) in machine.rules:
                raise WorkbenchError(f"two rules for state {state} reading {symbol}")
            machine.start = machine.start or state
            machine.rules[state, symbol] = Rule(write, MOVES[move], target)
        if not machine.rules:
            raise WorkbenchError("a machine needs at least one rule")
        return machine

    def unreachable(self):
        """States with rules that no path from the start state can enter."""
        successors = defaultdict(list)
        for (state, _), rule in self.rules.items():
            successors[state].append(rule.target)
        seen, stack = {self.start}, [self.start]
        while stack:
            for target in successors[stack.pop()]:
                if target not in seen:
                    seen.add(target)
                    stack.append(target)
        return [state for state in successors if state not in seen]

    def undefined_targets(self):
        known = {state for state, _ in self.rules} | self.halting
        targets = dict.fromkeys(rule.target for rule in self.rules.values())
        return [target for target in targets if target not in known]

    def configurations(self, word):
        """Yield the live configuration before the first and after every step."""
        config = Configuration(self.start, 0, dict(enumerate(word)))
        yield config
        while config.state not in self.halting:
            symbol = config.tape.get(config.head, BLANK)
            rule = self.rules.get((config.state, symbol)) or self.rules.get((config.state, WILDCARD))
            if rule is None:
                config.stuck_on = symbol
                return
            config.tape[config.head] = symbol if rule.write == WILDCARD else rule.write
            config.head += rule.move
            config.state = rule.target
            yield config


@dataclass
class Configuration:
    state: str
    head: int
    tape: dict[int, str]
    stuck_on: str | None = None

    def used(self):
        return [pos for pos, symbol in self.tape.items() if symbol != BLANK]

    def contents(self):
        cells = self.used()
        if not cells:
            return ""
        return "".join(self.tape.get(i, BLANK) for i in range(min(cells), max(cells) + 1))

    def __str__(self):
        cells = [*self.used(), self.head]
        parts = []
        for i in range(min(cells), max(cells) + 1):
            symbol = self.tape.get(i, BLANK)
            parts.append(f"[{symbol}]" if i == self.head else symbol)
        return f"{self.state:<8} {''.join(parts)}"


# --- Cellular automata -----------------------------------------------------

def elementary(rule, cells):
    """Yield generations of a one-dimensional automaton on a ring."""
    table = {pattern: rule >> code & 1
             for code, pattern in enumerate(itertools.product((0, 1), repeat=3))}
    while True:
        yield cells
        ring = (cells[-1], *cells, cells[0])
        cells = tuple(table[ring[i:i + 3]] for i in range(len(cells)))


@dataclass(frozen=True)
class LifeRule:
    """An outer-totalistic rule in B/S notation, e.g. B3/S23."""
    birth: frozenset[int]
    survival: frozenset[int]

    @classmethod
    def parse(cls, text):
        if (found := re.fullmatch(r"B([0-8]*)/S([0-8]*)", text, re.IGNORECASE)) is None:
            raise WorkbenchError(f"bad rule {text!r}, expected something like B3/S23")
        birth, survival = (frozenset(map(int, digits)) for digits in found.groups())
        if 0 in birth:
            raise WorkbenchError("B0 rules would fill the infinite plane")
        return cls(birth, survival)

    def step(self, live):
        counts = Counter((r + dr, c + dc) for r, c in live for dr, dc in NEIGHBOURS)
        born = {cell for cell, n in counts.items() if n in self.birth and cell not in live}
        return frozenset(born | {cell for cell in live if counts[cell] in self.survival})


def bounds(live):
    rows, cols = zip(*live)
    return min(rows), min(cols), max(rows), max(cols)


def draw(live):
    if not live:
        return ["(empty)"]
    top, left, bottom, right = bounds(live)
    return ["".join("#" if (r, c) in live else "." for c in range(left, right + 1))
            for r in range(top, bottom + 1)]


def normalise(live):
    """Return the pattern moved to the origin together with its old corner."""
    if not live:
        return live, (0, 0)
    top, left, *_ = bounds(live)
    return frozenset((r - top, c - left) for r, c in live), (top, left)


def classify(rule, live, limit):
    """Describe the long-term behaviour of a pattern."""
    seen = {}
    for generation in range(limit + 1):
        if not live:
            return f"dies out at generation {generation}"
        shape, corner = normalise(live)
        if shape in seen:
            first, old = seen[shape]
            period = generation - first
            shift = (corner[0] - old[0], corner[1] - old[1])
            settled = f" after {first} generation(s)" if first else ""
            if shift != (0, 0):
                return f"spaceship, period {period}, moves {shift}{settled}"
            return ("still life" if period == 1 else f"oscillator, period {period}") + settled
        seen[shape] = generation, corner
        live = rule.step(live)
    return f"undecided after {limit} generations, population {len(live)}"


# --- Command shell ---------------------------------------------------------

def number(text, low, high):
    if re.fullmatch(r"-?\d{1,9}", text) and low <= int(text) <= high:
        return int(text)
    raise WorkbenchError(f"expected a number from {low} to {high}, got {text!r}")


class Shell(cmd.Cmd):
    prompt = ""
    use_rawinput = False
    doc_header = "Commands"

    def __init__(self):
        super().__init__(stdin=sys.stdin, stdout=sys.stdout)
        self.machines = {}
        self.grids = {}

    def precmd(self, line):
        if line == "EOF":  # cmd's way of announcing the end of input
            return "quit"
        line = line.partition("//")[0].strip()
        if line:
            print(f"> {line}")
        return line

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except WorkbenchError as error:
            print(f"  error: {error}")

    def emptyline(self):
        """Blank lines do nothing (cmd would repeat the last command)."""

    def default(self, line):
        raise WorkbenchError(f"unknown command {line.split()[0]!r}")

    def _block(self):
        """Read the non-blank lines up to 'end' (or the end of the input)."""
        lines = map(str.strip, self.stdin)
        return [line for line in itertools.takewhile(lambda line: line != "end", lines) if line]

    @staticmethod
    def _words(arg, low, high, usage):
        words = arg.split()
        if not low <= len(words) <= high:
            raise WorkbenchError(f"usage: {usage}")
        return words

    @staticmethod
    def _find(table, name, what):
        if name not in table:
            raise WorkbenchError(f"no {what} called {name!r}")
        return table[name]

    def do_machine(self, arg):
        """machine NAME, then rules 'STATE SYMBOL -> WRITE L|R|S STATE', then end"""
        body = self._block()
        [name] = self._words(arg, 1, 1, "machine NAME")
        machine = self.machines[name] = TuringMachine.parse(body)
        print(f"  {name}: {len(machine.rules)} rules, starts in {machine.start}")
        for label, states in (("unreachable", machine.unreachable()),
                              ("undefined", machine.undefined_targets())):
            if states:
                print(f"  warning: {label} state(s) {', '.join(states)}")

    def do_run(self, arg):
        """run MACHINE [WORD] [STEPS]: run silently and report the outcome"""
        self._simulate(arg, "run", trace=False)

    def do_trace(self, arg):
        """trace MACHINE [WORD] [STEPS]: like run, but print every configuration"""
        self._simulate(arg, "trace", trace=True)

    def _simulate(self, arg, verb, trace):
        name, *rest = self._words(arg, 1, 3, f"{verb} MACHINE [WORD] [STEPS]")
        word, steps = rest + ["", "1000"][len(rest):]
        machine = self._find(self.machines, name, "machine")
        limit = number(steps, 1, MAX_STEPS)
        for step, config in enumerate(itertools.islice(machine.configurations(word), limit + 1)):
            if trace:
                print(f"  {step:>4} {config}")
        if config.stuck_on is not None:
            outcome = f"stuck in {config.state} reading {config.stuck_on}"
        elif config.state in machine.halting:
            outcome = f"{config.state}s"
        else:
            outcome = "still running"
        ones = Counter(config.tape.values())["1"]
        print(f"  {outcome} after {step} step(s), tape '{config.contents()}', {ones} one(s)")

    def do_rule(self, arg):
        """rule NUMBER WIDTH GENERATIONS [CELLS]: elementary automaton on a ring"""
        words = self._words(arg, 3, 4, "rule NUMBER WIDTH GENERATIONS [CELLS]")
        rule = number(words[0], 0, 255)
        width = number(words[1], 1, MAX_WIDTH)
        generations = number(words[2], 1, 200)
        if len(words) == 4:
            if set(words[3]) - set("01") or len(words[3]) > width:
                raise WorkbenchError("cells must be 0s and 1s that fit the width")
            cells = tuple(map(int, words[3].center(width, "0")))
        else:
            cells = tuple(int(i == width // 2) for i in range(width))
        for row in itertools.islice(elementary(rule, cells), generations):
            print("  " + "".join(".#"[cell] for cell in row))

    def do_grid(self, arg):
        """grid NAME, then rows of '#' and '.', then end"""
        body = self._block()
        [name] = self._words(arg, 1, 1, "grid NAME")
        if bad := sorted(set("".join(body)) - set("#.")):
            raise WorkbenchError(f"unexpected {bad[0]!r} in grid")
        self.grids[name] = frozenset(
            (r, c) for r, row in enumerate(body) for c, cell in enumerate(row) if cell == "#")
        print(f"  {name}: population {len(self.grids[name])}")

    def do_life(self, arg):
        """life GRID GENERATIONS [RULE]: evolve a grid and draw the result"""
        name, count, *rule = self._words(arg, 2, 3, "life GRID GENERATIONS [RULE]")
        live = self._find(self.grids, name, "grid")
        life = LifeRule.parse(*rule or ["B3/S23"])
        populations = [len(live)]
        for _ in range(number(count, 0, 1000)):
            live = life.step(live)
            populations.append(len(live))
        tail = populations[-12:]
        print(f"  population {'... ' if len(tail) < len(populations) else ''}{' '.join(map(str, tail))}")
        for row in draw(live):
            print(f"    {row}")

    def do_classify(self, arg):
        """classify GRID [RULE]: detect still lifes, oscillators and spaceships"""
        name, *rule = self._words(arg, 1, 2, "classify GRID [RULE]")
        live = self._find(self.grids, name, "grid")
        print(f"  {classify(LifeRule.parse(*rule or ['B3/S23']), live, 200)}")

    def do_quit(self, arg):
        """quit: stop reading commands"""
        return True


if __name__ == "__main__":
    Shell().cmdloop()
