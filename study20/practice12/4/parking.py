"""Parking garage with spot types and time-based tariffs.

Times are written as DAY:HH:MM where DAY counts from 1 (day 1 is a Monday).

Commands:

    level NAME compact=N standard=N large=N ev=N
    tariff CLASS first=AMT hour=AMT daycap=AMT [grace=MIN]
    night PERCENT            discount for stays that start 20:00 or later
    pass PLATE               register a season pass (never charged)
    enter TIME PLATE KIND    KIND: motorbike|car|van|electric
    leave TIME PLATE         compute the fee and free the spot
    lost TIME PLATE          lost ticket: fee plus a penalty
    quote TIME PLATE         fee if the vehicle left at TIME
    status | where PLATE | ledger

CLASS is a vehicle kind. Money is in whole currency units with two decimals.
"""

from __future__ import annotations

import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum

MINUTES_PER_DAY = 24 * 60
LOST_PENALTY = Decimal("20.00")
NIGHT_START = 20 * 60
WEEKEND = {5, 6}  # offsets from Monday
CENT = Decimal("0.01")


class GarageError(Exception):
    pass


class SpotType(Enum):
    COMPACT = "compact"
    STANDARD = "standard"
    LARGE = "large"
    EV = "ev"


class Kind(Enum):
    MOTORBIKE = "motorbike"
    CAR = "car"
    VAN = "van"
    ELECTRIC = "electric"


# Spot types in order of preference for each vehicle kind.
FITS: dict[Kind, tuple[SpotType, ...]] = {
    Kind.MOTORBIKE: (SpotType.COMPACT, SpotType.STANDARD),
    Kind.CAR: (SpotType.STANDARD, SpotType.LARGE),
    Kind.VAN: (SpotType.LARGE,),
    Kind.ELECTRIC: (SpotType.EV, SpotType.STANDARD, SpotType.LARGE),
}


def money(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_money(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise GarageError(f"bad amount '{text}'") from None
    if not value.is_finite() or not 0 <= value <= 1_000_000:
        raise GarageError(f"bad amount '{text}'")
    return money(value)


@dataclass(frozen=True, order=True)
class Moment:
    minutes: int

    PATTERN = re.compile(r"(\d{1,3}):([01]\d|2[0-3]):([0-5]\d)")

    @classmethod
    def parse(cls, text: str) -> Moment:
        match = cls.PATTERN.fullmatch(text)
        if not match or int(match[1]) < 1:
            raise GarageError(f"bad time '{text}', expected DAY:HH:MM")
        day, hour, minute = map(int, match.groups())
        return cls((day - 1) * MINUTES_PER_DAY + hour * 60 + minute)

    @property
    def day(self) -> int:
        return self.minutes // MINUTES_PER_DAY

    @property
    def clock(self) -> int:
        return self.minutes % MINUTES_PER_DAY

    def __str__(self) -> str:
        return f"{self.day + 1}:{self.clock // 60:02}:{self.clock % 60:02}"


@dataclass(frozen=True)
class Tariff:
    first: Decimal
    hour: Decimal
    daycap: Decimal
    grace: int = 10

    def fee(self, start: Moment, end: Moment, night_discount: int) -> Decimal:
        """Charge per started hour, capped for each 24 hour block of the stay."""
        total_minutes = end.minutes - start.minutes
        if total_minutes <= self.grace:
            return money(Decimal(0))
        hours = math.ceil(total_minutes / 60)
        total = Decimal(0)
        for block_start in range(0, hours, 24):
            in_block = min(24, hours - block_start)
            opening = self.first if block_start == 0 else self.hour
            block = min(opening + self.hour * (in_block - 1), self.daycap)
            if (start.day + block_start // 24) % 7 in WEEKEND:
                block *= Decimal("0.8")
            total += block
        if start.clock >= NIGHT_START:
            total *= Decimal(100 - night_discount) / 100
        return money(total)


@dataclass(frozen=True)
class Spot:
    level: str
    type: SpotType
    number: int

    def __str__(self) -> str:
        return f"{self.level}-{self.type.value[0].upper()}{self.number}"


@dataclass(frozen=True)
class Ticket:
    plate: str
    kind: Kind
    spot: Spot
    entered: Moment


@dataclass
class Garage:
    spots: list[Spot] = field(default_factory=list)
    tariffs: dict[Kind, Tariff] = field(default_factory=dict)
    parked: dict[str, Ticket] = field(default_factory=dict)
    passes: set[str] = field(default_factory=set)
    ledger: defaultdict[Kind, list[Decimal]] = field(default_factory=lambda: defaultdict(list))
    night_discount: int = 0
    clock: Moment = Moment(0)

    def add_level(self, name: str, counts: dict[SpotType, int]) -> None:
        if any(spot.level == name for spot in self.spots):
            raise GarageError(f"level {name} already exists")
        for spot_type, count in counts.items():
            self.spots += [Spot(name, spot_type, n) for n in range(1, count + 1)]

    def free_spot(self, kind: Kind) -> Spot | None:
        taken = {ticket.spot for ticket in self.parked.values()}
        for wanted in FITS[kind]:
            for spot in self.spots:
                if spot.type is wanted and spot not in taken:
                    return spot
        return None

    def advance(self, moment: Moment) -> None:
        if moment < self.clock:
            raise GarageError(f"time {moment} is before the latest event {self.clock}")
        self.clock = moment

    def ticket(self, plate: str) -> Ticket:
        if plate not in self.parked:
            raise GarageError(f"{plate} is not parked here")
        return self.parked[plate]

    def price(self, ticket: Ticket, moment: Moment) -> Decimal:
        if moment < ticket.entered:
            raise GarageError(f"{ticket.plate} had not arrived at {moment}")
        if ticket.plate in self.passes:
            return money(Decimal(0))
        return self.tariffs[ticket.kind].fee(ticket.entered, moment, self.night_discount)

    def enter(self, moment: Moment, plate: str, kind: Kind) -> Ticket:
        if plate in self.parked:
            raise GarageError(f"{plate} is already parked")
        if kind not in self.tariffs:
            raise GarageError(f"no tariff for {kind.value}")
        spot = self.free_spot(kind)
        if spot is None:
            raise GarageError(f"no free spot for {kind.value}")
        self.advance(moment)
        ticket = self.parked[plate] = Ticket(plate, kind, spot, moment)
        return ticket

    def leave(self, moment: Moment, plate: str, penalty: Decimal = Decimal(0)) -> Decimal:
        ticket = self.ticket(plate)
        fee = self.price(ticket, moment) + penalty
        self.advance(moment)
        del self.parked[plate]
        self.ledger[ticket.kind].append(fee)
        return fee


def parse_options(words: list[str], required: set[str], optional: set[str]) -> dict[str, str]:
    options: dict[str, str] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep or key not in required | optional or key in options:
            raise GarageError(f"bad option '{word}'")
        options[key] = value
    if missing := required - options.keys():
        raise GarageError(f"missing {', '.join(sorted(missing))}")
    return options


def parse_count(text: str, limit: int) -> int:
    if not text.isdigit() or int(text) > limit:
        raise GarageError(f"expected a number up to {limit}, got '{text}'")
    return int(text)


def parse_kind(text: str) -> Kind:
    try:
        return Kind(text)
    except ValueError:
        raise GarageError(f"unknown vehicle kind '{text}'") from None


def status(garage: Garage) -> str:
    if not garage.spots:
        return "the garage has no levels"
    taken = {t.spot for t in garage.parked.values()}
    lines = []
    for level in dict.fromkeys(spot.level for spot in garage.spots):
        parts = []
        for spot_type in SpotType:
            spots = [s for s in garage.spots if s.level == level and s.type is spot_type]
            if spots:
                free = sum(s not in taken for s in spots)
                parts.append(f"{spot_type.value} {free}/{len(spots)}")
        lines.append(f"{level}: free " + ", ".join(parts))
    return "\n".join(lines)


def ledger(garage: Garage) -> str:
    lines = []
    for kind in Kind:
        if fees := garage.ledger.get(kind):
            lines.append(f"  {kind.value:<10} {len(fees):>3} stay(s) {sum(fees):>9}")
    total = sum((sum(f) for f in garage.ledger.values()), money(Decimal(0)))
    return "\n".join(["ledger:", *lines, f"  total {total}"])


def execute(garage: Garage, words: list[str]) -> str:
    match words:
        case ["level", name, *rest]:
            options = parse_options(rest, set(), {t.value for t in SpotType})
            counts = {SpotType(k): parse_count(v, 500) for k, v in options.items()}
            if not sum(counts.values()):
                raise GarageError("a level needs at least one spot")
            garage.add_level(name, counts)
            return f"level {name} with {sum(counts.values())} spot(s)"
        case ["tariff", kind, *rest]:
            options = parse_options(rest, {"first", "hour", "daycap"}, {"grace"})
            grace = parse_count(options.pop("grace", "10"), 120)
            amounts = {k: parse_money(v) for k, v in options.items()}
            garage.tariffs[parse_kind(kind)] = Tariff(**amounts, grace=grace)
            return f"tariff set for {kind}"
        case ["night", percent]:
            garage.night_discount = parse_count(percent, 100)
            return f"night discount {garage.night_discount}%"
        case ["pass", plate]:
            garage.passes.add(plate)
            return f"season pass for {plate}"
        case ["enter", time, plate, kind]:
            ticket = garage.enter(Moment.parse(time), plate, parse_kind(kind))
            return f"{ticket.entered} {plate} -> {ticket.spot}"
        case ["leave", time, plate]:
            fee = garage.leave(Moment.parse(time), plate)
            return f"{plate} leaves, pays {fee}"
        case ["lost", time, plate]:
            fee = garage.leave(Moment.parse(time), plate, LOST_PENALTY)
            return f"{plate} lost ticket, pays {fee}"
        case ["quote", time, plate]:
            fee = garage.price(garage.ticket(plate), Moment.parse(time))
            return f"{plate} would pay {fee} at {time}"
        case ["where", plate]:
            ticket = garage.ticket(plate)
            return f"{plate} ({ticket.kind.value}) is at {ticket.spot} since {ticket.entered}"
        case ["status"]:
            return status(garage)
        case ["ledger"]:
            return ledger(garage)
        case [command, *_]:
            raise GarageError(f"unknown command or wrong arguments: {command}")
    raise GarageError("empty command")


def main() -> None:
    garage = Garage()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            print(execute(garage, words))
        except GarageError as exc:
            print(f"line {number}: error: {exc}")


if __name__ == "__main__":
    main()
