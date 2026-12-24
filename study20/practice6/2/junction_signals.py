"""Traffic at one four-way junction, second by second.

Input:
    phase NAME SECONDS APPROACH:MOVES ...     e.g. phase ns 30 N:SR S:SR
    clearance SECONDS                         all-red gap after each phase
    car TIME APPROACH MOVE [truck|bus]        MOVE is L, S or R
    ped TIME APPROACH                         presses the crossing button
    mode fixed|actuated
    horizon SECONDS
Actuated mode skips phases nobody is waiting for and ends a green early
once its queues have drained.
"""

import sys
from collections import deque
from itertools import cycle

APPROACHES = "NESW"
MOVES = "LSR"
HEADWAY = {"car": 2, "bus": 3, "truck": 4}
STARTUP_LOSS = 2
MIN_GREEN = 6
WALK_TIME = 8


class Vehicle:
    __slots__ = ("ident", "arrived", "approach", "move", "kind", "left")

    def __init__(self, ident, arrived, approach, move, kind):
        self.ident = ident
        self.arrived = arrived
        self.approach = approach
        self.move = move
        self.kind = kind
        self.left = None

    @property
    def delay(self):
        return self.left - self.arrived


def opposite(approach):
    return APPROACHES[(APPROACHES.index(approach) + 2) % 4]


def exit_arm(approach, move):
    """The arm a vehicle leaves by, when traffic keeps to the right."""
    turn = {"L": 1, "S": 2, "R": 3}[move]
    return APPROACHES[(APPROACHES.index(approach) + turn) % 4]


class Phase:
    def __init__(self, name, green, permits):
        self.name = name
        self.green = green
        self.permits = permits

    def serves(self, queues):
        return any(
            queue and queue[0].move in self.permits.get(arm, "")
            for arm, queue in queues.items()
        )

    def yields(self, vehicle, queues):
        """A left turn on a plain green gives way to oncoming traffic."""
        if vehicle.move != "L":
            return False
        other = opposite(vehicle.approach)
        oncoming = queues[other]
        return bool(
            oncoming
            and oncoming[0].move in "SR"
            and oncoming[0].move in self.permits.get(other, "")
        )


def controller(phases, clearance, actuated, queues, calls):
    """Yield (phase or None, seconds since this light began) once per second."""
    order = cycle(phases)
    skipped = 0
    while True:
        phase = next(order)
        wanted = phase.serves(queues) or any(a in calls for a in crossings(phase))
        if actuated and not wanted:
            skipped += 1
            if skipped >= len(phases):
                skipped = 0
                yield None, 0
            continue
        skipped = 0
        for second in range(phase.green):
            yield phase, second
            done = second + 1 >= MIN_GREEN and not phase.serves(queues)
            if actuated and done and not any(a in calls for a in crossings(phase)):
                break
        for second in range(clearance):
            yield None, second


def crossings(phase):
    """Arms walkers may cross: no traffic starts there or drives straight
    onto them. Turning traffic gives way to walkers."""
    busy = set()
    for arm, moves in phase.permits.items():
        busy.add(arm)
        busy.update(exit_arm(arm, m) for m in moves if m == "S")
    return [a for a in APPROACHES if a not in busy]


class Junction:
    def __init__(self):
        self.phases = []
        self.clearance = 3
        self.horizon = 300
        self.actuated = False
        self.arrivals = {}
        self.presses = {}
        self.vehicles = []
        self.walks = []

    def read(self, words):
        match words:
            case ["phase", name, seconds, *groups] if groups:
                permits = {}
                for group in groups:
                    arm, _, moves = group.upper().partition(":")
                    if arm not in APPROACHES or len(arm) != 1 or not moves:
                        raise ValueError(f"bad movement group '{group}'")
                    if set(moves) - set(MOVES):
                        raise ValueError(f"moves must be from {MOVES}")
                    permits[arm] = moves
                if any(p.name == name for p in self.phases):
                    raise ValueError(f"phase {name} defined twice")
                green = whole(seconds, MIN_GREEN)
                for arm, moves in permits.items():
                    across = permits.get(opposite(arm), "")
                    for side, other in permits.items():
                        if side not in (arm, opposite(arm)) and "S" in moves and "S" in other:
                            raise ValueError(f"phase {name} crosses {arm} with {side}")
                    if "L" in moves and "L" not in across and "S" in across:
                        print(f"note: {arm} left turns in {name} must give way")
                self.phases.append(Phase(name, green, permits))
            case ["clearance", seconds]:
                self.clearance = whole(seconds, 0)
            case ["horizon", seconds]:
                self.horizon = whole(seconds, 1)
            case ["mode", ("fixed" | "actuated") as mode]:
                self.actuated = mode == "actuated"
            case ["car", time, arm, move, *extra] if len(extra) <= 1:
                arm, move = arm.upper(), move.upper()
                kind = extra[0] if extra else "car"
                if arm not in list(APPROACHES) or move not in list(MOVES):
                    raise ValueError("unknown approach or move")
                if kind not in HEADWAY:
                    raise ValueError(f"unknown vehicle type '{kind}'")
                when = whole(time, 0)
                vehicle = Vehicle(len(self.vehicles) + 1, when, arm, move, kind)
                self.vehicles.append(vehicle)
                self.arrivals.setdefault(when, []).append(vehicle)
            case ["ped", time, arm] if arm.upper() in list(APPROACHES):
                self.presses.setdefault(whole(time, 0), []).append(arm.upper())
            case _:
                raise ValueError(f"cannot understand '{' '.join(words)}'")

    def simulate(self):
        queues = {a: deque() for a in APPROACHES}
        calls = {}
        ready_at = dict.fromkeys(APPROACHES, 0)
        longest = dict.fromkeys(APPROACHES, 0)
        timeline = []
        lights = controller(self.phases, self.clearance, self.actuated, queues, calls)
        for now in range(self.horizon):
            for vehicle in self.arrivals.get(now, []):
                queues[vehicle.approach].append(vehicle)
            for arm in self.presses.get(now, []):
                calls.setdefault(arm, now)
            phase, age = next(lights)
            name = phase.name if phase else "red"
            if not timeline or timeline[-1][0] != name or age == 0 and phase:
                timeline.append([name, now, 0])
            timeline[-1][2] += 1
            for arm, queue in queues.items():
                longest[arm] = max(longest[arm], len(queue))
            if phase is None:
                continue
            if age == 0:
                for arm in crossings(phase):
                    if arm in calls and phase.green >= WALK_TIME:
                        self.walks.append((arm, now - calls.pop(arm)))
            for arm, queue in queues.items():
                if not queue or age < STARTUP_LOSS or now < ready_at[arm]:
                    continue
                head = queue[0]
                if head.move not in phase.permits.get(arm, ""):
                    continue
                if phase.yields(head, queues):
                    continue
                queue.popleft()
                head.left = now
                ready_at[arm] = now + HEADWAY[head.kind]
        return timeline, longest, queues, calls

    def report(self):
        timeline, longest, queues, calls = self.simulate()
        print("signal log:")
        for name, start, length in timeline[:20]:
            print(f"  {start:>4}s {name:<8}{length:>3}s")
        if len(timeline) > 20:
            print(f"  ... {len(timeline) - 20} more intervals")
        print("approach  served  waiting  mean delay  worst  longest queue")
        for arm in APPROACHES:
            delays = [v.delay for v in self.vehicles if v.approach == arm and v.left is not None]
            mean = f"{sum(delays) / len(delays):.1f}" if delays else "-"
            worst = max(delays, default="-")
            print(
                f"{arm:^8}{len(delays):>8}{len(queues[arm]):>9}"
                f"{mean:>12}{worst:>7}{longest[arm]:>15}"
            )
        served = [v for v in self.vehicles if v.left is not None]
        if served:
            slowest = max(served, key=lambda v: (v.delay, -v.ident))
            print(
                f"slowest: {slowest.kind} #{slowest.ident} from {slowest.approach} "
                f"turning {slowest.move}, {slowest.delay}s"
            )
        late = sum(v.arrived >= self.horizon for v in self.vehicles)
        if late:
            print(f"{late} vehicle(s) due after the horizon")
        for arm, waited in self.walks:
            print(f"walk across {arm} arm after {waited}s")
        for arm, since in sorted(calls.items()):
            print(f"walk across {arm} arm still pending since {since}s")


def whole(text, minimum):
    if not text.isdigit() or int(text) < minimum:
        raise ValueError(f"'{text}' must be a whole number of at least {minimum}")
    return int(text)


def main():
    junction = Junction()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            junction.read(words)
        except ValueError as error:
            print(f"input line {number}: {error}")
    if not junction.phases:
        print("no signal phases defined")
        return
    mode = "actuated" if junction.actuated else "fixed"
    print(f"{len(junction.vehicles)} vehicles, {mode} control, {junction.horizon}s")
    junction.report()


if __name__ == "__main__":
    main()
