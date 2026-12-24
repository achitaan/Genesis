"""Scuba dive planner: simulates nitrogen loading and works out deco stops.

The model is Buhlmann's ZHL-16C with gradient factors.  Sixteen imaginary
tissues take up and release nitrogen exponentially, each with its own
half-time; the diver may go up only while no tissue exceeds its limit.

Input, one command per line ('#' starts a comment):

    gf LOW HIGH          gradient factors in percent (default 30 85)
    sac LITRES           breathing rate at the surface, litres/minute
    gas NAME O2          declare a mixture of O2 percent and nitrogen
    tank NAME LITRES BAR cylinder that holds the gas
    dive TITLE           start a dive
    level DEPTH MINUTES [GAS]   stay at a depth (metres)
    surface MINUTES      end the dive, compute the ascent, then rest

Tissues are kept from one dive to the next, so repeated dives are handled.
"""

import math
import sys
from dataclasses import dataclass, field

SURFACE_BAR = 1.013
WATER_VAPOUR = 0.0627
NITROGEN_IN_AIR = 0.79
DESCENT_RATE = 20.0  # metres per minute
ASCENT_RATE = 9.0
STOP_SPACING = 3
MAX_PPO2_BOTTOM = 1.4
MAX_PPO2_DECO = 1.6
MIN_PPO2 = 0.18
NDL_CAP = 200
MAX_STOP_MINUTES = 300
RESERVE_BAR = 50

# (half-time in minutes, a, b) of each tissue for nitrogen
TISSUES = [
    (5.0, 1.1696, 0.5578), (8.0, 1.0000, 0.6514),
    (12.5, 0.8618, 0.7222), (18.5, 0.7562, 0.7825),
    (27.0, 0.6200, 0.8126), (38.3, 0.5043, 0.8434),
    (54.3, 0.4410, 0.8693), (77.0, 0.4000, 0.8910),
    (109.0, 0.3750, 0.9092), (146.0, 0.3500, 0.9222),
    (187.0, 0.3295, 0.9319), (239.0, 0.3065, 0.9403),
    (305.0, 0.2835, 0.9477), (390.0, 0.2610, 0.9544),
    (498.0, 0.2480, 0.9602), (635.0, 0.2327, 0.9653),
]

# Longest exposure in minutes for oxygen pressures up to the given one
OXYGEN_LIMITS = [
    (0.6, 720), (0.7, 570), (0.8, 450), (0.9, 360), (1.0, 300), (1.1, 240),
    (1.2, 210), (1.3, 180), (1.4, 150), (1.5, 120), (1.6, 45),
]


class PlanError(Exception):
    """The plan cannot be carried out or the input makes no sense."""


def pressure_at(depth: float) -> float:
    return SURFACE_BAR + depth / 10


@dataclass(frozen=True)
class Gas:
    name: str
    oxygen: float  # fraction

    def oxygen_pressure(self, depth: float) -> float:
        return pressure_at(depth) * self.oxygen

    def deepest(self, limit: float) -> float:
        """The maximum operating depth for an oxygen pressure limit."""
        return (limit / self.oxygen - SURFACE_BAR) * 10


@dataclass
class Tank:
    litres: float
    bar: float

    @property
    def content(self) -> float:
        return self.litres * self.bar


class Body:
    """The nitrogen in the tissues and the oxygen exposure of the diver."""

    def __init__(self) -> None:
        saturated = (SURFACE_BAR - WATER_VAPOUR) * NITROGEN_IN_AIR
        self.nitrogen = [saturated] * len(TISSUES)
        self.oxygen_clock = 0.0  # fraction of the allowed exposure

    def copy(self) -> "Body":
        twin = Body()
        twin.nitrogen = list(self.nitrogen)
        twin.oxygen_clock = self.oxygen_clock
        return twin

    def breathe(self, start: float, end: float, minutes: float, gas: Gas) -> None:
        """Move steadily from one depth to another (Schreiner's equation)."""
        if minutes <= 0:
            return
        fraction = 1 - gas.oxygen
        inspired = (pressure_at(start) - WATER_VAPOUR) * fraction
        rate = (end - start) / 10 / minutes * fraction
        for i, (half_time, _, _) in enumerate(TISSUES):
            k = math.log(2) / half_time
            self.nitrogen[i] = (
                inspired + rate * (minutes - 1 / k)
                - (inspired - self.nitrogen[i] - rate / k) * math.exp(-k * minutes)
            )
        self._count_oxygen(gas.oxygen_pressure((start + end) / 2), minutes)

    def _count_oxygen(self, ppo2: float, minutes: float) -> None:
        if ppo2 <= 0.5:
            return
        longest = next((t for p, t in OXYGEN_LIMITS if ppo2 <= p + 1e-9), OXYGEN_LIMITS[-1][1])
        self.oxygen_clock += minutes / longest

    def rest(self, minutes: float) -> None:
        self.breathe(0, 0, minutes, Gas("air", 1 - NITROGEN_IN_AIR))
        self.oxygen_clock *= 0.5 ** (minutes / 90)

    def ceiling(self, gradient: float) -> float:
        """The shallowest safe depth in metres; 0 means the surface is safe."""
        lowest = max(
            (p - a * gradient) / (gradient / b + 1 - gradient)
            for p, (_, a, b) in zip(self.nitrogen, TISSUES)
        )
        return max(0.0, (lowest - SURFACE_BAR) * 10)

    def leading_tissue(self) -> tuple[int, float]:
        """Number and load (percent of the surface limit) of the worst tissue."""
        loads = [
            100 * p / (a + SURFACE_BAR / b)
            for p, (_, a, b) in zip(self.nitrogen, TISSUES)
        ]
        worst = max(loads)
        return loads.index(worst) + 1, worst


@dataclass
class Settings:
    gf_low: float = 0.30
    gf_high: float = 0.85
    breathing_rate: float = 20.0
    gases: dict[str, Gas] = field(default_factory=dict)
    tanks: dict[str, Tank] = field(default_factory=dict)


class Dive:
    """One dive in progress; prints the run table as it goes."""

    def __init__(self, title: str, body: Body, settings: Settings) -> None:
        self.title = title
        self.body = body
        self.settings = settings
        self.depth = 0.0
        self.deepest = 0.0
        self.runtime = 0.0
        self.gas: Gas | None = None
        self.used: dict[str, float] = {}
        self.warnings: list[str] = []
        print(f"\n=== {title} ===")
        print(f"{'phase':<9}{'depth':>7}{'time':>7}{'run':>7}  gas")

    def _spend(self, target: float, minutes: float) -> None:
        """Pass time while moving to the target depth on the current gas."""
        assert self.gas is not None
        self.body.breathe(self.depth, target, minutes, self.gas)
        mean_pressure = pressure_at((self.depth + target) / 2)
        litres = self.settings.breathing_rate * mean_pressure * minutes
        self.used[self.gas.name] = self.used.get(self.gas.name, 0.0) + litres
        self.runtime += minutes
        self.depth = target
        self.deepest = max(self.deepest, target)

    def _row(self, phase: str, minutes: float, note: str = "") -> None:
        name = self.gas.name if self.gas else "-"
        suffix = f"  {note}" if note else ""
        print(f"{phase:<9}{self.depth:>6.0f}m{minutes:>7.1f}{self.runtime:>7.1f}  {name}{suffix}")

    def level(self, depth: float, minutes: float, gas: Gas | None) -> None:
        gas = gas or self.gas
        if gas is None:
            raise PlanError("the first level needs a gas")
        if gas.oxygen_pressure(depth) > MAX_PPO2_DECO:
            limit = gas.deepest(MAX_PPO2_DECO)
            raise PlanError(f"{gas.name} is poisonous at {depth:g} m (limit {limit:.0f} m)")
        if depth < self.depth and self.body.ceiling(self.settings.gf_low) > depth:
            ceiling = self.body.ceiling(self.settings.gf_low)
            raise PlanError(f"cannot go up to {depth:g} m, the ceiling is {ceiling:.1f} m")
        if gas.oxygen_pressure(depth) > MAX_PPO2_BOTTOM:
            pressure = gas.oxygen_pressure(depth)
            self.warnings.append(f"oxygen pressure {pressure:.2f} bar at {depth:g} m on {gas.name}")
        if self.depth == 0 and gas.oxygen_pressure(0) < MIN_PPO2:
            self.warnings.append(f"{gas.name} has too little oxygen near the surface")

        self.gas = gas
        if depth != self.depth:
            rate = DESCENT_RATE if depth > self.depth else ASCENT_RATE
            phase = "descend" if depth > self.depth else "ascend"
            travel = abs(depth - self.depth) / rate
            self._spend(depth, travel)
            self._row(phase, travel)
        no_stop = self._no_stop_minutes()
        self._spend(depth, minutes)
        limit = f">{NDL_CAP - 1}" if no_stop >= NDL_CAP else str(no_stop)
        self._row("stay", minutes, f"(no-stop limit {limit} min)")

    def _no_stop_minutes(self) -> int:
        """Whole minutes that can be spent here with a direct ascent after."""
        assert self.gas is not None
        body = self.body.copy()
        for minutes in range(NDL_CAP):
            rising = body.copy()
            rising.breathe(self.depth, 0, self.depth / ASCENT_RATE, self.gas)
            if rising.ceiling(self.settings.gf_high) > 0:
                return max(0, minutes - 1)
            body.breathe(self.depth, self.depth, 1, self.gas)
        return NDL_CAP

    def _best_gas(self) -> Gas:
        """The richest gas that may be breathed at this depth."""
        assert self.gas is not None
        usable = [
            g for g in self.settings.gases.values()
            if g.oxygen_pressure(self.depth) <= MAX_PPO2_DECO + 0.02
        ]
        return max([self.gas, *usable], key=lambda g: g.oxygen)

    def ascend(self) -> int:
        """Go to the surface and return the total minutes of stops."""
        low, high = self.settings.gf_low, self.settings.gf_high
        first_stop = math.ceil(self.body.ceiling(low) / STOP_SPACING) * STOP_SPACING
        total = 0
        # The allowed gradient grows evenly from the first stop to the surface.
        for stop in range(first_stop, 0, -STOP_SPACING):
            if stop < self.depth:
                self._spend(stop, (self.depth - stop) / ASCENT_RATE)
            next_stop = stop - STOP_SPACING
            gradient = high + (low - high) * next_stop / first_stop
            if self.body.ceiling(gradient) <= next_stop:
                continue  # clean already; not worth changing the gas
            better = self._best_gas()
            note = "switch gas" if better != self.gas else ""
            self.gas = better
            waited = 0
            while self.body.ceiling(gradient) > next_stop:
                self._spend(self.depth, 1)
                waited += 1
                if waited > MAX_STOP_MINUTES:
                    raise PlanError(f"the stop at {stop} m would never end")
            self._row("stop", waited, note)
            total += waited
        travel = self.depth / ASCENT_RATE
        self._spend(0, travel)
        self._row("surface", travel)
        return total

    def report(self, stop_minutes: int) -> None:
        kind = f"{stop_minutes} min of stops" if stop_minutes else "no stops needed"
        print(f"deepest {self.deepest:.0f} m, run time {self.runtime:.0f} min, {kind}")
        tissue, load = self.body.leading_tissue()
        print(f"leading tissue {tissue} at {load:.0f}%, oxygen clock {self.body.oxygen_clock:.0%}")
        for name, litres in self.used.items():
            print(f"gas {name}: {litres:.0f} litres{self._tank_note(name, litres)}")
        if self.body.oxygen_clock > 0.8:
            self.warnings.append("oxygen clock above 80%")
        for warning in self.warnings:
            print(f"warning: {warning}")

    def _tank_note(self, name: str, litres: float) -> str:
        tank = self.settings.tanks.get(name)
        if tank is None:
            return ""
        left = (tank.content - litres) / tank.litres
        if left < 0:
            self.warnings.append(f"{name} runs out before the end of the dive")
            return f" of {tank.content:.0f}"
        if left < RESERVE_BAR:
            self.warnings.append(f"{name} is below the reserve of {RESERVE_BAR} bar")
        return f" of {tank.content:.0f}, {left:.0f} bar left"


class Planner:
    """Carries out the commands of the input."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.body = Body()
        self.dive: Dive | None = None
        self.commands = {
            "gf": self.set_gradients,
            "sac": self.set_breathing_rate,
            "gas": self.add_gas,
            "tank": self.add_tank,
            "dive": self.start_dive,
            "level": self.add_level,
            "surface": self.end_dive,
        }

    def run(self, lines: list[str]) -> None:
        for number, raw in enumerate(lines, 1):
            words = raw.partition("#")[0].split()
            if not words:
                continue
            try:
                command = self.commands.get(words[0])
                if command is None:
                    raise PlanError(f"unknown command {words[0]!r}")
                command(words[1:])
            except PlanError as error:
                print(f"line {number}: {error}")
        if self.dive:
            print("end of input: the diver is brought up")
            self.end_dive(["0"])

    def set_gradients(self, args: list[str]) -> None:
        low, high = numbers(args, 2, "gf LOW HIGH")
        if not 10 <= low <= high <= 100:
            raise PlanError("gradient factors need 10 <= LOW <= HIGH <= 100")
        self.settings.gf_low, self.settings.gf_high = low / 100, high / 100

    def set_breathing_rate(self, args: list[str]) -> None:
        (rate,) = numbers(args, 1, "sac LITRES")
        if not 5 <= rate <= 100:
            raise PlanError(f"breathing rate {rate:g} is not believable")
        self.settings.breathing_rate = rate

    def add_gas(self, args: list[str]) -> None:
        if len(args) != 2:
            raise PlanError("usage: gas NAME O2")
        (percent,) = numbers(args[1:], 1, "gas NAME O2")
        if not 5 <= percent <= 100:
            raise PlanError(f"oxygen must be 5 to 100 percent, not {percent:g}")
        gas = Gas(args[0], percent / 100)
        self.settings.gases[gas.name] = gas
        depths = f"{gas.deepest(MAX_PPO2_BOTTOM):.0f} m, {gas.deepest(MAX_PPO2_DECO):.0f} m for stops"
        print(f"gas {gas.name}: {percent:g}% oxygen, usable to {depths}")

    def add_tank(self, args: list[str]) -> None:
        litres, bar = numbers(args[1:], 2, "tank GAS LITRES BAR")
        gas = self.find_gas(args[0])
        if litres == 0:
            raise PlanError("a tank needs a volume")
        self.settings.tanks[gas.name] = Tank(litres, bar)

    def start_dive(self, args: list[str]) -> None:
        if self.dive:
            raise PlanError(f"still diving {self.dive.title!r}")
        self.dive = Dive(" ".join(args) or "untitled", self.body, self.settings)

    def add_level(self, args: list[str]) -> None:
        dive = self.current_dive()
        depth, minutes = numbers(args[:2], 2, "level DEPTH MINUTES [GAS]")
        if not 0 < depth <= 150:
            raise PlanError(f"depth {depth:g} m is out of range")
        dive.level(depth, minutes, self.find_gas(args[2]) if len(args) > 2 else None)

    def end_dive(self, args: list[str]) -> None:
        (rest,) = numbers(args, 1, "surface MINUTES")
        dive = self.current_dive()
        self.dive = None
        if dive.gas is None:
            raise PlanError(f"dive {dive.title!r} has no levels")
        dive.report(dive.ascend())
        if rest:
            self.body.rest(rest)
            tissue, load = self.body.leading_tissue()
            print(f"after {rest:.0f} min at the surface: tissue {tissue} at {load:.0f}%")

    def current_dive(self) -> Dive:
        if self.dive is None:
            raise PlanError("no dive has been started")
        return self.dive

    def find_gas(self, name: str) -> Gas:
        if name not in self.settings.gases:
            raise PlanError(f"unknown gas {name!r}")
        return self.settings.gases[name]


def numbers(args: list[str], count: int, usage: str) -> list[float]:
    """Read exactly count non-negative finite numbers."""
    if len(args) != count:
        raise PlanError(f"usage: {usage}")
    try:
        values = [float(a) for a in args]
    except ValueError:
        raise PlanError(f"usage: {usage}") from None
    if not all(math.isfinite(v) and v >= 0 for v in values):
        raise PlanError("numbers must not be negative")
    return values


if __name__ == "__main__":
    Planner().run(sys.stdin.read().splitlines())
