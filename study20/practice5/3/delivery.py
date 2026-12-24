"""Plan delivery runs: shortest routes over a road network and truck loading.

Sections of input, one record per line:
  depot NAME
  road PLACE PLACE MINUTES          two-way road
  oneway FROM TO MINUTES
  close PLACE PLACE                 road works; removes the road both ways
  truck ID CAPACITY_KG SHIFT_MINUTES
  order ID PLACE KG [by=HH:MM] [priority]
  route FROM TO                     show the quickest way
  plan                              assign pending orders to trucks
  unload PLACE SERVICE_MINUTES      override the default stop time
Trucks leave the depot at 08:00 and must return within their shift; every
"plan" is a fresh day for the orders still waiting.
"""

import heapq
import sys
from dataclasses import dataclass, field
from math import inf

START = 8 * 60
DEFAULT_SERVICE = 10


@dataclass(order=True)
class Order:
    sort_key: tuple = field(init=False, repr=False)
    ident: str
    place: str
    weight: int
    deadline: float = inf
    urgent: bool = False

    def __post_init__(self):
        self.sort_key = (not self.urgent, self.deadline, -self.weight, self.ident)


@dataclass
class Truck:
    ident: str
    capacity: int
    shift: int


@dataclass
class Run:
    truck: Truck
    stops: list[Order] = field(default_factory=list)

    @property
    def load(self):
        return sum(order.weight for order in self.stops)


class Network:
    def __init__(self):
        self.edges: dict[str, dict[str, int]] = {}
        self.service: dict[str, int] = {}
        self._cache: dict[str, tuple[dict, dict]] = {}

    def add(self, start, end, minutes, both=True):
        self.edges.setdefault(start, {})[end] = minutes
        self.edges.setdefault(end, {})
        if both:
            self.edges[end][start] = minutes
        self._cache.clear()

    def close(self, a, b):
        removed = self.edges.get(a, {}).pop(b, None)
        removed_back = self.edges.get(b, {}).pop(a, None)
        self._cache.clear()
        return removed is not None or removed_back is not None

    def dijkstra(self, source):
        if source not in self._cache:
            best = {source: 0}
            previous = {}
            heap = [(0, source)]
            while heap:
                cost, node = heapq.heappop(heap)
                if cost > best[node]:
                    continue
                for neighbour, minutes in self.edges[node].items():
                    if (total := cost + minutes) < best.get(neighbour, inf):
                        best[neighbour] = total
                        previous[neighbour] = node
                        heapq.heappush(heap, (total, neighbour))
            self._cache[source] = best, previous
        return self._cache[source]

    def time(self, a, b):
        return self.dijkstra(a)[0].get(b, inf)

    def path(self, a, b):
        best, previous = self.dijkstra(a)
        if b not in best:
            return None
        nodes = [b]
        while nodes[-1] != a:
            nodes.append(previous[nodes[-1]])
        return nodes[::-1]


def schedule(network, depot, stops):
    """Return (arrivals, finish time) or None if the sequence is infeasible."""
    clock, here, arrivals = START, depot, []
    for order in stops:
        clock += network.time(here, order.place)
        if clock > order.deadline or clock == inf:
            return None
        arrivals.append(clock)
        clock += network.service.get(order.place, DEFAULT_SERVICE)
        here = order.place
    clock += network.time(here, depot)
    if clock == inf:
        return None
    return arrivals, clock


def best_insertion(network, depot, run, order):
    """Cheapest feasible position for order in run, as (added minutes, stops)."""
    if run.load + order.weight > run.truck.capacity:
        return None
    before = schedule(network, depot, run.stops)
    if before is None:
        return None
    choices = []
    for index in range(len(run.stops) + 1):
        trial = run.stops[:index] + [order] + run.stops[index:]
        result = schedule(network, depot, trial)
        if result and result[1] - START <= run.truck.shift:
            choices.append((result[1] - before[1], index, trial))
    if not choices:
        return None
    added, _, stops = min(choices, key=lambda c: c[:2])
    return added, stops


def diagnose(network, depot, trucks, order):
    if network.time(depot, order.place) == inf:
        return "no road to it"
    if network.time(order.place, depot) == inf:
        return "no road back"
    if all(order.weight > t.capacity for t in trucks):
        return "too heavy for any truck"
    if START + network.time(depot, order.place) > order.deadline:
        return "deadline cannot be met"
    return "no truck has room or time"


class Planner:
    def __init__(self):
        self.network = Network()
        self.depot = None
        self.trucks: dict[str, Truck] = {}
        self.pending: dict[str, Order] = {}
        self.known: set[str] = set()

    def plan(self):
        if self.depot is None:
            raise ValueError("no depot set")
        if not self.trucks:
            raise ValueError("no trucks")
        runs = [Run(t) for t in sorted(self.trucks.values(), key=lambda t: t.ident)]
        left = []
        for order in sorted(self.pending.values()):
            offers = []
            for position, run in enumerate(runs):
                if found := best_insertion(self.network, self.depot, run, order):
                    offers.append((found[0], position, found[1]))
            if offers:
                _, position, stops = min(offers, key=lambda o: o[:2])
                runs[position].stops = stops
            else:
                left.append(order)
        yield from self.describe(runs)
        for order in left:
            why = diagnose(self.network, self.depot, self.trucks.values(), order)
            yield f"  unassigned {order.ident} ({order.place}): {why}"
        # Delivered orders drop off the list; the rest wait for the next plan.
        self.pending = {o.ident: o for o in left}

    def describe(self, runs):
        yield "plan:"
        for run in runs:
            if not run.stops:
                yield f"  {run.truck.ident}: stays in"
                continue
            arrivals, finish = schedule(self.network, self.depot, run.stops)
            yield f"  {run.truck.ident}: {run.load}/{run.truck.capacity} kg, back at {hhmm(finish)}"
            for order, arrival in zip(run.stops, arrivals):
                flag = " !" if order.urgent else ""
                yield f"    {hhmm(arrival)} {order.ident} at {order.place} ({order.weight} kg){flag}"


def hhmm(minutes):
    return f"{int(minutes) // 60:02}:{int(minutes) % 60:02}"


def positive(word):
    if not word.isdecimal() or int(word) == 0:
        raise ValueError(f"expected a positive whole number, got '{word}'")
    return int(word)


def deadline(word):
    hours, colon, minutes = word.partition(":")
    if not (colon and hours.isdecimal() and minutes.isdecimal()):
        raise ValueError(f"bad time '{word}'")
    if int(hours) > 23 or int(minutes) > 59:
        raise ValueError(f"bad time '{word}'")
    return int(hours) * 60 + int(minutes)


def make_order(planner, ident, place, weight, options):
    if ident in planner.known:
        raise ValueError(f"duplicate order {ident}")
    if place not in planner.network.edges:
        raise ValueError(f"unknown place {place}")
    due, urgent = inf, False
    for option in options:
        if option == "priority":
            urgent = True
        elif option.startswith("by="):
            due = deadline(option[3:])
        else:
            raise ValueError(f"unknown option {option}")
    planner.pending[ident] = Order(ident, place, positive(weight), due, urgent)
    planner.known.add(ident)


def execute(planner, parts):
    network = planner.network
    match parts:
        case ["depot", name]:
            network.edges.setdefault(name, {})
            planner.depot = name
        case [("road" | "oneway") as kind, a, b, minutes]:
            if a == b:
                raise ValueError("a road needs two different places")
            network.add(a, b, positive(minutes), both=kind == "road")
        case ["close", a, b]:
            if not network.close(a, b):
                raise ValueError(f"there is no road between {a} and {b}")
            yield f"closed {a} - {b}"
        case ["truck", ident, capacity, shift]:
            if ident in planner.trucks:
                raise ValueError(f"duplicate truck {ident}")
            planner.trucks[ident] = Truck(ident, positive(capacity), positive(shift))
        case ["order", ident, place, weight, *options]:
            make_order(planner, ident, place, weight, options)
        case ["route", a, b]:
            for place in (a, b):
                if place not in network.edges:
                    raise ValueError(f"unknown place {place}")
            if path := network.path(a, b):
                yield f"route {a} to {b}: {' -> '.join(path)} ({network.time(a, b)} min)"
            else:
                yield f"route {a} to {b}: unreachable"
        case ["unload", place, minutes]:
            if place not in network.edges:
                raise ValueError(f"unknown place {place}")
            network.service[place] = positive(minutes)
        case ["plan"]:
            yield from planner.plan()
        case _:
            raise ValueError(f"cannot read '{' '.join(parts)}'")


def main():
    planner = Planner()
    for number, line in enumerate(sys.stdin, 1):
        parts = line.split("#")[0].split()
        if not parts:
            continue
        try:
            for output in execute(planner, parts):
                print(output)
        except ValueError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
