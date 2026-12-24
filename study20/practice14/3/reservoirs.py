"""Daily simulation of a cascade of reservoirs.

Input sections ('#' starts a comment):

    reservoir NAME capacity dead initial turbine_max [-> DOWNSTREAM]
    demand NAME volume          daily water supply drawn from a reservoir
    minflow NAME volume         environmental release required each day
    rule NAME month LOW HIGH    storage fractions guiding releases
    weather days=N seed=S       optional synthetic inflows for unlisted days
    inflow DAY NAME volume      observed inflow, overrides synthetic weather

Volumes are in thousand cubic metres (or any consistent unit).
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass, field

MONTH_LENGTH = 30
DEFAULT_BAND = (0.3, 0.8)
MAX_DAYS = 720


class ConfigError(Exception):
    pass


@dataclass
class Reservoir:
    name: str
    capacity: float
    dead: float
    storage: float
    turbine_max: float
    downstream: str | None
    demand: float = 0.0
    minflow: float = 0.0
    bands: dict[int, tuple[float, float]] = field(default_factory=dict)

    def band(self, month: int) -> tuple[float, float]:
        return self.bands.get(month, DEFAULT_BAND)


@dataclass
class DayResult:
    day: int
    inflow: float
    supplied: float
    shortfall: float
    turbined: float
    spilled: float
    minflow_missed: float
    storage: float


@dataclass
class Scenario:
    reservoirs: dict[str, Reservoir] = field(default_factory=dict)
    inflows: dict[tuple[int, str], float] = field(default_factory=dict)
    days: int = 0
    seed: int | None = None
    errors: list[str] = field(default_factory=list)


def number(text: str, what: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ConfigError(f"{what} is not a number: {text!r}") from None
    if not 0 <= value < 1e12:
        raise ConfigError(f"{what} out of range: {text}")
    return value


def whole(text: str, what: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        raise ConfigError(f"{what} must be a whole number from {low} to {high}")
    return int(text)


def known(scenario: Scenario, name: str) -> Reservoir:
    if name not in scenario.reservoirs:
        raise ConfigError(f"unknown reservoir {name}")
    return scenario.reservoirs[name]


def read_reservoir(scenario: Scenario, args: list[str]) -> None:
    downstream = None
    if len(args) == 7 and args[5] == "->":
        downstream = args[6]
        args = args[:5]
    if len(args) != 5:
        raise ConfigError("reservoir needs: name capacity dead initial turbine [-> name]")
    name = args[0]
    if name in scenario.reservoirs:
        raise ConfigError(f"reservoir {name} defined twice")
    labels = ("capacity", "dead storage", "initial storage", "turbine limit")
    capacity, dead, initial, turbine = (number(a, l) for a, l in zip(args[1:], labels))
    if not (0 <= dead < capacity and initial <= capacity):
        raise ConfigError(f"{name}: need dead < capacity and initial <= capacity")
    scenario.reservoirs[name] = Reservoir(name, capacity, dead, initial, turbine, downstream)


def read_directive(scenario: Scenario, keyword: str, args: list[str]) -> None:
    match keyword, args:
        case "reservoir", _:
            read_reservoir(scenario, args)
        case ("demand" | "minflow"), [name, volume]:
            setattr(known(scenario, name), keyword, number(volume, keyword))
        case "rule", [name, month, low, high]:
            band = number(low, "low"), number(high, "high")
            if not band[0] <= band[1] <= 1:
                raise ConfigError("rule needs 0 <= low <= high <= 1")
            known(scenario, name).bands[whole(month, "month", 1, 12)] = band
        case "weather", [days, seed] if days.startswith("days=") and seed.startswith("seed="):
            scenario.days = whole(days[5:], "days", 1, MAX_DAYS)
            scenario.seed = whole(seed[5:], "seed", 0, 10**9)
        case "inflow", [day, name, volume]:
            day_number = whole(day, "day", 1, MAX_DAYS)
            known(scenario, name)
            scenario.inflows[day_number, name] = number(volume, "inflow")
            scenario.days = max(scenario.days, day_number)
        case _:
            raise ConfigError(f"cannot understand '{keyword} {' '.join(args)}'")


def parse(text: str) -> Scenario:
    scenario = Scenario()
    for line_number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            read_directive(scenario, words[0], words[1:])
        except ConfigError as error:
            scenario.errors.append(f"line {line_number}: {error}")
    return scenario


def upstream_first(scenario: Scenario) -> list[Reservoir]:
    """Order reservoirs so each is simulated after everything that feeds it.

    Links to unknown reservoirs or links that would close a loop are cut.
    """
    reservoirs = scenario.reservoirs
    for res in reservoirs.values():
        if res.downstream and res.downstream not in reservoirs:
            scenario.errors.append(f"{res.name}: downstream {res.downstream} does not exist")
            res.downstream = None
    for res in reservoirs.values():
        visited = {res.name}
        node = res
        while node.downstream:
            if node.downstream in visited:
                scenario.errors.append(f"{node.name}: link to {node.downstream} makes a loop")
                node.downstream = None
                break
            visited.add(node.downstream)
            node = reservoirs[node.downstream]

    order: list[Reservoir] = []
    placed: set[str] = set()

    def place(res: Reservoir) -> None:
        if res.name in placed:
            return
        placed.add(res.name)
        for other in reservoirs.values():
            if other.downstream == res.name:
                place(other)
        order.append(res)

    for res in reservoirs.values():
        place(res)
    return order


def synthetic_inflows(scenario: Scenario) -> dict[tuple[int, str], float]:
    """A two-state (wet/dry) weather chain with exponential runoff."""
    if scenario.seed is None:
        return dict(scenario.inflows)
    rng = random.Random(scenario.seed)
    inflows = {}
    wet = False
    for day in range(1, scenario.days + 1):
        wet = rng.random() < (0.65 if wet else 0.2)
        for res in scenario.reservoirs.values():
            mean = res.capacity * (0.04 if wet else 0.006)
            inflows[day, res.name] = round(rng.expovariate(1 / mean), 1)
    inflows.update(scenario.inflows)
    return inflows


def operate(res: Reservoir, day: int, inflow: float) -> DayResult:
    """Apply one day of inflow and releases to a reservoir.

    Priority is supply, then environmental flow, then hydropower, then spill.
    """
    month = (day - 1) // MONTH_LENGTH % 12 + 1
    low, high = res.band(month)
    water = res.storage + inflow
    live = max(0.0, water - res.dead)

    # Ration supply in proportion to how far storage has fallen below the band.
    low_volume = low * res.capacity
    target = res.demand
    if water < low_volume:
        target *= 0.5 + 0.5 * water / low_volume
    supplied = min(target, live)
    live -= supplied

    environmental = min(res.minflow, live)
    live -= environmental

    # Generate only from water above the lower rule curve, harder above the upper.
    surplus = max(0.0, min(live, water - supplied - environmental - low_volume))
    above_high = water - supplied - environmental - high * res.capacity
    wanted = res.turbine_max if above_high > 0 else res.turbine_max * 0.4
    turbined = max(0.0, min(wanted, surplus, res.turbine_max - environmental))

    res.storage = water - supplied - environmental - turbined
    spilled = max(0.0, res.storage - res.capacity)
    res.storage -= spilled
    return DayResult(
        day, inflow, supplied, res.demand - supplied, environmental + turbined,
        spilled, res.minflow - environmental, res.storage,
    )


def simulate(scenario: Scenario, order: list[Reservoir]) -> dict[str, list[DayResult]]:
    inflows = synthetic_inflows(scenario)
    history: dict[str, list[DayResult]] = {res.name: [] for res in order}
    for day in range(1, scenario.days + 1):
        arriving = dict.fromkeys(history, 0.0)
        for res in order:
            total = inflows.get((day, res.name), 0.0) + arriving[res.name]
            result = operate(res, day, total)
            history[res.name].append(result)
            if res.downstream:
                arriving[res.downstream] += result.turbined + result.spilled
    return history


def sparkline(values: list[float], top: float, width: int = 60) -> str:
    """Average values into at most `width` buckets and draw them as digits 0-9."""
    buckets = min(width, len(values))
    marks = []
    for i in range(buckets):
        chunk = values[i * len(values) // buckets : (i + 1) * len(values) // buckets]
        marks.append(str(min(9, int(10 * sum(chunk) / len(chunk) / top))))
    return "".join(marks)


def longest_run(flags: list[bool]) -> int:
    best = current = 0
    for flag in flags:
        current = current + 1 if flag else 0
        best = max(best, current)
    return best


def summarise(res: Reservoir, days: list[DayResult], initial: float) -> list[str]:
    total = {
        key: sum(getattr(d, key) for d in days)
        for key in ("inflow", "supplied", "shortfall", "turbined", "spilled", "minflow_missed")
    }
    lowest = min(days, key=lambda d: d.storage)
    lines = [
        f"{res.name} (capacity {res.capacity:g}"
        + (f", feeds {res.downstream})" if res.downstream else ", outlet)"),
        f"  inflow {total['inflow']:.1f}   released {total['turbined']:.1f}"
        f"   spilled {total['spilled']:.1f}",
    ]
    if res.demand:
        reliable = sum(d.shortfall < 1e-9 for d in days) / len(days)
        dry_spell = longest_run([d.shortfall >= 1e-9 for d in days])
        lines.append(
            f"  supply {total['supplied']:.1f}, short {total['shortfall']:.1f}; "
            f"fully met {reliable:.0%} of days, worst run {dry_spell} days")
    if total["minflow_missed"] > 1e-9:
        lines.append(f"  environmental flow missed by {total['minflow_missed']:.1f}")
    lines.append(f"  storage {initial:.1f} -> {res.storage:.1f}, "
                 f"lowest {lowest.storage:.1f} on day {lowest.day}")
    lines.append(f"  [{sparkline([d.storage for d in days], res.capacity)}]")
    balance = (initial + total["inflow"] - total["supplied"] - total["turbined"]
               - total["spilled"] - res.storage)
    if abs(balance) > 1e-6:
        lines.append(f"  WARNING: water balance error {balance:.6f}")
    return lines


def main() -> None:
    scenario = parse(sys.stdin.read())
    order = upstream_first(scenario)
    for error in scenario.errors:
        print(f"config error: {error}")
    if not order or not scenario.days:
        print("nothing to simulate")
        return
    initial = {res.name: res.storage for res in order}
    history = simulate(scenario, order)
    print(f"Simulated {scenario.days} days, {len(order)} reservoirs")
    for res in order:
        print()
        print("\n".join(summarise(res, history[res.name], initial[res.name])))


if __name__ == "__main__":
    main()
