"""Reactions, shear, bending moment and deflection of simply supported
and cantilever beams.

Input, one command per line (# starts a comment):

    beam NAME simple|cantilever LENGTH_M
    stiffness E_GPA I_CM4
    point POSITION_M FORCE_KN
    udl START_M END_M KN_PER_M
    couple POSITION_M MOMENT_KNM
    limit RATIO            (allowed deflection is span / RATIO)
    solve

A simple beam is pinned at x=0 and on a roller at x=LENGTH. A cantilever
is fixed at x=0. Downward forces and clockwise couples are positive.
"""
import sys
from dataclasses import dataclass, field

STATIONS = 400
TABLE_ROWS = 8


class InputError(Exception):
    """A line that cannot be accepted, with a message for the user."""


@dataclass(frozen=True)
class PointLoad:
    at: float
    force: float

    def resultant(self):
        return self.force

    def moment_about_origin(self):
        return self.force * self.at

    def shear(self, x):
        return -self.force if x >= self.at else 0.0

    def moment(self, x):
        return -self.force * (x - self.at) if x >= self.at else 0.0

    def describe(self):
        return f"point  {self.force:g} kN at {self.at:g} m"


@dataclass(frozen=True)
class UniformLoad:
    start: float
    end: float
    rate: float

    def resultant(self):
        return self.rate * (self.end - self.start)

    def moment_about_origin(self):
        return self.resultant() * (self.start + self.end) / 2

    def shear(self, x):
        covered = min(max(x - self.start, 0.0), self.end - self.start)
        return -self.rate * covered

    def moment(self, x):
        covered = min(max(x - self.start, 0.0), self.end - self.start)
        return -self.rate * covered * (x - self.start - covered / 2)

    def describe(self):
        return f"udl    {self.rate:g} kN/m from {self.start:g} to {self.end:g} m"


@dataclass(frozen=True)
class Couple:
    at: float
    value: float

    def resultant(self):
        return 0.0

    def moment_about_origin(self):
        return self.value

    def shear(self, x):
        return 0.0

    def moment(self, x):
        return self.value if x >= self.at else 0.0

    def describe(self):
        return f"couple {self.value:g} kNm at {self.at:g} m"


@dataclass
class Beam:
    name: str
    support: str
    length: float
    loads: list = field(default_factory=list)
    modulus: float | None = None
    inertia: float | None = None
    limit: float = 360.0

    def reactions(self):
        """Return (vertical at x=0, vertical at x=L, fixing moment at x=0)."""
        total = sum(load.resultant() for load in self.loads)
        about_origin = sum(load.moment_about_origin() for load in self.loads)
        if self.support == "simple":
            right = about_origin / self.length
            return total - right, right, 0.0
        return total, 0.0, -about_origin

    def internal_forces(self, x):
        left, _, fixing = self.reactions()
        shear = left + sum(load.shear(x) for load in self.loads)
        moment = fixing + left * x + sum(load.moment(x) for load in self.loads)
        return shear, moment

    def stations(self):
        points = {self.length * i / STATIONS for i in range(STATIONS + 1)}
        for load in self.loads:
            if isinstance(load, UniformLoad):
                points.update((load.start, load.end))
            else:
                # Sample on both sides of a jump.
                points.update((load.at, max(load.at - 1e-9, 0.0)))
        return sorted(points)

    def deflections(self, xs):
        """Integrate curvature twice, then fit the support conditions."""
        rigidity = self.modulus * 1e6 * self.inertia * 1e-8  # kN m^2
        slope = [0.0]
        sag = [0.0]
        previous = self.internal_forces(xs[0])[1]
        for a, b in zip(xs, xs[1:]):
            current = self.internal_forces(b)[1]
            step = b - a
            slope.append(slope[-1] + (previous + current) / 2 * step / rigidity)
            sag.append(sag[-1] + (slope[-2] + slope[-1]) / 2 * step)
            previous = current
        if self.support == "simple":
            tilt = sag[-1] / self.length
            sag = [y - tilt * x for x, y in zip(xs, sag)]
        # Positive result means the beam moved downwards, in millimetres.
        return [-y * 1000 for y in sag]


def extreme(xs, values):
    index = max(range(len(values)), key=lambda i: abs(values[i]))
    return values[index], xs[index]


def clean(value, digits=2):
    text = f"{value:.{digits}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def report(beam):
    lines = [f"== {beam.name}: {beam.support}, L = {beam.length:g} m =="]
    if not beam.loads:
        lines.append("  no loads applied")
        return lines
    lines.extend(f"  {load.describe()}" for load in beam.loads)
    left, right, fixing = beam.reactions()
    if beam.support == "simple":
        lines.append(f"  R_left  = {clean(left)} kN")
        lines.append(f"  R_right = {clean(right)} kN")
        for label, value in (("left", left), ("right", right)):
            if value < -1e-9:
                lines.append(f"  warning: {label} support is in uplift")
    else:
        lines.append(f"  R_wall  = {clean(left)} kN")
        lines.append(f"  M_wall  = {clean(fixing)} kNm")

    xs = beam.stations()
    forces = [beam.internal_forces(x) for x in xs]
    shear, at_shear = extreme(xs, [f[0] for f in forces])
    moment, at_moment = extreme(xs, [f[1] for f in forces])
    lines.append(f"  max shear  {clean(shear)} kN at {at_shear:.2f} m")
    lines.append(f"  max moment {clean(moment)} kNm at {at_moment:.2f} m")

    sags = None
    if beam.modulus is not None:
        sags = beam.deflections(xs)
        worst, at_worst = extreme(xs, sags)
        # A cantilever tip is judged like the middle of twice its length.
        span = beam.length if beam.support == "simple" else 2 * beam.length
        allowed = span / beam.limit * 1000
        verdict = "OK" if abs(worst) <= allowed else "FAIL"
        lines.append(f"  max deflection {clean(worst)} mm at {at_worst:.2f} m")
        lines.append(f"  allowed {allowed:.2f} mm (L/{beam.limit:g}): {verdict}")

    header = "       x        V        M" + ("     defl" if sags else "")
    lines.append(header)
    for i in range(TABLE_ROWS + 1):
        x = beam.length * i / TABLE_ROWS
        v, m = beam.internal_forces(x)
        row = f"  {x:6.2f} {clean(v):>8} {clean(m):>8}"
        if sags:
            nearest = min(range(len(xs)), key=lambda k: abs(xs[k] - x))
            row += f" {clean(sags[nearest]):>8}"
        lines.append(row)
    return lines


def number(token):
    try:
        value = float(token)
    except ValueError:
        raise InputError(f"not a number: {token}") from None
    if value != value or abs(value) > 1e9:
        raise InputError(f"number out of range: {token}")
    return value


class Session:
    ARITY = {"beam": 3, "stiffness": 2, "point": 2, "udl": 3,
             "couple": 2, "limit": 1, "solve": 0}

    def __init__(self):
        self.beam = None
        self.solved = 0

    def execute(self, words):
        command, *args = words
        if command not in self.ARITY:
            raise InputError(f"unknown command: {command}")
        if len(args) != self.ARITY[command]:
            raise InputError(f"{command} takes {self.ARITY[command]} argument(s)")
        if command != "beam" and self.beam is None:
            raise InputError(f"{command} before any beam")
        return getattr(self, "do_" + command)(*args) or []

    def on_beam(self, position):
        value = number(position)
        if not 0 <= value <= self.beam.length:
            raise InputError(f"position {value:g} is off the beam")
        return value

    def do_beam(self, name, support, length):
        self.beam = None
        if support not in ("simple", "cantilever"):
            raise InputError(f"unknown support type: {support}")
        span = number(length)
        if span <= 0:
            raise InputError("length must be positive")
        self.beam = Beam(name, support, span)

    def do_stiffness(self, modulus, inertia):
        e, i = number(modulus), number(inertia)
        if e <= 0 or i <= 0:
            raise InputError("stiffness values must be positive")
        self.beam.modulus, self.beam.inertia = e, i

    def do_point(self, at, force):
        self.beam.loads.append(PointLoad(self.on_beam(at), number(force)))

    def do_udl(self, start, end, rate):
        a, b = self.on_beam(start), self.on_beam(end)
        if b <= a:
            raise InputError("udl must end after it starts")
        self.beam.loads.append(UniformLoad(a, b, number(rate)))

    def do_couple(self, at, value):
        self.beam.loads.append(Couple(self.on_beam(at), number(value)))

    def do_limit(self, ratio):
        value = number(ratio)
        if value <= 0:
            raise InputError("limit ratio must be positive")
        self.beam.limit = value

    def do_solve(self):
        self.solved += 1
        return report(self.beam)


def main():
    session = Session()
    errors = 0
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            for out in session.execute(words):
                print(out)
        except InputError as exc:
            errors += 1
            print(f"line {line_number}: {exc}")
    print(f"solved {session.solved} beam(s), {errors} error(s)")


if __name__ == "__main__":
    main()
