"""Check a travel itinerary given in local times: connections, nights, costs and clashes."""
from __future__ import annotations

import shlex
import sys
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import pairwise
from typing import ClassVar

STAMP = "%Y-%m-%dT%H:%M"


@dataclass(frozen=True)
class Place:
    code: str
    city: str
    offset: timedelta

    @property
    def zone(self) -> timezone:
        return timezone(self.offset, self.code)


@dataclass(frozen=True, order=True)
class Leg:
    depart: datetime
    arrive: datetime
    mode: str
    number: str
    origin: Place
    dest: Place
    price: float
    currency: str

    MINIMUM: ClassVar[dict[str, int]] = {"flight": 90, "train": 20, "bus": 15, "ferry": 45}

    @property
    def duration(self) -> timedelta:
        return self.arrive - self.depart


@dataclass(frozen=True)
class Stay:
    city: str
    check_in: date
    check_out: date
    name: str
    nightly: float
    currency: str

    @property
    def nights(self) -> int:
        return (self.check_out - self.check_in).days

    def covers(self, night: date) -> bool:
        return self.check_in <= night < self.check_out


class Trip:
    def __init__(self) -> None:
        self.places: dict[str, Place] = {}
        self.rates: dict[str, float] = {}
        self.home_currency = "EUR"
        self.legs: list[Leg] = []
        self.stays: list[Stay] = []
        self.events: list[tuple[datetime, str, str]] = []
        self.budget: float | None = None

    def place(self, code: str) -> Place:
        if code not in self.places:
            raise ValueError(f"unknown place {code}")
        return self.places[code]

    def money(self, amount: str, currency: str) -> tuple[float, str]:
        value = float(amount)
        if not 0 <= value < 1e7:
            raise ValueError(f"bad amount {amount}")
        if currency != self.home_currency and currency not in self.rates:
            raise ValueError(f"no exchange rate for {currency}")
        return value, currency

    def convert(self, value: float, currency: str) -> float:
        return value if currency == self.home_currency else value * self.rates[currency]

    def read(self, fields: list[str]) -> None:
        match fields:
            case ["home", currency]:
                self.home_currency = currency
            case ["rate", currency, value] if float(value) > 0:
                self.rates[currency] = float(value)
            case ["budget", amount]:
                self.budget = float(amount)
            case ["place", code, city, offset]:
                self.places[code] = Place(code, city, parse_offset(offset))
            case [("flight" | "train" | "bus" | "ferry") as mode, number, origin, leaves,
                  dest, lands, price, currency]:
                start, end = self.place(origin), self.place(dest)
                depart = local(leaves, start)
                arrive = local(lands, end)
                if arrive <= depart:
                    raise ValueError(f"{number} arrives before it leaves")
                self.legs.append(Leg(depart, arrive, mode, number, start, end,
                                     *self.money(price, currency)))
            case ["hotel", city, first, last, name, nightly, currency]:
                stay = Stay(city, date.fromisoformat(first), date.fromisoformat(last), name,
                            *self.money(nightly, currency))
                if stay.nights < 1:
                    raise ValueError("hotel stay must be at least one night")
                self.stays.append(stay)
            case ["event", code, when, *words] if words:
                self.events.append((local(when, self.place(code)), code, " ".join(words)))
            case [kind, *_]:
                raise ValueError(f"cannot understand '{kind}' record")


def parse_offset(text: str) -> timedelta:
    if len(text) != 6 or text[0] not in "+-" or text[3] != ":":
        raise ValueError(f"offset must look like +01:00, not {text}")
    hours, minutes = int(text[1:3]), int(text[4:])
    if hours > 14 or minutes not in (0, 30, 45):
        raise ValueError(f"impossible offset {text}")
    span = timedelta(hours=hours, minutes=minutes)
    return -span if text[0] == "-" else span


def local(text: str, place: Place) -> datetime:
    return datetime.strptime(text, STAMP).replace(tzinfo=place.zone)


def span(delta: timedelta) -> str:
    minutes = int(delta.total_seconds()) // 60
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{days}d" if days else "", f"{hours}h" if hours else "", f"{minutes:02d}m"]
    return " ".join(p for p in parts if p)


def timeline(trip: Trip) -> list[str]:
    out = []
    current: date | None = None
    for leg in trip.legs:
        day = leg.depart.date()
        if day != current:
            current = day
            out.append(f"{day:%a %d %b}")
        shift = (leg.arrive.date() - day).days
        marker = f" ({shift:+d}d)" if shift else ""
        out.append(f"  {leg.depart:%H:%M} {leg.origin.city} -> {leg.arrive:%H:%M}{marker} {leg.dest.city}"
                   f"  {leg.mode} {leg.number}, {span(leg.duration)}")
    return out


def connections(trip: Trip) -> list[str]:
    warnings = []
    for before, after in pairwise(trip.legs):
        gap = after.depart - before.arrive
        if gap < timedelta(0):
            warnings.append(f"{after.number} departs before {before.number} has arrived")
            continue
        if before.dest.city != after.origin.city:
            warnings.append(f"no leg from {before.dest.city} to {after.origin.city} before {after.number}")
            continue
        needed = timedelta(minutes=Leg.MINIMUM[after.mode])
        if before.dest.code != after.origin.code:
            needed += timedelta(minutes=60)
        if gap < needed:
            warnings.append(f"tight connection {before.number} -> {after.number}: "
                            f"{span(gap)} where {span(needed)} is advised")
    return warnings


def nights(trip: Trip) -> list[str]:
    """Every night between the first departure and the last arrival needs a bed or a vehicle."""
    if not trip.legs:
        return []
    warnings = []
    night = trip.legs[0].depart.date()
    last = trip.legs[-1].arrive.date()
    while night < last:
        travelling = any(leg.depart.date() <= night < leg.arrive.date() for leg in trip.legs)
        beds = [s for s in trip.stays if s.covers(night)]
        if not beds and not travelling:
            warnings.append(f"nowhere to sleep on {night:%d %b}")
        elif len(beds) > 1:
            warnings.append(f"two hotels booked for {night:%d %b}: " + " and ".join(s.name for s in beds))
        night += timedelta(days=1)
    return warnings


def agenda(trip: Trip) -> list[str]:
    departures = [leg.depart for leg in trip.legs]
    out = []
    for when, code, title in sorted(trip.events):
        place = trip.places[code]
        index = bisect_right(departures, when) - 1
        if index < 0:
            where = trip.legs[0].origin.city if trip.legs else place.city
            status = "" if where == place.city else f"  !! you are still in {where}"
        else:
            leg = trip.legs[index]
            if when < leg.arrive:
                status = f"  !! clashes with {leg.number}"
            elif leg.dest.city != place.city:
                status = f"  !! you are in {leg.dest.city}"
            else:
                status = f"  ({span(when - leg.arrive)} after arrival)"
        out.append(f"  {when:%d %b %H:%M} {place.city}: {title}{status}")
    return out


def costs(trip: Trip) -> list[str]:
    totals: dict[str, float] = {}
    for leg in trip.legs:
        totals[leg.mode] = totals.get(leg.mode, 0) + trip.convert(leg.price, leg.currency)
    for stay in trip.stays:
        totals["hotels"] = totals.get("hotels", 0) + trip.convert(stay.nightly * stay.nights, stay.currency)
    grand = sum(totals.values())
    out = [f"  {name:<8}{value:10.2f}" for name, value in sorted(totals.items(), key=lambda p: -p[1])]
    out.append(f"  {'total':<8}{grand:10.2f} {trip.home_currency}")
    if trip.budget is not None:
        left = trip.budget - grand
        out.append(f"  {'under' if left >= 0 else 'OVER'} budget by {abs(left):.2f}")
    return out


def main() -> None:
    trip = Trip()
    rejected = []
    for number, line in enumerate(sys.stdin, 1):
        try:
            fields = shlex.split(line, comments=True)
            trip.read(fields)
        except ValueError as error:
            rejected.append(f"  line {number}: {error}")
    trip.legs.sort(key=lambda leg: (leg.depart, leg.number))
    if not trip.legs:
        print("No travel booked.")
    else:
        print("ITINERARY")
        print("\n".join(timeline(trip)))
        moving = sum((leg.duration for leg in trip.legs), timedelta())
        print(f"Time in transit: {span(moving)} over {len(trip.legs)} legs")
    if trip.events:
        print("\nAPPOINTMENTS")
        print("\n".join(agenda(trip)))
    if trip.legs or trip.stays:
        print("\nCOSTS")
        print("\n".join(costs(trip)))
    problems = connections(trip) + nights(trip)
    print("\nWARNINGS" if problems else "\nNo problems found.")
    for problem in problems:
        print("  *", problem)
    if rejected:
        print("\nREJECTED")
        print("\n".join(rejected))


if __name__ == "__main__":
    main()
