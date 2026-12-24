"""Exact one-dimensional elastic collisions on an air track.

Directives:
    wall left|right X          optional reflecting walls
    cart NAME POS VEL MASS [RADIUS]
    restitution E              0 < E <= 1
    until T                    simulate up to time T and report
    probe NAME                 position and velocity now
    energy
Numbers may be integers, decimals or fractions such as 7/3.
"""

import heapq
import sys
from fractions import Fraction
from itertools import count, pairwise

EVENT_LIMIT = 2000


class LabError(Exception):
    pass


def number(text):
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise LabError(f"'{text}' is not a number") from None


def show(value):
    """Integers as they are, small fractions exactly, the rest to 6 places."""
    if value.denominator == 1:
        return str(value.numerator)
    if value.denominator <= 1000:
        return f"{value.numerator}/{value.denominator}"
    return f"~{float(value):.6f}"


class Cart:
    def __init__(self, name, position, velocity, mass, radius):
        self.name = name
        self._base = position
        self._since = Fraction(0)
        self.velocity = velocity
        self.mass = mass
        self.radius = radius
        self.version = 0
        self.hits = 0

    def position(self, time):
        return self._base + self.velocity * (time - self._since)

    def kick(self, time, velocity):
        self._base = self.position(time)
        self._since = time
        self.velocity = velocity
        self.version += 1
        self.hits += 1

    @property
    def momentum(self):
        return self.mass * self.velocity

    def kinetic(self):
        return self.mass * self.velocity**2 / 2


class Track:
    def __init__(self):
        self.carts = []
        self.walls = {}
        self.restitution = Fraction(1)
        self.now = Fraction(0)
        self.queue = []
        self.ticket = count()
        self.events = 0
        self.wall_impulse = Fraction(0)

    # ---- building the scene -------------------------------------------

    def add_wall(self, side, x):
        if side not in ("left", "right"):
            raise LabError("a wall is 'left' or 'right'")
        if side in self.walls:
            raise LabError(f"there is already a {side} wall")
        walls = {**self.walls, side: x}
        if len(walls) == 2 and walls["left"] >= walls["right"]:
            raise LabError("left wall must be left of right wall")
        for cart in self.carts:
            self._check_room(cart.position(self.now), cart.radius, walls)
        self.walls = walls
        self._schedule_all()

    def add_cart(self, name, position, velocity, mass, radius):
        if any(c.name == name for c in self.carts):
            raise LabError(f"cart {name} already exists")
        if mass <= 0:
            raise LabError("mass must be positive")
        if radius < 0:
            raise LabError("radius cannot be negative")
        self._check_room(position, radius, self.walls)
        for other in self.carts:
            gap = abs(other.position(self.now) - position)
            if gap <= other.radius + radius:
                raise LabError(f"cart {name} would touch {other.name}")
        cart = Cart(name, position, velocity, mass, radius)
        cart._since = self.now
        self.carts.append(cart)
        self.carts.sort(key=lambda c: c.position(self.now))
        self._schedule_all()

    @staticmethod
    def _check_room(position, radius, walls):
        if "left" in walls and position - radius <= walls["left"]:
            raise LabError("no room beside the left wall")
        if "right" in walls and position + radius >= walls["right"]:
            raise LabError("no room beside the right wall")

    def find(self, name):
        for cart in self.carts:
            if cart.name == name:
                return cart
        raise LabError(f"no cart called {name}")

    # ---- prediction ----------------------------------------------------

    def _push(self, time, kind, actors):
        stamp = tuple(c.version for c in actors)
        heapq.heappush(self.queue, (time, next(self.ticket), kind, actors, stamp))

    def _predict_pair(self, left, right):
        closing = left.velocity - right.velocity
        if closing > 0:
            gap = right.position(self.now) - left.position(self.now)
            gap -= left.radius + right.radius
            self._push(self.now + gap / closing, "pair", (left, right))

    def _predict_wall(self, cart):
        here = cart.position(self.now)
        if cart.velocity < 0 and "left" in self.walls:
            gap = here - cart.radius - self.walls["left"]
            self._push(self.now + gap / -cart.velocity, "left", (cart,))
        elif cart.velocity > 0 and "right" in self.walls:
            gap = self.walls["right"] - here - cart.radius
            self._push(self.now + gap / cart.velocity, "right", (cart,))

    def _schedule_around(self, cart):
        index = self.carts.index(cart)
        if index > 0:
            self._predict_pair(self.carts[index - 1], cart)
        if index + 1 < len(self.carts):
            self._predict_pair(cart, self.carts[index + 1])
        self._predict_wall(cart)

    def _schedule_all(self):
        self.queue.clear()
        for left, right in pairwise(self.carts):
            self._predict_pair(left, right)
        for cart in self.carts:
            self._predict_wall(cart)

    # ---- dynamics ------------------------------------------------------

    def _bounce_pair(self, a, b):
        e = self.restitution
        total = a.mass + b.mass
        shared = a.momentum + b.momentum
        va = (shared + b.mass * e * (b.velocity - a.velocity)) / total
        vb = (shared + a.mass * e * (a.velocity - b.velocity)) / total
        a.kick(self.now, va)
        b.kick(self.now, vb)

    def advance(self, target):
        if target < self.now:
            raise LabError("time cannot run backwards")
        log = []
        while self.queue and self.queue[0][0] <= target:
            time, _, kind, actors, stamp = heapq.heappop(self.queue)
            if stamp != tuple(c.version for c in actors):
                continue
            if self.events >= EVENT_LIMIT:
                raise LabError("too many collisions; stopping the clock")
            self.now = time
            self.events += 1
            if kind == "pair":
                a, b = actors
                if a.velocity <= b.velocity:
                    continue
                self._bounce_pair(a, b)
                what = f"{a.name} hits {b.name}"
            else:
                (cart,) = actors
                before = cart.momentum
                cart.kick(time, -cart.velocity * self.restitution)
                self.wall_impulse += before - cart.momentum
                what = f"{cart.name} bounces off {kind} wall"
            speeds = ", ".join(f"{c.name}={show(c.velocity)}" for c in actors)
            log.append(f"  t={show(time)}: {what} ({speeds})")
            for cart in actors:
                self._schedule_around(cart)
        self.now = target
        return log

    # ---- reports -------------------------------------------------------

    def snapshot(self):
        return [
            f"  {c.name:<6} x={show(c.position(self.now)):>10} "
            f"v={show(c.velocity):>8} m={show(c.mass)} hits={c.hits}"
            for c in self.carts
        ]

    def totals(self):
        energy = sum((c.kinetic() for c in self.carts), Fraction(0))
        momentum = sum((c.momentum for c in self.carts), Fraction(0))
        return (
            f"energy {show(energy)}, momentum {show(momentum)}, "
            f"given to walls {show(self.wall_impulse)}"
        )


def execute(track, words):
    head, args = words[0].lower(), words[1:]
    arity = {"wall": (2,), "cart": (4, 5), "restitution": (1,),
             "until": (1,), "probe": (1,), "energy": (0,)}
    if head not in arity:
        raise LabError(f"unknown directive '{head}'")
    if len(args) not in arity[head]:
        raise LabError(f"wrong number of values for '{head}'")

    if head == "wall":
        track.add_wall(args[0].lower(), number(args[1]))
    elif head == "cart":
        name, *values = args
        position, velocity, mass, *rest = map(number, values)
        track.add_cart(name, position, velocity, mass, rest[0] if rest else Fraction(0))
    elif head == "restitution":
        e = number(args[0])
        if not 0 < e <= 1:
            raise LabError("restitution must be in (0, 1]")
        track.restitution = e
    elif head == "until":
        target = number(args[0])
        for line in track.advance(target):
            print(line)
        print(f"at t={show(track.now)}:")
        print("\n".join(track.snapshot()))
    elif head == "probe":
        cart = track.find(args[0])
        print(f"{cart.name}: x={show(cart.position(track.now))} v={show(cart.velocity)}")
    else:
        print(track.totals())


def main():
    track = Track()
    for index, raw in enumerate(sys.stdin, start=1):
        words = raw.partition("#")[0].split()
        if not words:
            continue
        try:
            execute(track, words)
        except LabError as problem:
            print(f"line {index}: {problem}")
    print(f"{track.events} collision(s) in total")


if __name__ == "__main__":
    main()
