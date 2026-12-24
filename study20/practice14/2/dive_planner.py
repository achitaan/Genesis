"""Scuba dive planner based on the Buhlmann ZH-L16C decompression model.

Input, one directive per line ('#' starts a comment):

    gas NAME O2 [HE]          define a breathing gas in percent (air is built in)
    gradient LOW HIGH         gradient factors in percent for later dives
    dive NAME                 begin a dive
      descend DEPTH [RATE]    go down, metres and metres per minute (default 20)
      ascend DEPTH [RATE]     go up (default rate 9)
      stay MINUTES            remain at the current depth
      switch GAS              change breathing gas
    surface                   finish the dive with whatever stops are required
    interval MINUTES          time at the surface breathing air
    ndl DEPTH [GAS]           no-stop limit for a dive starting now
    limits GAS                depth limits of a gas
"""

import math
import sys
from dataclasses import dataclass, field

SURFACE_PRESSURE = 1.013  # bar
WATER_VAPOUR = 0.0627  # bar, in the lungs
BAR_PER_METRE = 0.1
MAX_PPO2 = 1.4
MAX_DECO_PPO2 = 1.6
MIN_PPO2 = 0.18
MAX_END = 40.0  # metres, comfortable narcotic depth
STOP_STEP = 3.0
DESCENT_RATE = 20.0
ASCENT_RATE = 9.0
NDL_CAP = 240
SAC_LITRES = 18.0  # surface air consumption per minute

# (N2 half-time, N2 a, N2 b, He half-time, He a, He b)
ZHL16C = (
    (5.0, 1.1696, 0.5578, 1.88, 1.6189, 0.4770),
    (8.0, 1.0000, 0.6514, 3.02, 1.3830, 0.5747),
    (12.5, 0.8618, 0.7222, 4.72, 1.1919, 0.6527),
    (18.5, 0.7562, 0.7825, 6.99, 1.0458, 0.7223),
    (27.0, 0.6200, 0.8126, 10.21, 0.9220, 0.7582),
    (38.3, 0.5043, 0.8434, 14.48, 0.8205, 0.7957),
    (54.3, 0.4410, 0.8693, 20.53, 0.7305, 0.8279),
    (77.0, 0.4000, 0.8910, 29.11, 0.6502, 0.8553),
    (109.0, 0.3750, 0.9092, 41.20, 0.5950, 0.8757),
    (146.0, 0.3500, 0.9222, 55.19, 0.5545, 0.8903),
    (187.0, 0.3295, 0.9319, 70.69, 0.5333, 0.8997),
    (239.0, 0.3065, 0.9403, 90.34, 0.5189, 0.9073),
    (305.0, 0.2835, 0.9477, 115.29, 0.5181, 0.9122),
    (390.0, 0.2610, 0.9544, 147.42, 0.5176, 0.9171),
    (498.0, 0.2480, 0.9602, 188.24, 0.5172, 0.9217),
    (635.0, 0.2327, 0.9653, 240.03, 0.5119, 0.9267),
)

# Upper ppO2 bound and the single exposure limit in minutes (NOAA).
CNS_LIMITS = ((0.6, 720), (0.7, 570), (0.8, 450), (0.9, 360), (1.0, 300),
              (1.1, 240), (1.2, 210), (1.3, 180), (1.4, 150), (1.5, 120), (1.6, 45))


class PlanError(Exception):
    """A directive that is malformed or physically impossible."""


def pressure_at(depth: float) -> float:
    return SURFACE_PRESSURE + depth * BAR_PER_METRE


def depth_at(pressure: float) -> float:
    return (pressure - SURFACE_PRESSURE) / BAR_PER_METRE


@dataclass(frozen=True)
class Gas:
    name: str
    oxygen: float
    helium: float = 0.0

    @property
    def nitrogen(self) -> float:
        return 1.0 - self.oxygen - self.helium

    def ppo2(self, depth: float) -> float:
        return self.oxygen * pressure_at(depth)

    def max_depth(self, limit: float = MAX_PPO2) -> float:
        return depth_at(limit / self.oxygen)

    def min_depth(self) -> float:
        return max(0.0, depth_at(MIN_PPO2 / self.oxygen))

    def narcotic_depth(self, depth: float) -> float:
        """Depth at which air would be equally narcotic (oxygen counted)."""
        return max(0.0, depth_at(pressure_at(depth) * (1.0 - self.helium)))


AIR = Gas("air", 0.21)


@dataclass(frozen=True)
class GradientFactors:
    low: float = 1.0
    high: float = 1.0

    def at(self, depth: float, first_stop: float) -> float:
        """Interpolate from low at the first stop to high at the surface."""
        if first_stop <= 0:
            return self.high
        share = min(1.0, max(0.0, depth / first_stop))
        return self.high + (self.low - self.high) * share


class Tissues:
    """Inert gas loading of the sixteen theoretical compartments."""

    def __init__(self) -> None:
        saturated = AIR.nitrogen * (SURFACE_PRESSURE - WATER_VAPOUR)
        self.nitrogen = [saturated] * len(ZHL16C)
        self.helium = [0.0] * len(ZHL16C)

    def copy(self) -> "Tissues":
        duplicate = Tissues()
        duplicate.nitrogen = list(self.nitrogen)
        duplicate.helium = list(self.helium)
        return duplicate

    def expose(self, gas: Gas, start: float, end: float, minutes: float) -> None:
        """Breathe a gas while moving linearly between two depths (Schreiner)."""
        if minutes <= 0:
            return
        inspired = pressure_at(start) - WATER_VAPOUR
        change = (end - start) * BAR_PER_METRE / minutes
        for i, (n2_half, _, _, he_half, _, _) in enumerate(ZHL16C):
            self.nitrogen[i] = _schreiner(
                self.nitrogen[i], inspired * gas.nitrogen, change * gas.nitrogen, minutes, n2_half)
            self.helium[i] = _schreiner(
                self.helium[i], inspired * gas.helium, change * gas.helium, minutes, he_half)

    def ceiling(self, factor: float) -> float:
        """Shallowest tolerated depth in metres; zero when surfacing is safe."""
        tolerated = max(
            (total - a * factor) / (factor / b + 1.0 - factor)
            for total, a, b in self._loads())
        return max(0.0, depth_at(tolerated))

    def surfacing_gradient(self) -> tuple[float, int]:
        """Percent of the allowed supersaturation on surfacing, and its compartment."""
        gradients = [
            (total - SURFACE_PRESSURE) / (a + SURFACE_PRESSURE / b - SURFACE_PRESSURE)
            for total, a, b in self._loads()]
        worst = max(range(len(gradients)), key=gradients.__getitem__)
        return max(0.0, gradients[worst] * 100), worst + 1

    def _loads(self):
        for (_, n2_a, n2_b, _, he_a, he_b), n2, he in zip(ZHL16C, self.nitrogen, self.helium):
            total = n2 + he
            yield total, (n2_a * n2 + he_a * he) / total, (n2_b * n2 + he_b * he) / total


def _schreiner(load: float, inspired: float, rate: float, minutes: float, half: float) -> float:
    k = math.log(2) / half
    return inspired + rate * (minutes - 1 / k) - (inspired - load - rate / k) * math.exp(-k * minutes)


class OxygenClock:
    """Accumulated central nervous system oxygen exposure, in percent."""

    HALF_TIME = 90.0

    def __init__(self) -> None:
        self.percent = 0.0

    def expose(self, ppo2: float, minutes: float) -> None:
        if ppo2 <= 0.5:
            return
        limit = next((mins for bound, mins in CNS_LIMITS if ppo2 <= bound + 1e-9), CNS_LIMITS[-1][1])
        self.percent += 100 * minutes / limit

    def rest(self, minutes: float) -> None:
        self.percent *= 0.5 ** (minutes / self.HALF_TIME)


@dataclass
class Dive:
    name: str
    gas: Gas
    depth: float = 0.0
    elapsed: float = 0.0
    deepest: float = 0.0
    warnings: list[str] = field(default_factory=list)
    used: dict[str, float] = field(default_factory=dict)

    def warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)


class Diver:
    """Carries tissue and oxygen state through a series of dives."""

    def __init__(self) -> None:
        self.tissues = Tissues()
        self.oxygen = OxygenClock()
        self.factors = GradientFactors()
        self.carried = [AIR]
        self.dive: Dive | None = None

    def travel(self, depth: float, rate: float) -> float:
        dive = self.current_dive()
        minutes = abs(depth - dive.depth) / rate
        self._spend(dive.depth, depth, minutes)
        if self.tissues.ceiling(self.factors.high) > depth + 0.05:
            dive.warn(f"ascended above the decompression ceiling at {depth:g} m")
        return minutes

    def stay(self, minutes: float) -> None:
        depth = self.current_dive().depth
        self._spend(depth, depth, minutes)

    def switch(self, gas: Gas) -> None:
        self.current_dive().gas = gas

    def current_dive(self) -> Dive:
        if self.dive is None:
            raise PlanError("no dive in progress")
        return self.dive

    def decompress(self) -> list[tuple[float, int, str]]:
        """Ascend to the surface, returning (depth, minutes, gas) for every stop."""
        dive = self.current_dive()
        stops = []
        first_stop = 0.0
        while dive.depth > 0:
            target = self._next_stop(dive.depth, first_stop)
            if target < dive.depth:
                self.travel(target, ASCENT_RATE)
                continue
            first_stop = first_stop or dive.depth
            dive.gas = self._best_gas(dive.depth)
            minutes = 0
            while self._next_stop(dive.depth, first_stop) >= dive.depth:
                self.stay(1)
                minutes += 1
            stops.append((dive.depth, minutes, dive.gas.name))
        return stops

    def _next_stop(self, depth: float, first_stop: float) -> float:
        """The next multiple of STOP_STEP to aim for, or depth itself if blocked."""
        above = max(0.0, (math.ceil(depth / STOP_STEP - 1e-9) - 1) * STOP_STEP)
        if first_stop:
            factor = self.factors.at(above, first_stop)
        else:
            factor = self.factors.low
        ceiling = self.tissues.ceiling(factor)
        if ceiling > above + 1e-9:
            return depth
        if first_stop:
            return above
        return min(above, math.ceil(ceiling / STOP_STEP) * STOP_STEP)

    def _best_gas(self, depth: float) -> Gas:
        """Richest carried gas that is still safe to breathe at a stop."""
        usable = [gas for gas in self.carried if gas.ppo2(depth) <= MAX_DECO_PPO2 + 0.02]
        return max(usable, key=lambda gas: gas.oxygen, default=self.current_dive().gas)

    def no_stop_limit(self, depth: float, gas: Gas) -> int:
        trial = self.tissues.copy()
        trial.expose(gas, 0.0, depth, depth / DESCENT_RATE)
        minutes = 0
        while minutes < NDL_CAP:
            trial.expose(gas, depth, depth, 1)
            if trial.ceiling(self.factors.high) > 0:
                break
            minutes += 1
        return minutes

    def rest(self, minutes: float) -> None:
        self.tissues.expose(AIR, 0.0, 0.0, minutes)
        self.oxygen.rest(minutes)

    def _spend(self, start: float, end: float, minutes: float) -> None:
        dive = self.current_dive()
        gas = dive.gas
        middle = (start + end) / 2
        self.tissues.expose(gas, start, end, minutes)
        self.oxygen.expose(gas.ppo2(middle), minutes)
        dive.used[gas.name] = dive.used.get(gas.name, 0.0) + SAC_LITRES * pressure_at(middle) * minutes
        dive.elapsed += minutes
        dive.depth = end
        dive.deepest = max(dive.deepest, end)
        self._check_gas(gas, max(start, end), min(start, end))

    def _check_gas(self, gas: Gas, deep: float, shallow: float) -> None:
        dive = self.current_dive()
        if gas.ppo2(deep) > MAX_DECO_PPO2 + 0.02:
            dive.warn(f"{gas.name} is toxic at {deep:g} m (ppO2 {gas.ppo2(deep):.2f})")
        if gas.ppo2(shallow) < MIN_PPO2:
            dive.warn(f"{gas.name} is hypoxic at {shallow:g} m (ppO2 {gas.ppo2(shallow):.2f})")
        if gas.narcotic_depth(deep) > MAX_END:
            dive.warn(f"{gas.name} is narcotic at {deep:g} m")


class Planner:
    """Parses directives, drives a Diver and prints the plan."""

    ARITIES = {"gas": (2, 3), "gradient": (2, 2), "dive": (1, 1), "descend": (1, 2),
               "ascend": (1, 2), "stay": (1, 1), "switch": (1, 1), "surface": (0, 0),
               "interval": (1, 1), "ndl": (1, 2), "limits": (1, 1)}

    def __init__(self) -> None:
        self.gases = {"air": AIR}
        self.diver = Diver()

    def execute(self, line: str) -> None:
        verb, *args = line.split()
        if verb not in self.ARITIES:
            raise PlanError(f"unknown directive '{verb}'")
        low, high = self.ARITIES[verb]
        if not low <= len(args) <= high:
            raise PlanError(f"'{verb}' has the wrong number of arguments")
        getattr(self, f"do_{verb}")(*args)

    def do_gas(self, name: str, oxygen: str, helium: str = "0") -> None:
        if name in self.gases:
            raise PlanError(f"gas '{name}' is already defined")
        o2, he = number(oxygen, "oxygen"), number(helium, "helium", zero_ok=True)
        if o2 + he > 100:
            raise PlanError(f"gas '{name}' adds up to more than 100%")
        self.gases[name] = Gas(name, o2 / 100, he / 100)

    def do_gradient(self, low: str, high: str) -> None:
        factors = number(low, "gradient") / 100, number(high, "gradient") / 100
        if not factors[0] <= factors[1] <= 1:
            raise PlanError("gradient factors need LOW <= HIGH <= 100")
        self.require_surface()
        self.diver.factors = GradientFactors(*factors)

    def do_dive(self, name: str) -> None:
        self.require_surface()
        self.diver.dive = Dive(name, AIR)
        self.diver.carried = [AIR]
        print(f"== dive {name} (gradient {self.diver.factors.low:.0%}/{self.diver.factors.high:.0%})")

    def do_descend(self, depth: str, rate: str = str(DESCENT_RATE)) -> None:
        self.travel(depth, rate, downwards=True)

    def do_ascend(self, depth: str, rate: str = str(ASCENT_RATE)) -> None:
        self.travel(depth, rate, downwards=False)

    def travel(self, depth: str, rate: str, *, downwards: bool) -> None:
        dive = self.diver.current_dive()
        target = number(depth, "depth", zero_ok=True)
        if (target > dive.depth) != downwards or target == dive.depth:
            word = "below" if downwards else "above"
            raise PlanError(f"{target:g} m is not {word} the current {dive.depth:g} m")
        if target == 0:
            raise PlanError("use 'surface' to end a dive")
        self.diver.travel(target, number(rate, "rate"))
        self.report("descend" if downwards else "ascend")

    def do_stay(self, minutes: str) -> None:
        self.diver.stay(number(minutes, "minutes"))
        self.report("stay")

    def do_switch(self, name: str) -> None:
        gas = self.find_gas(name)
        self.diver.switch(gas)
        if gas not in self.diver.carried:
            self.diver.carried.append(gas)
        self.report("switch")

    def do_surface(self) -> None:
        dive = self.diver.current_dive()
        stops = self.diver.decompress()
        for depth, minutes, gas in stops:
            print(f"   stop    {depth:5.1f} m  {minutes:3d} min on {gas}")
        gradient, compartment = self.diver.tissues.surfacing_gradient()
        total = sum(minutes for _, minutes, _ in stops)
        print(f"   surface after {dive.elapsed:.1f} min, max {dive.deepest:g} m, "
              f"decompression {total} min")
        print(f"   gradient {gradient:.0f}% (compartment {compartment}), "
              f"oxygen clock {self.diver.oxygen.percent:.0f}%")
        usage = ", ".join(f"{name} {litres:.0f} l" for name, litres in dive.used.items())
        print(f"   gas used: {usage}")
        if self.diver.oxygen.percent > 80:
            dive.warn("oxygen clock is above 80%")
        for warning in dive.warnings:
            print(f"   WARNING {warning}")
        self.diver.dive = None

    def do_interval(self, minutes: str) -> None:
        self.require_surface()
        self.diver.rest(number(minutes, "minutes"))
        gradient, _ = self.diver.tissues.surfacing_gradient()
        print(f"interval {minutes} min: gradient {gradient:.0f}%, "
              f"oxygen clock {self.diver.oxygen.percent:.0f}%")

    def do_ndl(self, depth: str, name: str = "air") -> None:
        self.require_surface()
        gas = self.find_gas(name)
        metres = number(depth, "depth")
        if gas.ppo2(metres) > MAX_PPO2:
            raise PlanError(f"{name} may not be used below {gas.max_depth():.1f} m")
        limit = self.diver.no_stop_limit(metres, gas)
        shown = f"over {NDL_CAP}" if limit >= NDL_CAP else str(limit)
        print(f"no-stop limit at {metres:g} m on {name}: {shown} min")

    def do_limits(self, name: str) -> None:
        gas = self.find_gas(name)
        print(f"{name}: O2 {gas.oxygen:.0%} He {gas.helium:.0%} N2 {gas.nitrogen:.0%}, "
              f"from {gas.min_depth():.1f} m to {gas.max_depth():.1f} m, "
              f"stops from {gas.max_depth(MAX_DECO_PPO2):.1f} m")

    def report(self, action: str) -> None:
        dive = self.diver.current_dive()
        ceiling = self.diver.tissues.ceiling(self.diver.factors.high)
        note = f"ceiling {ceiling:.1f} m" if ceiling > 0 else "no ceiling"
        print(f"   {action:8}{dive.depth:5.1f} m  t={dive.elapsed:5.1f}  {dive.gas.name}, {note}")

    def find_gas(self, name: str) -> Gas:
        if name not in self.gases:
            raise PlanError(f"unknown gas '{name}'")
        return self.gases[name]

    def require_surface(self) -> None:
        if self.diver.dive is not None:
            raise PlanError(f"dive {self.diver.dive.name} is still in progress")


def number(text: str, what: str, *, zero_ok: bool = False) -> float:
    try:
        value = float(text)
    except ValueError:
        raise PlanError(f"{what} '{text}' is not a number") from None
    if not math.isfinite(value) or value < 0 or (value == 0 and not zero_ok):
        raise PlanError(f"{what} must be positive")
    return value


def main() -> None:
    planner = Planner()
    for line_number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        try:
            planner.execute(line)
        except PlanError as error:
            print(f"line {line_number}: {error}")
    if planner.diver.dive is not None:
        print(f"warning: dive {planner.diver.dive.name} never surfaced")


if __name__ == "__main__":
    main()
