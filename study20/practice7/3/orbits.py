"""A desk calculator for two-body orbits.

Vectors are plain tuples, units are kilometres, seconds and degrees.
Statements (one per line, '--' begins a comment):

    body NAME MU RADIUS
    orbit NAME around BODY a=... e=... [i=... node=... peri=... anomaly=...]
    orbit NAME around BODY from X Y Z VX VY VZ
    show NAME
    track NAME for SECONDS every SECONDS
    transfer NAME to NAME
    meet NAME NAME within KM for SECONDS every SECONDS
"""

import math
import sys
from typing import Callable, Iterator, NamedTuple

Vector = tuple[float, float, float]
TURN = 2 * math.pi


class OrbitError(Exception):
    pass


class Body(NamedTuple):
    name: str
    mu: float
    radius: float


def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b))


def cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def combine(p: float, a: Vector, q: float, b: Vector) -> Vector:
    x, y, z = (p * s + q * t for s, t in zip(a, b))
    return x, y, z


def norm(a: Vector) -> float:
    return math.sqrt(dot(a, a))


def angle_between(a: Vector, b: Vector) -> float:
    cosine = dot(a, b) / (norm(a) * norm(b))
    return math.acos(max(-1.0, min(1.0, cosine)))


def solve_kepler(mean: float, e: float) -> float:
    """Eccentric anomaly for a mean anomaly, by Newton's method."""
    mean = math.remainder(mean, TURN)
    guess = mean if e < 0.8 else math.copysign(math.pi, mean)
    for _ in range(50):
        step = (guess - e * math.sin(guess) - mean) / (1 - e * math.cos(guess))
        guess -= step
        if abs(step) < 1e-13:
            return guess
    raise OrbitError("Kepler's equation did not converge")


class Orbit:
    """A closed orbit given by its elements; angles are kept in radians."""

    __slots__ = ("name", "body", "a", "e", "i", "node", "peri", "mean0")

    def __init__(self, name: str, body: Body, a: float, e: float, i: float = 0.0,
                 node: float = 0.0, peri: float = 0.0, mean0: float = 0.0) -> None:
        if not 0 <= e < 1:
            raise OrbitError(f"eccentricity {e:g} is not that of a closed orbit")
        if a <= 0:
            raise OrbitError("the semi-major axis must be positive")
        if not 0 <= i <= math.pi:
            raise OrbitError("the inclination must be from 0 to 180 degrees")
        self.name, self.body = name, body
        self.a, self.e, self.i = a, e, i
        self.node, self.peri, self.mean0 = node % TURN, peri % TURN, mean0 % TURN

    @classmethod
    def from_state(cls, name: str, body: Body, r: Vector, v: Vector) -> "Orbit":
        distance, speed = norm(r), norm(v)
        if distance == 0:
            raise OrbitError("the position is the centre of the body")
        h = cross(r, v)
        if norm(h) < 1e-9 * distance * max(speed, 1e-9):
            raise OrbitError("the motion is straight up or down")
        energy = speed ** 2 / 2 - body.mu / distance
        if energy >= 0:
            excess = math.sqrt(2 * energy)
            raise OrbitError(f"{name} escapes, with {excess:.3f} km/s to spare")
        a = -body.mu / (2 * energy)
        towards = combine(speed ** 2 - body.mu / distance, r, -dot(r, v), v)
        e_vector = combine(1 / body.mu, towards, 0.0, r)
        e = norm(e_vector)
        inclination = math.acos(max(-1.0, min(1.0, h[2] / norm(h))))

        # With no tilt the node is taken along x, with no eccentricity the
        # periapsis is taken at the node.
        line: Vector = (-h[1], h[0], 0.0)
        if math.sin(inclination) < 1e-10:
            line = (1.0, 0.0, 0.0)
        node = math.atan2(line[1], line[0])
        across = cross(h, line)

        def around(u: Vector) -> float:
            return math.atan2(dot(u, across) / norm(across), dot(u, line) / norm(line))

        peri = around(e_vector) if e > 1e-10 else 0.0
        true = around(r) - peri
        eccentric = 2 * math.atan2(math.sqrt(1 - e) * math.sin(true / 2),
                                   math.sqrt(1 + e) * math.cos(true / 2))
        return cls(name, body, a, e, inclination, node, peri,
                   eccentric - e * math.sin(eccentric))

    @property
    def motion(self) -> float:
        return math.sqrt(self.body.mu / self.a ** 3)

    @property
    def period(self) -> float:
        return TURN / self.motion

    @property
    def periapsis(self) -> float:
        return self.a * (1 - self.e)

    @property
    def apoapsis(self) -> float:
        return self.a * (1 + self.e)

    def speed_at(self, distance: float) -> float:
        return math.sqrt(self.body.mu * (2 / distance - 1 / self.a))

    def axes(self) -> tuple[Vector, Vector]:
        """Unit vectors to the periapsis and, in the plane, 90 degrees ahead."""
        cn, sn = math.cos(self.node), math.sin(self.node)
        ci, si = math.cos(self.i), math.sin(self.i)
        along: Vector = (cn, sn, 0.0)
        ahead: Vector = (-sn * ci, cn * ci, si)
        cp, sp = math.cos(self.peri), math.sin(self.peri)
        return combine(cp, along, sp, ahead), combine(-sp, along, cp, ahead)

    def normal(self) -> Vector:
        return cross(*self.axes())

    def state(self, t: float) -> tuple[Vector, Vector]:
        big_e = solve_kepler(self.mean0 + self.motion * t, self.e)
        p, q = self.axes()
        shrink = math.sqrt(1 - self.e ** 2)
        rate = self.motion / (1 - self.e * math.cos(big_e))
        position = combine(self.a * (math.cos(big_e) - self.e), p,
                           self.a * shrink * math.sin(big_e), q)
        velocity = combine(-self.a * rate * math.sin(big_e), p,
                           self.a * shrink * rate * math.cos(big_e), q)
        return position, velocity


def as_time(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    text = f"{hours:02d}:{minutes:02d}:{rest:02d}"
    return f"{days}d {text}" if days else text


def as_vector(v: Vector, digits: int) -> str:
    # Adding zero turns a rounded -0.0 into 0.0.
    return "(" + ", ".join(f"{round(x, digits) + 0.0:.{digits}f}" for x in v) + ")"


def steps(duration: float, every: float) -> Iterator[float]:
    if every <= 0 or duration < 0:
        raise OrbitError("the times must be positive")
    if duration / every > 5000:
        raise OrbitError("that is more than 5000 steps")
    for k in range(int(duration / every + 1e-9) + 1):
        yield k * every


class Calculator:
    def __init__(self) -> None:
        self.bodies: dict[str, Body] = {}
        self.orbits: dict[str, Orbit] = {}
        self.verbs: dict[str, Callable[[list[str]], None]] = {
            "body": self.define_body,
            "orbit": self.define_orbit,
            "show": self.show,
            "track": self.track,
            "transfer": self.transfer,
            "meet": self.meet,
        }

    def execute(self, line: str) -> None:
        words = line.split()
        verb = self.verbs.get(words[0])
        if verb is None:
            raise OrbitError(f"I do not know how to {words[0]}")
        verb(words[1:])

    def find(self, name: str) -> Orbit:
        try:
            return self.orbits[name]
        except KeyError:
            raise OrbitError(f"no orbit is called {name}") from None

    def define_body(self, words: list[str]) -> None:
        name, mu, radius = words
        body = Body(name, float(mu), float(radius))
        if body.mu <= 0 or body.radius < 0:
            raise OrbitError(f"{name} needs a positive mu and radius")
        self.bodies[name] = body

    def define_orbit(self, words: list[str]) -> None:
        name, around, body_name, *rest = words
        if around != "around" or not rest:
            raise ValueError("incomplete orbit")
        if body_name not in self.bodies:
            raise OrbitError(f"no body is called {body_name}")
        body = self.bodies[body_name]
        if rest[0] == "from":
            x, y, z, vx, vy, vz = map(float, rest[1:])
            orbit = Orbit.from_state(name, body, (x, y, z), (vx, vy, vz))
        else:
            given = dict(item.split("=") for item in rest)
            values = {key: float(value) for key, value in given.items()}
            unknown = values.keys() - {"a", "e", "i", "node", "peri", "anomaly"}
            if unknown:
                raise OrbitError("unknown element " + ", ".join(sorted(unknown)))
            if "a" not in values:
                raise OrbitError("the semi-major axis a is missing")
            angles = [math.radians(values.get(key, 0.0))
                      for key in ("i", "node", "peri", "anomaly")]
            orbit = Orbit(name, body, values["a"], values.get("e", 0.0), *angles)
        self.orbits[name] = orbit
        if orbit.periapsis < body.radius:
            print(f"warning: {name} runs into {body.name}")

    def show(self, words: list[str]) -> None:
        name, = words
        o = self.find(name)
        angles = " ".join(f"{label}={math.degrees(value):.2f}" for label, value in
                          (("i", o.i), ("node", o.node), ("peri", o.peri),
                           ("anomaly", o.mean0)))
        print(f"{o.name}: a={o.a:.1f} e={o.e:.5f} {angles}")
        for label, distance in (("lowest", o.periapsis), ("highest", o.apoapsis)):
            print(f"  {label:<8}{distance - o.body.radius:>10.1f} km above {o.body.name}"
                  f" at {o.speed_at(distance):.3f} km/s")
        print(f"  period  {as_time(o.period)}")

    def track(self, words: list[str]) -> None:
        name, _, duration, _, every = words
        o = self.find(name)
        times = list(steps(float(duration), float(every)))
        print(f"track of {name}")
        for t in times:
            r, v = o.state(t)
            distance = norm(r)
            latitude = math.degrees(math.asin(r[2] / distance))
            print(f"  {as_time(t):>8} {as_vector(r, 1)} alt {distance - o.body.radius:.1f}"
                  f" lat {latitude:+.1f} speed {norm(v):.3f}")

    def transfer(self, words: list[str]) -> None:
        """Hohmann transfer between circles, turning the plane at the far end."""
        first, _, second = words
        a, b = self.find(first), self.find(second)
        if a.body != b.body:
            raise OrbitError(f"{first} and {second} go around different bodies")
        if max(a.e, b.e) > 0.01:
            raise OrbitError("a transfer needs two nearly circular orbits")
        low, high = sorted((a.a, b.a))
        middle = Orbit("transfer", a.body, (low + high) / 2, (high - low) / (high + low))
        tilt = angle_between(a.normal(), b.normal())
        inner = middle.speed_at(low) - math.sqrt(a.body.mu / low)
        slow, target = middle.speed_at(high), math.sqrt(a.body.mu / high)
        outer = math.sqrt(slow ** 2 + target ** 2 - 2 * slow * target * math.cos(tilt))
        burns = [inner, outer] if a.a <= b.a else [outer, inner]
        print(f"transfer {first} to {second}")
        print("  burns   " + " + ".join(f"{burn:.3f}" for burn in burns)
              + f" = {sum(burns):.3f} km/s")
        print(f"  coast   {as_time(middle.period / 2)}")
        if tilt > 1e-6:
            print(f"  plane   turned by {math.degrees(tilt):.2f} degrees")
        # The target must lead by what it does not cover in a half turn.
        lead = math.degrees(math.pi - b.motion * middle.period / 2)
        print(f"  lead    {math.remainder(lead, 360):.1f} degrees")

    def meet(self, words: list[str]) -> None:
        first, second, _, limit, _, duration, _, every = words
        a, b = self.find(first), self.find(second)
        if a.body != b.body:
            raise OrbitError(f"{first} and {second} go around different bodies")

        def gap(t: float) -> float:
            return norm(combine(1.0, a.state(t)[0], -1.0, b.state(t)[0]))

        times = list(steps(float(duration), float(every)))
        gaps = [gap(t) for t in times]
        found = 0
        for k in range(1, len(times) - 1):
            if gaps[k - 1] >= gaps[k] < gaps[k + 1]:
                low, high = times[k - 1], times[k + 1]
                while high - low > 0.01:
                    third = (high - low) / 3
                    if gap(low + third) < gap(high - third):
                        high -= third
                    else:
                        low += third
                closest = gap((low + high) / 2)
                if closest <= float(limit):
                    found += 1
                    print(f"  {first} and {second} pass at {closest:.1f} km"
                          f" after {as_time((low + high) / 2)}")
        if not found:
            print(f"  {first} and {second} stay more than {float(limit):g} km apart"
                  f" (least {min(gaps):.0f} at the times tried)")


def main() -> None:
    calculator = Calculator()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("--")[0].strip()
        if not line:
            continue
        try:
            calculator.execute(line)
        except OrbitError as error:
            print(f"line {number}: {error}")
        except (ValueError, OverflowError):
            print(f"line {number}: cannot make sense of {line!r}")


if __name__ == "__main__":
    main()
