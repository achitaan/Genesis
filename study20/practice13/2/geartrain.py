"""Gear train calculator.

Describes machines built from shafts joined by gears, worms, belts and
chains, and works out speeds, directions, torques and losses.

    machine Winch
    gear A 18 on motor module 2     a gear with 18 teeth on the shaft 'motor'
    worm W 1 on motor               a worm with 1 start
    pulley P 80 on motor            a pulley of 80 mm diameter
    sprocket S 15 on motor
    mesh A B efficiency 97          gears, or a worm and a gear
    belt P Q                        also: belt P Q crossed
    chain S T
    drive motor 1450 rpm 2 kW       the shaft with the motor and its rating
    load drum 100 Nm                a torque taken from a shaft

Speeds are exact fractions until printed, so that two routes to one shaft can
be compared without rounding.  Positive speeds are anticlockwise.
"""

import math
import sys
from collections import deque
from dataclasses import dataclass, field
from fractions import Fraction

STANDARD_MODULES = [Fraction(text) for text in
                    "0.5 0.8 1 1.25 1.5 2 2.5 3 4 5 6 8 10 12 16 20".split()]
FEWEST_TEETH = 17       # standard 20 degree teeth are undercut below this
MAX_BELT_SPEED = 35     # metres per second
DEFAULT_EFFICIENCY = {"mesh": 98, "worm": 70, "belt": 95, "chain": 97}
WHEEL_KINDS = ("gear", "worm", "pulley", "sprocket")


class GearError(Exception):
    pass


@dataclass(frozen=True)
class Wheel:
    kind: str
    name: str
    size: Fraction                  # teeth, starts or millimetres of diameter
    shaft: str
    module: Fraction | None = None

    @property
    def diameter(self) -> Fraction | None:
        """Pitch diameter in millimetres, if it is known."""
        if self.kind == "pulley":
            return self.size
        if self.kind == "gear" and self.module:
            return self.size * self.module
        return None


@dataclass(frozen=True)
class Joint:
    """Two wheels passing motion between their shafts."""

    kind: str
    first: Wheel
    second: Wheel
    reverses: bool
    efficiency: float

    def ratio_from(self, shaft: str) -> Fraction:
        """Signed speed of the other shaft per turn of this one."""
        here, there = self.oriented(shaft)
        ratio = here.size / there.size
        return -ratio if self.reverses else ratio

    def oriented(self, shaft: str) -> tuple[Wheel, Wheel]:
        """The wheels, starting with the one on the given shaft."""
        if self.first.shaft == shaft:
            return self.first, self.second
        return self.second, self.first

    def __str__(self) -> str:
        return f"{self.first.name}-{self.second.name}"


@dataclass
class Machine:
    name: str
    wheels: dict[str, Wheel] = field(default_factory=dict)
    joints: list[Joint] = field(default_factory=list)
    loads: dict[str, float] = field(default_factory=dict)
    drive: str | None = None
    drive_speed: Fraction = Fraction(0)
    rated_power: float = 0.0        # watts
    faulty: bool = False

    def shafts(self) -> list[str]:
        return list(dict.fromkeys(wheel.shaft for wheel in self.wheels.values()))


@dataclass
class Motion:
    """Speeds of all driven shafts and the joint through which each is driven."""

    speeds: dict[str, Fraction]
    driven_by: dict[str, tuple[Joint, str]]     # shaft -> joint, driving shaft
    closing: list[Joint]                        # joints which complete a loop
    clashes: list[str]


# ------------------------------------------------------------------ parsing

def positive(text: str, what: str) -> Fraction:
    try:
        value = Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise GearError(f"{what} must be a number, not '{text}'") from None
    if value <= 0:
        raise GearError(f"{what} must be above zero")
    return value


def add_wheel(machine: Machine, kind: str, name: str, size: str, shaft: str,
              module: str | None = None) -> None:
    if name in machine.wheels:
        raise GearError(f"there is already a wheel called {name}")
    what = {"pulley": "diameter", "worm": "number of starts"}.get(kind, "number of teeth")
    amount = positive(size, what)
    if kind != "pulley" and amount.denominator != 1:
        raise GearError(f"{what} must be whole")
    if module and kind != "gear":
        raise GearError(f"a {kind} has no module")
    machine.wheels[name] = Wheel(kind, name, amount, shaft,
                                 positive(module, "module") if module else None)


def check_pair(kind: str, first: Wheel, second: Wheel) -> str:
    """Return the kind of joint, or explain why the wheels cannot be joined."""
    if first.shaft == second.shaft:
        raise GearError(f"{first.name} and {second.name} are on the same shaft")
    wheels = {first.kind, second.kind}
    if kind == "mesh":
        if wheels == {"gear", "worm"}:
            return "worm"
        if wheels != {"gear"}:
            raise GearError(f"a {first.kind} cannot mesh with a {second.kind}")
        if first.module and second.module and first.module != second.module:
            raise GearError(f"modules differ: {first.name} has {float(first.module):g}, "
                            f"{second.name} has {float(second.module):g}")
    else:
        needed = "pulley" if kind == "belt" else "sprocket"
        if wheels != {needed}:
            raise GearError(f"a {kind} needs two {needed}s")
    return kind


def add_joint(machine: Machine, kind: str, names: list[str], options: list[str]) -> None:
    for name in names:
        if name not in machine.wheels:
            raise GearError(f"there is no wheel called {name}")
    first, second = (machine.wheels[name] for name in names)
    joint_kind = check_pair(kind, first, second)

    crossed = kind == "belt" and options[:1] == ["crossed"]
    if crossed:
        options = options[1:]
    percent: Fraction | int = DEFAULT_EFFICIENCY[joint_kind]
    match options:
        case []:
            pass
        case ["efficiency", text]:
            percent = positive(text, "efficiency")
            if percent > 100:
                raise GearError("efficiency cannot be above 100")
        case _:
            raise GearError(f"cannot understand '{' '.join(options)}'")
    reverses = crossed or joint_kind == "mesh"
    machine.joints.append(Joint(joint_kind, first, second, reverses, float(percent) / 100))


def add_line(machine: Machine, words: list[str]) -> None:
    match words:
        case [kind, name, size, "on", shaft] if kind in WHEEL_KINDS:
            add_wheel(machine, kind, name, size, shaft)
        case [kind, name, size, "on", shaft, "module", module] if kind in WHEEL_KINDS:
            add_wheel(machine, kind, name, size, shaft, module)
        case ["mesh" | "belt" | "chain" as kind, first, second, *options]:
            add_joint(machine, kind, [first, second], options)
        case ["drive", shaft, speed, "rpm", power, "kW"]:
            if machine.drive:
                raise GearError(f"{machine.drive} is already the driven shaft")
            if shaft not in machine.shafts():
                raise GearError(f"nothing is mounted on shaft {shaft}")
            machine.drive_speed = positive(speed, "speed")
            machine.rated_power = 1000 * float(positive(power, "power"))
            machine.drive = shaft
        case ["load", shaft, torque, "Nm"]:
            if shaft not in machine.shafts():
                raise GearError(f"nothing is mounted on shaft {shaft}")
            load = float(positive(torque, "torque"))
            machine.loads[shaft] = machine.loads.get(shaft, 0.0) + load
        case _:
            raise GearError(f"cannot understand '{' '.join(words)}'")


def read_machines(lines: list[str]) -> list[Machine]:
    machines: list[Machine] = []
    for number, raw in enumerate(lines, 1):
        words = raw.partition("#")[0].split()
        if not words:
            continue
        if words[0] == "machine":
            machines.append(Machine(" ".join(words[1:]) or "unnamed"))
            continue
        try:
            if not machines:
                raise GearError("no machine has been started")
            add_line(machines[-1], words)
        except GearError as error:
            print(f"line {number}: {error}")
            if machines:
                machines[-1].faulty = True
    return machines


# --------------------------------------------------------------- mechanics

def find_motion(machine: Machine) -> Motion:
    """Follow the motion outwards from the drive shaft, breadth first."""
    assert machine.drive is not None
    motion = Motion({machine.drive: machine.drive_speed}, {}, [], [])
    queue = deque([machine.drive])
    used: set[int] = set()
    while queue:
        shaft = queue.popleft()
        for index, joint in enumerate(machine.joints):
            if index in used or shaft not in (joint.first.shaft, joint.second.shaft):
                continue
            used.add(index)
            driver, driven = joint.oriented(shaft)
            if joint.kind == "worm" and driver.kind != "worm":
                motion.clashes.append(f"{driver.name} cannot drive the worm {driven.name}")
                continue
            speed = motion.speeds[shaft] * joint.ratio_from(shaft)
            other = driven.shaft
            if other not in motion.speeds:
                motion.speeds[other] = speed
                motion.driven_by[other] = (joint, shaft)
                queue.append(other)
            elif motion.speeds[other] == speed:
                motion.closing.append(joint)
            else:
                motion.clashes.append(
                    f"locked: {joint} would turn {other} at {float(speed):.2f} rpm, "
                    f"but it already turns at {float(motion.speeds[other]):.2f} rpm")
    return motion


def find_torques(machine: Machine, motion: Motion) -> dict[str, float]:
    """Torque each shaft must be given to carry its own load and those beyond it."""
    torques = {shaft: machine.loads.get(shaft, 0.0) for shaft in motion.speeds}
    # Shafts were reached from the drive outwards, so go back in reverse.
    for shaft in reversed(motion.speeds):
        if shaft in motion.driven_by:
            joint, driver = motion.driven_by[shaft]
            ratio = float(abs(joint.ratio_from(driver)))
            torques[driver] += torques[shaft] * ratio / joint.efficiency
    return torques


def power(torque: float, speed: Fraction) -> float:
    return torque * abs(float(speed)) * 2 * math.pi / 60


def advice(machine: Machine, motion: Motion) -> list[str]:
    """Points of good practice which the machine does not follow."""
    found = []
    for wheel in machine.wheels.values():
        if wheel.kind == "gear" and wheel.size < FEWEST_TEETH:
            found.append(f"gear {wheel.name} has only {wheel.size} teeth and will be undercut")
        if wheel.module and wheel.module not in STANDARD_MODULES:
            found.append(f"gear {wheel.name} has the unusual module {float(wheel.module):g}")
    for joint in machine.joints:
        if joint.kind == "mesh":
            common = math.gcd(int(joint.first.size), int(joint.second.size))
            if common > 1:
                turns = int(joint.second.size) // common
                found.append(f"{joint}: the same teeth meet every {turns} turns "
                             f"of {joint.first.name}, wear will be uneven")
        elif joint.kind == "belt" and joint.first.shaft in motion.speeds:
            speed = abs(motion.speeds[joint.first.shaft])
            metres = float(speed * joint.first.size) * math.pi / 60000
            if metres > MAX_BELT_SPEED:
                found.append(f"{joint}: the belt runs at {metres:.1f} m/s, "
                             f"above {MAX_BELT_SPEED}")
    return found


# ---------------------------------------------------------------- reporting

def describe_ratio(ratio: Fraction) -> str:
    size = abs(ratio)
    if size >= 1:
        return f"1:{float(size):.4g}"
    return f"{float(1 / size):.4g}:1"


def print_joints(machine: Machine) -> None:
    print("joints (ratio, centre distance):")
    for joint in machine.joints:
        ratio = describe_ratio(joint.ratio_from(joint.first.shaft))
        diameters = joint.first.diameter, joint.second.diameter
        distance = ""
        if joint.kind == "mesh" and all(diameters):
            distance = f"{float(sum(diameters) / 2):g} mm"
        print(f"  {str(joint):<10} {joint.kind:<6} {ratio:<10} {distance}".rstrip())


def print_shafts(machine: Machine, motion: Motion, torques: dict[str, float]) -> None:
    print(f"  {'shaft':<10}{'rpm':>10}  {'turns':<14}{'torque Nm':>10}{'power W':>10}")
    for shaft, speed in motion.speeds.items():
        direction = "anticlockwise" if speed > 0 else "clockwise"
        torque = torques[shaft]
        print(f"  {shaft:<10}{abs(float(speed)):>10.2f}  {direction:<14}"
              f"{torque:>10.2f}{power(torque, speed):>10.1f}")


def print_power(machine: Machine, motion: Motion, torques: dict[str, float]) -> None:
    useful = sum(power(load, motion.speeds[shaft])
                 for shaft, load in machine.loads.items() if shaft in motion.speeds)
    if not useful:
        print("nothing is loaded")
        return
    needed = power(torques[machine.drive], machine.drive_speed)
    share = needed / machine.rated_power
    print(f"useful power {useful:.1f} W of {needed:.1f} W, "
          f"efficiency {100 * useful / needed:.1f}%")
    verdict = "OVERLOADED" if share > 1 else "ok"
    print(f"motor used at {100 * share:.0f}% of its rating, {verdict}")


def report(machine: Machine) -> None:
    print(f"== {machine.name} ==")
    if machine.faulty:
        print("skipped because of the errors above\n")
        return
    if not machine.drive:
        print("no shaft is driven\n")
        return
    motion = find_motion(machine)
    if machine.joints:
        print_joints(machine)
    if motion.clashes:
        for clash in motion.clashes:
            print(clash)
        print("the machine cannot run\n")
        return
    torques = find_torques(machine, motion)
    print_shafts(machine, motion, torques)
    print_power(machine, motion, torques)
    if motion.closing:
        # How two routes share a load depends on stiffness, which is not known.
        listed = ", ".join(map(str, motion.closing))
        print(f"note: {listed} closes a loop in step, taken as carrying no torque")
    idle = [shaft for shaft in machine.shafts() if shaft not in motion.speeds]
    if idle:
        print(f"note: standing still: {', '.join(idle)}")
    for remark in advice(machine, motion):
        print(f"note: {remark}")
    print()


def main() -> None:
    machines = read_machines(sys.stdin.read().splitlines())
    if machines:
        print()
    for machine in machines:
        report(machine)
    print(f"{len(machines)} machines")


if __name__ == "__main__":
    main()
