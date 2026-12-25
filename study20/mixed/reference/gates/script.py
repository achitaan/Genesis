"""Test scripts: reading them and running them against a circuit."""
from circuit import Simulation
from tokens import Cursor, Fault, split_line

MAX_COUNT = 1000000


class Script:
    def __init__(self):
        self.watched = []
        self.actions = []


def read_script(text, circuit):
    """Read a script; raises Fault for the first faulty line."""
    script = Script()
    for number, line in enumerate(text.split("\n"), 1):
        try:
            tokens = split_line(line)
            if tokens:
                read_statement(script, Cursor(tokens), number, circuit)
        except Fault:
            raise Fault(number) from None
    return script


def read_statement(script, cursor, line, circuit):
    keyword = cursor.name()
    if keyword == "watch" and not script.actions:
        read_watch(script, cursor, circuit)
    elif keyword in ("set", "expect"):
        pairs = read_values(cursor, circuit)
        if keyword == "set" and any(slot not in circuit.inputs for _, slot, _ in pairs):
            raise Fault
        script.actions.append((keyword, line, pairs))
    elif keyword == "step":
        count = 1 if cursor.at_end() else cursor.number(1, MAX_COUNT)
        script.actions.append((keyword, line, count))
    else:
        raise Fault
    cursor.finish()


def read_path(cursor, circuit):
    parts = [cursor.name()]
    while cursor.accept("."):
        parts.append(cursor.name())
    path = ".".join(parts)
    if path not in circuit.slots:
        raise Fault
    return path


def read_watch(script, cursor, circuit):
    while True:
        path = read_path(cursor, circuit)
        if path in script.watched:
            raise Fault
        script.watched.append(path)
        if cursor.at_end():
            return


def read_values(cursor, circuit):
    pairs = []
    while True:
        path = read_path(cursor, circuit)
        cursor.expect("=")
        slot = circuit.slots[path]
        value = cursor.number(0, (1 << circuit.widths[slot]) - 1)
        pairs.append((path, slot, value))
        if cursor.at_end():
            return pairs


class Run:
    """The outcome of a script: recorded rows, checks and failures."""

    def __init__(self, circuit, script):
        self.simulation = Simulation(circuit)
        self.paths = script.watched or circuit.port_names()
        self.slots = [circuit.slots[path] for path in self.paths]
        self.widths = [circuit.widths[slot] for slot in self.slots]
        self.rows = []
        self.checks = 0
        self.failures = []
        for action, line, detail in script.actions:
            if action == "set":
                for _, slot, value in detail:
                    self.simulation.values[slot] = value
            elif action == "step":
                self.step(detail)
            else:
                self.expect(line, detail)

    def step(self, count):
        simulation, slots = self.simulation, self.slots
        for _ in range(count):
            simulation.settle()
            values = simulation.values
            self.rows.append([values[slot] for slot in slots])
            simulation.clock()

    def expect(self, line, pairs):
        self.simulation.settle()
        for path, slot, wanted in pairs:
            self.checks += 1
            found = self.simulation.values[slot]
            if found != wanted:
                self.failures.append(f"line {line} cycle {len(self.rows)}: "
                                     f"{path} is {found}, expected {wanted}")

    def summary(self):
        counts = (f"cycles {len(self.rows)}, checks {self.checks}, "
                  f"failed {len(self.failures)}")
        return self.failures + [counts]
