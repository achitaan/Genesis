"""Vehicle fuel and maintenance log.

One record per line, fields separated by spaces:
    vehicle PLATE TANK_LITRES
    service PLATE KIND EVERY_KM          a recurring maintenance interval
    fill DATE PLATE ODOMETER LITRES PRICE_PER_LITRE [partial]
    done DATE PLATE ODOMETER KIND COST
    report

Consumption is measured between full fills, counting partial fills between.
Money is kept in Decimal and rounded to cents per transaction.
"""

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


class LogError(Exception):
    """A record that cannot be accepted into the log."""


@dataclass
class Leg:
    end_date: date
    distance: int
    litres: Decimal

    @property
    def per_100km(self):
        return self.litres * 100 / self.distance


@dataclass
class Vehicle:
    plate: str
    tank: Decimal
    odometer: int | None = None
    last_date: date | None = None
    last_full: int | None = None
    pending_litres: Decimal = Decimal(0)
    legs: list = field(default_factory=list)
    fuel_by_month: defaultdict = field(default_factory=lambda: defaultdict(Decimal))
    service_cost: Decimal = Decimal(0)
    litres: Decimal = Decimal(0)
    intervals: dict = field(default_factory=dict)
    serviced_at: dict = field(default_factory=dict)
    first_odometer: int | None = None

    def check_progress(self, when, odometer):
        if self.last_date and when < self.last_date:
            raise LogError(f"date {when} is before {self.last_date}")
        if self.odometer is not None and odometer < self.odometer:
            raise LogError(f"odometer went backwards from {self.odometer}")

    def advance(self, when, odometer):
        self.last_date = when
        self.odometer = odometer
        if self.first_odometer is None:
            self.first_odometer = odometer

    def fill(self, when, odometer, litres, price, partial):
        self.check_progress(when, odometer)
        if litres > self.tank:
            raise LogError(f"{litres} L does not fit a {self.tank} L tank")
        self.advance(when, odometer)
        cost = (litres * price).quantize(CENT, ROUND_HALF_UP)
        self.fuel_by_month[when.strftime("%Y-%m")] += cost
        self.litres += litres
        self.pending_litres += litres
        if partial:
            return None
        leg = None
        if self.last_full is not None and odometer > self.last_full:
            leg = Leg(when, odometer - self.last_full, self.pending_litres)
            self.legs.append(leg)
        self.last_full = odometer
        self.pending_litres = Decimal(0)
        return leg

    def average(self):
        distance = sum(leg.distance for leg in self.legs)
        if not distance:
            return None
        return sum(leg.litres for leg in self.legs) * 100 / distance

    def service_status(self):
        """Yield (kind, km remaining) for each configured interval."""
        for kind, every in sorted(self.intervals.items()):
            since = self.serviced_at.get(kind, self.first_odometer)
            if since is None:
                yield kind, every
            else:
                yield kind, since + every - self.odometer

    @property
    def distance(self):
        if self.first_odometer is None:
            return 0
        return self.odometer - self.first_odometer


def parse_decimal(text, what):
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise LogError(f"{what} is not a number: {text}") from None
    if not value.is_finite() or value <= 0:
        raise LogError(f"{what} must be positive")
    return value


def parse_odometer(text):
    if not text.isdigit():
        raise LogError(f"bad odometer reading: {text}")
    return int(text)


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise LogError(f"bad date: {text}") from None


class Fleet:
    def __init__(self):
        self.vehicles = {}

    def lookup(self, plate):
        try:
            return self.vehicles[plate]
        except KeyError:
            raise LogError(f"unknown vehicle {plate}") from None

    def cmd_vehicle(self, plate, tank):
        if plate in self.vehicles:
            raise LogError(f"{plate} is already registered")
        self.vehicles[plate] = Vehicle(plate, parse_decimal(tank, "tank size"))

    def cmd_service(self, plate, kind, every):
        vehicle = self.lookup(plate)
        distance = parse_odometer(every)
        if distance == 0:
            raise LogError("interval must be positive")
        vehicle.intervals[kind] = distance

    def cmd_fill(self, when, plate, odometer, litres, price, flag=None):
        if flag not in (None, "partial"):
            raise LogError(f"unknown flag {flag}")
        vehicle = self.lookup(plate)
        usual = vehicle.average()
        leg = vehicle.fill(
            parse_date(when), parse_odometer(odometer),
            parse_decimal(litres, "litres"), parse_decimal(price, "price"),
            flag == "partial",
        )
        if leg and usual and leg.per_100km > usual * Decimal("1.25"):
            print(f"notice: {plate} used {leg.per_100km:.1f} L/100km on {when}, "
                  f"usually {usual:.1f}")

    def cmd_done(self, when, plate, odometer, kind, cost):
        vehicle = self.lookup(plate)
        if kind not in vehicle.intervals:
            raise LogError(f"{plate} has no '{kind}' interval")
        day, reading = parse_date(when), parse_odometer(odometer)
        amount = parse_decimal(cost, "cost").quantize(CENT, ROUND_HALF_UP)
        vehicle.check_progress(day, reading)
        vehicle.advance(day, reading)
        vehicle.serviced_at[kind] = reading
        vehicle.service_cost += amount

    def cmd_report(self):
        print("=== fleet report ===")
        for plate in sorted(self.vehicles):
            self.print_vehicle(self.vehicles[plate])
        ranked = sorted(
            (v for v in self.vehicles.values() if v.legs), key=Vehicle.average
        )
        if ranked:
            order = " < ".join(v.plate for v in ranked)
            print(f"thriftiest first: {order}")

    def print_vehicle(self, vehicle):
        fuel = sum(vehicle.fuel_by_month.values(), Decimal(0))
        print(f"{vehicle.plate}: {vehicle.distance} km, {vehicle.litres:.1f} L, "
              f"fuel {fuel:.2f}, service {vehicle.service_cost:.2f}")
        if vehicle.legs:
            best = min(vehicle.legs, key=lambda leg: leg.per_100km)
            worst = max(vehicle.legs, key=lambda leg: leg.per_100km)
            print(f"  average {vehicle.average():.2f} L/100km over {len(vehicle.legs)} legs")
            print(f"  best {best.per_100km:.2f} ({best.end_date}), "
                  f"worst {worst.per_100km:.2f} ({worst.end_date})")
        else:
            print("  not enough full fills for a consumption figure")
        if vehicle.distance:
            running = (fuel + vehicle.service_cost) / vehicle.distance
            print(f"  running cost {running:.3f} per km")
        for month, cost in sorted(vehicle.fuel_by_month.items()):
            print(f"  {month}  {cost:>8.2f}")
        for kind, left in vehicle.service_status():
            state = f"OVERDUE by {-left} km" if left < 0 else f"due in {left} km"
            print(f"  {kind}: {state}")


ARITY = {
    "vehicle": (2, 2),
    "service": (3, 3),
    "fill": (5, 6),
    "done": (5, 5),
    "report": (0, 0),
}


def main():
    fleet = Fleet()
    rejected = 0
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        command, args = words[0], words[1:]
        try:
            if command not in ARITY:
                raise LogError(f"unknown record type {command}")
            low, high = ARITY[command]
            if not low <= len(args) <= high:
                raise LogError(f"{command} takes {low} to {high} fields")
            getattr(fleet, f"cmd_{command}")(*args)
        except LogError as exc:
            rejected += 1
            print(f"rejected line {number}: {exc}")
    print(f"{rejected} record(s) rejected")


if __name__ == "__main__":
    main()
