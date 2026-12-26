"""Warehouse picking optimiser.

The input holds a floor map, stock locations and orders:

    MAP            rows of '.', '#' (racking) and one 'D' (depot), until END
    SKU code x y quantity weight_kg
    CART capacity_kg
    ORDER id priority code:qty code:qty ...

Orders are batched into cart trips, each trip is routed with a
nearest-neighbour tour improved by 2-opt, and walking distance is
compared with picking the same stops in the order written.
"""

from __future__ import annotations

import heapq
import sys
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from typing import Self

type Point = tuple[int, int]


class InputError(Exception):
    pass


@dataclass(frozen=True)
class Floor:
    rows: tuple[str, ...]
    depot: Point

    @classmethod
    def parse(cls, rows: list[str]) -> Self:
        if not rows:
            raise InputError("the map is empty")
        if len({len(r) for r in rows}) != 1:
            raise InputError("map rows differ in width")
        if odd := sorted(set("".join(rows)) - set(".#D")):
            raise InputError(f"unknown map symbol {odd[0]!r}")
        depots = [(x, y) for y, r in enumerate(rows) for x, c in enumerate(r) if c == "D"]
        if len(depots) != 1:
            raise InputError(f"expected exactly one depot, found {len(depots)}")
        return cls(tuple(rows), depots[0])

    def walkable(self, x: int, y: int) -> bool:
        inside = 0 <= y < len(self.rows) and 0 <= x < len(self.rows[0])
        return inside and self.rows[y][x] != "#"

    def neighbours(self, point: Point):
        x, y = point
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            if self.walkable(x + dx, y + dy):
                yield x + dx, y + dy

    def distances(self, start: Point) -> dict[Point, int]:
        seen = {start: 0}
        queue = deque([start])
        while queue:
            here = queue.popleft()
            for step in self.neighbours(here):
                if step not in seen:
                    seen[step] = seen[here] + 1
                    queue.append(step)
        return seen


@dataclass
class Item:
    code: str
    spot: Point
    stock: int
    weight: float


@dataclass(order=True)
class Order:
    sort_key: tuple[int, int] = field(init=False, repr=False)
    ident: str
    priority: int
    sequence: int
    lines: list[tuple[str, int]] = field(compare=False)

    def __post_init__(self) -> None:
        self.sort_key = (self.priority, self.sequence)


@dataclass
class Trip:
    capacity: float
    load: float = 0.0
    orders: list[str] = field(default_factory=list)
    picks: list[tuple[str, int]] = field(default_factory=list)

    def fits(self, weight: float) -> bool:
        return self.load + weight <= self.capacity + 1e-9


class Router(ABC):
    name: str

    def __init__(self, floor: Floor) -> None:
        self.floor = floor
        self.between = cache(self._between)

    @cache
    def _from(self, start: Point) -> dict[Point, int]:
        return self.floor.distances(start)

    def _between(self, a: Point, b: Point) -> int:
        return self._from(a)[b]

    def length(self, stops: list[Point]) -> int:
        path = [self.floor.depot, *stops, self.floor.depot]
        return sum(self.between(a, b) for a, b in pairwise(path))

    @abstractmethod
    def route(self, stops: list[Point]) -> list[Point]: ...


class AsListed(Router):
    name = "as listed"

    def route(self, stops):
        return list(stops)


class NearestNeighbour(Router):
    name = "nearest"

    def route(self, stops):
        left, here, tour = list(stops), self.floor.depot, []
        while left:
            here = min(left, key=lambda p: (self.between(here, p), p))
            left.remove(here)
            tour.append(here)
        return tour


class TwoOpt(NearestNeighbour):
    name = "2-opt"

    def route(self, stops):
        best = super().route(stops)
        improved = True
        while improved:
            improved = False
            for i in range(len(best) - 1):
                for j in range(i + 2, len(best) + 1):
                    trial = best[:i] + best[i:j][::-1] + best[j:]
                    if self.length(trial) < self.length(best):
                        best, improved = trial, True
        return best


class Warehouse:
    def __init__(self) -> None:
        self.floor: Floor | None = None
        self.items: dict[str, Item] = {}
        self.capacity = 25.0
        self.queue: list[Order] = []
        self.seen_orders: set[str] = set()
        self.warnings: list[str] = []

    def read(self, text: str) -> None:
        lines = iter(enumerate(text.splitlines(), 1))
        for number, line in lines:
            words = line.split()
            if not words or words[0].startswith("//"):
                continue
            try:
                if words == ["MAP"]:
                    self._read_map(lines)
                else:
                    self._read_record(words)
            except (InputError, ValueError) as err:
                self.warnings.append(f"line {number}: {err}")

    def _read_map(self, lines) -> None:
        rows = []
        for _, line in lines:
            if line.strip() == "END":
                break
            rows.append(line.strip())
        else:
            raise InputError("map has no END")
        self.floor = Floor.parse(rows)

    def _read_record(self, words: list[str]) -> None:
        match words:
            case ["SKU", code, x, y, quantity, weight]:
                if self.floor is None:
                    raise InputError("SKU before a usable map")
                spot = int(x), int(y)
                if not self.floor.walkable(*spot):
                    raise InputError(f"{code} is placed in racking or off the map")
                if spot not in self.floor.distances(self.floor.depot):
                    raise InputError(f"{code} cannot be reached from the depot")
                if code in self.items:
                    raise InputError(f"duplicate SKU {code}")
                self.items[code] = Item(code, spot, int(quantity), float(weight))
            case ["CART", value]:
                if not 0 < (capacity := float(value)) < 10_000:
                    raise InputError(f"impossible cart capacity {value}")
                self.capacity = capacity
            case ["ORDER", ident, priority, *wanted] if wanted:
                if ident in self.seen_orders:
                    raise InputError(f"order {ident} appears twice")
                parsed = []
                for token in wanted:
                    code, colon, count = token.partition(":")
                    if not colon or not count.isdecimal() or int(count) == 0:
                        raise InputError(f"bad order line {token!r}")
                    parsed.append((code, int(count)))
                order = Order(ident, int(priority), len(self.seen_orders), parsed)
                self.seen_orders.add(ident)
                heapq.heappush(self.queue, order)
            case _:
                raise InputError(f"unrecognised record {words[0]!r}")

    def allocate(self, order: Order) -> list[tuple[str, int]]:
        """Reserve stock for an order, shipping short where necessary."""
        picks = []
        for code, wanted in order.lines:
            if (item := self.items.get(code)) is None:
                self.warnings.append(f"{order.ident}: unknown SKU {code}")
                continue
            if item.weight > self.capacity:
                self.warnings.append(f"{order.ident}: {code} is too heavy for the cart")
                continue
            taken = min(wanted, item.stock)
            if taken < wanted:
                self.warnings.append(f"{order.ident}: short of {code} by {wanted - taken}")
            if taken:
                item.stock -= taken
                picks.append((code, taken))
        return picks

    def batch(self) -> list[Trip]:
        trips: list[Trip] = []
        while self.queue:
            order = heapq.heappop(self.queue)
            picks = self.allocate(order)
            weight = sum(self.items[c].weight * n for c, n in picks)
            if not picks:
                continue
            trip = next((t for t in trips if t.fits(weight)), None)
            if trip is None:
                trip = Trip(self.capacity)
                trips.append(trip)
            # An order heavier than one cart is split over several trips.
            for code, count in picks:
                unit = self.items[code].weight
                for _ in range(count):
                    if not trip.fits(unit):
                        trip = Trip(self.capacity)
                        trips.append(trip)
                    trip.load += unit
                    trip.picks.append((code, 1))
                    if order.ident not in trip.orders:
                        trip.orders.append(order.ident)
        return trips


def merged(picks: list[tuple[str, int]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for code, count in picks:
        totals[code] = totals.get(code, 0) + count
    return totals


def draw(floor: Floor, stops: list[Point]) -> str:
    labels = {p: str(i % 10) for i, p in enumerate(stops, 1)}
    return "\n".join(
        "    " + "".join(labels.get((x, y), c) for x, c in enumerate(row))
        for y, row in enumerate(floor.rows)
    )


def report(house: Warehouse, trips: list[Trip]) -> None:
    routers = [kind(house.floor) for kind in (AsListed, NearestNeighbour, TwoOpt)]
    totals = dict.fromkeys((r.name for r in routers), 0)
    for number, trip in enumerate(trips, 1):
        counts = merged(trip.picks)
        stops = list(dict.fromkeys(house.items[c].spot for c in counts))
        for router in routers:
            totals[router.name] += router.length(router.route(stops))
        tour = routers[-1].route(stops)
        print(f"\nTrip {number}: orders {', '.join(trip.orders)}; "
              f"{trip.load:.1f}/{trip.capacity:.1f} kg")
        for seq, spot in enumerate(tour, 1):
            here = [f"{c} x{n}" for c, n in counts.items() if house.items[c].spot == spot]
            print(f"  {seq:>2}. ({spot[0]},{spot[1]}) {', '.join(here)}")
        print(f"  walk {routers[-1].length(tour)} m")
        print(draw(house.floor, tour))
    print("\nTotal walking distance")
    baseline = totals["as listed"]
    for name, metres in totals.items():
        saving = 100 * (baseline - metres) / baseline if baseline else 0.0
        print(f"  {name:<10}{metres:>5} m  saves {saving:5.1f}%")


def main() -> None:
    house = Warehouse()
    house.read(sys.stdin.read())
    if house.floor is None:
        print("No usable floor map; nothing to plan.")
    elif trips := house.batch():
        report(house, trips)
    else:
        print("No orders can be picked.")
    if house.warnings:
        print("\nWarnings")
        for warning in house.warnings:
            print(f"  - {warning}")


if __name__ == "__main__":
    main()
