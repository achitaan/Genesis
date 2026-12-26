"""Event-driven simulator for small logic circuits.

Input:

    input  a b              circuit inputs, all 0 at the start
    gate   s xor a b @2     output name, kind, inputs, delay (default 1)
    dff    q d clk          flip-flop: q copies d when clk rises
    macro  NAME x y -> s c  ... body lines ... endmacro
    use    NAME u1 a b -> s c
    probe  s c              signals to draw
    bus    total = c s      signals shown together as a number, high bit first
    truth  s c              print a truth table over the inputs
    run    40               simulate the stimuli below, up to the given time
    at     5 a=1 b=0        a stimulus (must come before 'run')
    clock  clk 10           a square wave with this period

Signals have the values 0, 1 or x (not known yet).
"""

import heapq
import itertools
import sys
from collections import defaultdict, deque

X = "x"
KINDS = {
    "and": (2, None), "or": (2, None), "nand": (2, None), "nor": (2, None),
    "xor": (2, None), "xnor": (2, None), "not": (1, 1), "buf": (1, 1),
    "mux": (3, 3),
}


class NetlistError(Exception):
    pass


def evaluate(kind, values):
    """Value of a gate; x only comes out when the known inputs do not decide."""
    match kind:
        case "not":
            return negate(values[0])
        case "buf":
            return values[0]
        case "nand" | "nor" | "xnor":
            plain = {"nand": "and", "nor": "or", "xnor": "xor"}[kind]
            return negate(evaluate(plain, values))
        case "and":
            if 0 in values:
                return 0
            return X if X in values else 1
        case "or":
            if 1 in values:
                return 1
            return X if X in values else 0
        case "xor":
            return X if X in values else sum(values) % 2
        case "mux":
            select, low, high = values
            if select == X:
                return low if low == high else X
            return high if select else low
    raise AssertionError(kind)


def negate(value):
    return X if value == X else 1 - value


class Gate:
    def __init__(self, output, kind, inputs, delay):
        self.output, self.kind, self.inputs, self.delay = output, kind, inputs, delay


class Circuit:
    def __init__(self):
        self.inputs = []
        self.drivers = {}                   # output name -> Gate
        self.readers = defaultdict(list)    # signal name -> gates that use it

    def add_input(self, name):
        if name in self.inputs or name in self.drivers:
            raise NetlistError(f"{name} is already driven")
        self.inputs.append(name)

    def add_gate(self, output, kind, inputs, delay=1):
        if output in self.drivers or output in self.inputs:
            raise NetlistError(f"{output} is already driven")
        if kind != "dff":
            if kind not in KINDS:
                raise NetlistError(f"unknown gate kind {kind}")
            least, most = KINDS[kind]
            if len(inputs) < least or (most and len(inputs) > most):
                raise NetlistError(f"{kind} cannot have {len(inputs)} input(s)")
        gate = Gate(output, kind, tuple(inputs), delay)
        self.drivers[output] = gate
        for name in dict.fromkeys(gate.inputs):
            self.readers[name].append(gate)

    def undriven(self):
        return [name for name in self.readers
                if name not in self.drivers and name not in self.inputs]

    def check_signals(self, names):
        for name in names:
            if name not in self.drivers and name not in self.inputs:
                raise NetlistError(f"there is no signal {name}")

    def levels(self, wanted):
        """Gates needed for the wanted signals, inputs first (Kahn's algorithm)."""
        needed, todo = set(), list(wanted)
        while todo:
            name = todo.pop()
            if name in self.drivers and name not in needed:
                if self.drivers[name].kind == "dff":
                    raise NetlistError(f"{name} is a flip-flop, so it depends on the past")
                needed.add(name)
                todo.extend(self.drivers[name].inputs)
        missing = {name: sum(i in needed for i in set(self.drivers[name].inputs))
                   for name in needed}
        ready = deque(sorted(name for name in needed if not missing[name]))
        order = []
        while ready:
            name = ready.popleft()
            order.append(self.drivers[name])
            for gate in self.readers[name]:
                if gate.output in needed:
                    missing[gate.output] -= 1
                    if not missing[gate.output]:
                        ready.append(gate.output)
        if len(order) < len(needed):
            loop = sorted(name for name in needed if missing[name])
            raise NetlistError("feedback through " + ", ".join(loop))
        return order

    def longest_path(self, order):
        arrival = defaultdict(int)
        for gate in order:
            arrival[gate.output] = gate.delay + max(arrival[i] for i in gate.inputs)
        return max(arrival.values(), default=0)


def simulate(circuit, stimuli, stop):
    """Run to the stop time; return {signal: [(time, value), ...]} of changes.

    Delays are inertial: a gate that changes its mind before its output has
    moved cancels the earlier change.
    """
    values = {name: 0 for name in circuit.inputs}
    values.update((name, X) for name in circuit.drivers)
    history = {name: [(0, value)] for name, value in values.items()}
    ticket = itertools.count()
    pending = {}                            # output -> (ticket, value) on its way
    queue = []

    def schedule(time, name, value):
        number = next(ticket)
        if name in circuit.drivers:
            if name in pending and pending[name][1] == value:
                return
            pending[name] = number, value
        heapq.heappush(queue, (time, number, name, value))

    for time, name, value in stimuli:
        schedule(time, name, value)
    for gate in circuit.drivers.values():
        if gate.kind == "dff":
            schedule(0, gate.output, 0)     # flip-flops wake up cleared
        else:
            schedule(gate.delay, gate.output,
                     evaluate(gate.kind, [values.get(i, X) for i in gate.inputs]))

    events = 0
    while queue and queue[0][0] <= stop:
        now = queue[0][0]
        changed = {}
        while queue and queue[0][0] == now:
            _, number, name, value = heapq.heappop(queue)
            if name in circuit.drivers:
                if name not in pending or pending[name][0] != number:
                    continue
                del pending[name]
            if values[name] != value:
                changed.setdefault(name, values[name])
                values[name] = value
        for name in changed:
            events += 1
            history[name].append((now, values[name]))
        touched = dict.fromkeys(g for name in changed for g in circuit.readers[name])
        for gate in touched:
            if gate.kind == "dff":
                data, clock = gate.inputs
                if clock in changed and changed[clock] == 0 and values[clock] == 1:
                    # data that moves at this very instant arrives too late
                    schedule(now + gate.delay, gate.output,
                             changed.get(data, values.get(data, X)))
            else:
                schedule(now + gate.delay, gate.output,
                         evaluate(gate.kind, [values.get(i, X) for i in gate.inputs]))
    return history, events


def value_at(changes, time):
    result = X
    for when, value in changes:
        if when > time:
            break
        result = value
    return result


class Session:
    def __init__(self):
        self.circuit = Circuit()
        self.macros = {}
        self.recording = None               # (name, ins, outs, body) of an open macro
        self.stimuli = []
        self.clocks = []
        self.probes = []
        self.buses = {}

    def feed(self, line):
        words = line.split()
        if self.recording is not None and words[0] != "endmacro":
            self.recording[3].append(words)
            return
        self.statement(words)

    def statement(self, words):
        match words:
            case ["input", *names] if names:
                for name in names:
                    self.circuit.add_input(name)
            case ["gate", output, kind, *inputs]:
                delay = 1
                if inputs and inputs[-1].startswith("@"):
                    delay = self.whole(inputs.pop()[1:])
                self.circuit.add_gate(output, kind, inputs, delay)
            case ["dff", q, d, clk]:
                self.circuit.add_gate(q, "dff", [d, clk])
            case ["macro", name, *ports] if "->" in ports:
                cut = ports.index("->")
                self.recording = (name, ports[:cut], ports[cut + 1:], [])
            case ["endmacro"] if self.recording:
                name, *rest = self.recording
                self.macros[name], self.recording = rest, None
            case ["use", name, instance, *wires] if "->" in wires:
                self.expand(name, instance, wires)
            case ["probe", *names]:
                self.circuit.check_signals(names)
                self.probes += names
            case ["bus", name, "=", *bits] if bits:
                self.circuit.check_signals(bits)
                self.buses[name] = bits
            case ["at", time, *changes] if changes:
                self.stimulate(self.whole(time, 0), changes)
            case ["clock", name, period]:
                if name not in self.circuit.inputs:
                    raise NetlistError(f"{name} is not an input")
                self.clocks.append((name, self.whole(period, 2)))
            case ["truth", *names] if names:
                self.truth(names)
            case ["run", stop]:
                self.run(self.whole(stop))
            case _:
                raise NetlistError("cannot understand " + " ".join(words))

    @staticmethod
    def whole(text, least=1):
        if not text.isdecimal() or int(text) < least:
            raise NetlistError(f"{text!r} should be a whole number from {least}")
        return int(text)

    def stimulate(self, time, changes):
        for change in changes:
            name, _, value = change.partition("=")
            if name not in self.circuit.inputs:
                raise NetlistError(f"{name} is not an input")
            if value not in ("0", "1"):
                raise NetlistError(f"{name} cannot become {value!r}")
            self.stimuli.append((time, name, int(value)))

    def expand(self, name, instance, wires):
        """Insert a macro; its private signals get the instance name in front."""
        if name not in self.macros:
            raise NetlistError(f"no macro {name}")
        ins, outs, body = self.macros[name]
        cut = wires.index("->")
        if (cut, len(wires) - cut - 1) != (len(ins), len(outs)):
            raise NetlistError(f"{name} needs {len(ins)} inputs and {len(outs)} outputs")
        rename = dict(zip(ins + outs, wires[:cut] + wires[cut + 1:]))

        def local(signal):
            return rename.get(signal, f"{instance}.{signal}")

        for words in body:
            match words:
                case ["gate", output, kind, *inputs]:
                    inputs = [i if i.startswith("@") else local(i) for i in inputs]
                    self.statement(["gate", local(output), kind, *inputs])
                case ["dff", *signals]:
                    self.statement(["dff", *map(local, signals)])
                case ["use", inner, label, *inner_wires] if inner != name:
                    inner_wires = [w if w == "->" else local(w) for w in inner_wires]
                    self.statement(["use", inner, f"{instance}.{label}", *inner_wires])
                case _:
                    raise NetlistError(f"macro {name} cannot contain {' '.join(words)}")

    def truth(self, names):
        self.circuit.check_signals(names)
        order = self.circuit.levels(names)
        used = {i for gate in order for i in gate.inputs} | set(names)
        inputs = [name for name in self.circuit.inputs if name in used]
        if len(inputs) > 6:
            raise NetlistError(f"{len(inputs)} inputs are too many for a truth table")
        print(" ".join(inputs), "|", " ".join(names))
        for row in itertools.product((0, 1), repeat=len(inputs)):
            values = dict(zip(inputs, row))
            for gate in order:
                values[gate.output] = evaluate(
                    gate.kind, [values.get(i, X) for i in gate.inputs])
            left = " ".join(f"{v:>{len(n)}}" for n, v in zip(inputs, row))
            right = " ".join(f"{values[n]:>{len(n)}}" for n in names)
            print(left, "|", right)
        print(f"{len(order)} gates, slowest path {self.circuit.longest_path(order)}")

    def run(self, stop):
        for name in self.circuit.undriven():
            print(f"warning: nothing drives {name}")
        stimuli = list(self.stimuli)
        for name, period in self.clocks:
            high = period // 2
            for start in range(high, stop + 1, period):
                stimuli += [(start, name, 1), (start + period - high, name, 0)]
        history, events = simulate(self.circuit, stimuli, stop)
        width = max([4, *map(len, self.probes), *map(len, self.buses)])
        ruler = "".join(f"{t:<10}" for t in range(0, stop + 1, 10))
        print(f"{'time':<{width}} {ruler}".rstrip())
        for name in self.probes:
            wave = "".join({0: "_", 1: "#", X: "x"}[value_at(history[name], t)]
                           for t in range(stop + 1))
            print(f"{name:<{width}} {wave}")
        for name, bits in self.buses.items():
            self.show_bus(name, [history[bit] for bit in bits], width)
        print(f"{events} events")

    @staticmethod
    def show_bus(name, histories, width):
        moments = sorted({when for changes in histories for when, _ in changes})
        parts = []
        for when in moments:
            digits = [value_at(changes, when) for changes in histories]
            text = "?" if X in digits else str(int("".join(map(str, digits)), 2))
            if not parts or parts[-1][1] != text:
                parts.append((when, text))
        print(f"{name:<{width}} " + " ".join(f"{text}@{when}" for when, text in parts))


def main():
    session = Session()
    for number, line in enumerate(sys.stdin, 1):
        line = line.partition("#")[0].strip()
        if line == "reset":
            session = Session()
            print()
        elif line:
            try:
                session.feed(line)
            except NetlistError as error:
                print(f"line {number}: {error}")
    if session.recording:
        print(f"macro {session.recording[0]} was never closed")


if __name__ == "__main__":
    main()
