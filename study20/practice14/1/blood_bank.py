"""Keep the stock of a hospital blood bank and match units to patients.

Input, one entry per line ('#' starts a comment):

    day 2024-03-01                      move on to this date
    minimum red O- 2                    warn when fewer units are free
    donate U17 O- red                   a unit arrives today
    request R1 Ada A+ red 2             reserve units for a patient
    request R2 John ? red 1 urgent      blood group unknown: universal donor
    reject U17 R1                       crossmatch failed, find another unit
    transfuse R1                        all reserved units were given
    cancel R2                           the units return to the free stock
    discard U3 leaking bag              throw away a unit
    stock                               print the free stock

Products are red (red cells), plasma and platelets.  Units expire by
themselves as days pass, even when they are reserved.
"""

import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum

SHELF_LIFE = {"red": 42, "platelets": 5, "plasma": 365}
GROUPS = ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"]
UNKNOWN = "?"
SOON = timedelta(days=3)


class EntryError(Exception):
    """An entry that is refused; the records stay unchanged."""


class State(Enum):
    FREE = "free"
    RESERVED = "reserved"
    TRANSFUSED = "transfused"
    EXPIRED = "expired"
    DISCARDED = "discarded"


@dataclass
class Unit:
    code: str
    group: str
    product: str
    expires: date  # the last day on which it may be given
    state: State = State.FREE


@dataclass
class Request:
    code: str
    patient: str
    group: str
    product: str
    wanted: int
    urgent: bool
    units: list[Unit] = field(default_factory=list)
    rejected: set[str] = field(default_factory=set)
    open: bool = True

    @property
    def missing(self) -> int:
        return self.wanted - len(self.units)


# ----------------------------------------------------------- compatibility


def antigens(group: str) -> set[str]:
    """What the red cells of this blood group carry: 'AB+' gives A, B, +."""
    return set(group) - {"O", "-"}


def compatible(donor: str, patient: str, product: str) -> bool:
    """May this patient receive the product from this donor?

    Red cells must not bring an antigen that the patient lacks.  Plasma
    carries antibodies instead, so the rule is turned around and the rhesus
    factor does not matter.  Platelets float in plasma: same rule as plasma.
    """
    if patient == UNKNOWN:
        return donor == "O-" if product == "red" else donor.startswith("AB")
    if product == "red":
        return antigens(donor) <= antigens(patient)
    return antigens(patient) - {"+"} <= antigens(donor) - {"+"}


def versatility(group: str, product: str) -> int:
    """How many blood groups can use a unit; scarce universal units rank high."""
    return sum(compatible(group, patient, product) for patient in GROUPS)


# ----------------------------------------------------------- the bank


class BloodBank:
    def __init__(self) -> None:
        self.today: date | None = None
        self.units: dict[str, Unit] = {}
        self.requests: dict[str, Request] = {}
        self.minimum: dict[tuple[str, str], int] = {}
        self.substitutions = 0

    # -- lookups

    def current_day(self) -> date:
        if self.today is None:
            raise EntryError("no day has been given yet")
        return self.today

    def free_units(self, product: str) -> list[Unit]:
        return [
            u for u in self.units.values()
            if u.state is State.FREE and u.product == product
        ]

    def open_request(self, code: str) -> Request:
        request = self.requests.get(code)
        if request is None:
            raise EntryError(f"unknown request {code}")
        if not request.open:
            raise EntryError(f"request {code} is closed")
        return request

    def find_unit(self, code: str) -> Unit:
        if code not in self.units:
            raise EntryError(f"unknown unit {code}")
        return self.units[code]

    def holder(self, unit: Unit) -> Request | None:
        """The open request for which the unit is reserved."""
        return next((r for r in self.requests.values() if r.open and unit in r.units), None)

    # -- entries

    def set_day(self, day: date) -> None:
        if self.today and day <= self.today:
            raise EntryError(f"the day must come after {self.today}")
        self.today = day
        print(f"--- {day} ---")

        expired = [
            u for u in self.units.values()
            if u.state in (State.FREE, State.RESERVED) and u.expires < day
        ]
        # Mark all of them before looking for replacements, or an expired
        # unit could be chosen to replace another one.
        holders = [(unit, self.holder(unit)) for unit in expired]
        for unit in expired:
            unit.state = State.EXPIRED
            print(f"expired: {unit.code} ({unit.group} {unit.product})")
        for unit, request in holders:
            if request:
                request.units.remove(unit)
        self.serve_waiting()
        self.check_minimum()

    def set_minimum(self, product: str, group: str, count: int) -> None:
        self.minimum[product, group] = count

    def donate(self, code: str, group: str, product: str) -> None:
        day = self.current_day()
        if code in self.units:
            raise EntryError(f"unit {code} exists already")
        expires = day + timedelta(days=SHELF_LIFE[product])
        self.units[code] = Unit(code, group, product, expires)
        print(f"received {code}: {group} {product}, good until {expires}")
        self.serve_waiting()

    def request(self, request: Request) -> None:
        self.current_day()
        if request.code in self.requests:
            raise EntryError(f"request {request.code} exists already")
        if request.group == UNKNOWN and not request.urgent:
            raise EntryError("only urgent requests may leave the blood group open")
        for earlier in self.requests.values():
            if earlier.patient == request.patient and UNKNOWN not in (earlier.group, request.group):
                if earlier.group != request.group:
                    raise EntryError(
                        f"{request.patient} is {earlier.group} in request {earlier.code},"
                        f" not {request.group}: check the sample"
                    )
        self.requests[request.code] = request
        self.fill(request)
        if request.missing:
            print(f"{request.code}: waiting for {request.missing} more {request.product}")
        self.check_minimum()

    def fill(self, request: Request) -> None:
        """Reserve the best free units for the request, as far as they go."""
        suitable = [
            u for u in self.free_units(request.product)
            if compatible(u.group, request.group, request.product)
            and u.code not in request.rejected
        ]
        # The same group first, then the least versatile donor; among equal
        # units the one that expires first.
        suitable.sort(key=lambda u: (
            u.group != request.group,
            versatility(u.group, u.product),
            u.expires,
            u.code,
        ))
        for unit in suitable[:request.missing]:
            unit.state = State.RESERVED
            request.units.append(unit)
            note = ""
            if unit.group != request.group:
                self.substitutions += 1
                note = f" (patient is {'untyped' if request.group == UNKNOWN else request.group})"
            print(f"{request.code}: {unit.code} {unit.group} reserved for {request.patient}{note}")

    def serve_waiting(self) -> None:
        """Offer free units to open requests, urgent ones first."""
        waiting = [r for r in self.requests.values() if r.open and r.missing]
        for request in sorted(waiting, key=lambda r: not r.urgent):
            self.fill(request)

    def reject(self, unit_code: str, request_code: str) -> None:
        request = self.open_request(request_code)
        unit = self.find_unit(unit_code)
        if unit not in request.units:
            raise EntryError(f"{unit_code} is not reserved for {request_code}")
        request.units.remove(unit)
        request.rejected.add(unit_code)
        unit.state = State.FREE
        print(f"{request_code}: {unit_code} does not match {request.patient}, back in stock")
        self.serve_waiting()

    def transfuse(self, code: str) -> None:
        request = self.open_request(code)
        if not request.units:
            raise EntryError(f"no units are reserved for {code}")
        for unit in request.units:
            unit.state = State.TRANSFUSED
        given = ", ".join(u.code for u in request.units)
        if request.missing:
            print(f"{code}: {given} given to {request.patient}, {request.missing} still wanted")
            request.wanted = request.missing
            request.units = []
        else:
            print(f"{code}: {given} given to {request.patient}, complete")
            request.open = False

    def cancel(self, code: str) -> None:
        request = self.open_request(code)
        request.open = False
        for unit in request.units:
            unit.state = State.FREE
        print(f"{code}: cancelled, {len(request.units)} units free again")
        self.serve_waiting()

    def discard(self, code: str, reason: str) -> None:
        unit = self.find_unit(code)
        if unit.state not in (State.FREE, State.RESERVED):
            raise EntryError(f"unit {code} is already {unit.state.value}")
        request = self.holder(unit)
        unit.state = State.DISCARDED
        print(f"discarded {code}: {reason}")
        if request:
            request.units.remove(unit)
            self.fill(request)
        self.check_minimum()

    # -- reports

    def check_minimum(self) -> None:
        for (product, group), wanted in self.minimum.items():
            count = sum(u.group == group for u in self.free_units(product))
            if count < wanted:
                print(f"LOW STOCK: {group} {product}, {count} of {wanted}")

    def print_stock(self) -> None:
        day = self.current_day()
        print(f"{'free stock':<12}" + "".join(f"{g:>5}" for g in GROUPS))
        for product in SHELF_LIFE:
            units = self.free_units(product)
            counts = Counter(u.group for u in units)
            cells = "".join(f"{counts[g] or '.':>5}" for g in GROUPS)
            print(f"{product:<12}{cells}")
            urgent = sorted((u.expires, u.code) for u in units if u.expires - day <= SOON)
            for expires, code in urgent:
                print(f"  use {code} soon, it expires on {expires}")

    def print_summary(self) -> None:
        print("\n=== summary ===")
        print(f"{'product':<12}" + "".join(f"{s.value:>12}" for s in State))
        for product in SHELF_LIFE:
            states = Counter(u.state for u in self.units.values() if u.product == product)
            print(f"{product:<12}" + "".join(f"{states[s]:>12}" for s in State))

        finished = Counter(u.state for u in self.units.values())
        lost = finished[State.EXPIRED] + finished[State.DISCARDED]
        used_up = lost + finished[State.TRANSFUSED]
        if used_up:
            print(f"wasted: {lost} of {used_up} units that left the bank ({lost / used_up:.0%})")
        print(f"units reserved from another blood group: {self.substitutions}")
        for request in self.requests.values():
            if request.open:
                reserved = ", ".join(u.code for u in request.units) or "nothing"
                print(
                    f"open: {request.code} for {request.patient}"
                    f" ({request.group} {request.product}), has {reserved},"
                    f" lacks {request.missing}"
                )


# ----------------------------------------------------------- reading entries


def one_of(kind: str, text: str, choices: Iterable[str]) -> str:
    if text not in choices:
        raise EntryError(f"unknown {kind} {text!r}")
    return text


def parse_count(text: str) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= 50:
        raise EntryError(f"bad number of units {text!r}")
    return int(text)


def parse_day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise EntryError(f"bad date {text!r}") from None


def parse_request(words: list[str]) -> Request:
    code, patient, group, product, count, *extra = words
    if extra not in ([], ["urgent"]):
        raise EntryError(f"unexpected {' '.join(extra)!r}")
    return Request(
        code,
        patient,
        one_of("blood group", group, [*GROUPS, UNKNOWN]),
        one_of("product", product, SHELF_LIFE),
        parse_count(count),
        bool(extra),
    )


def enter(bank: BloodBank, words: list[str]) -> None:
    match words:
        case ["day", day]:
            bank.set_day(parse_day(day))
        case ["minimum", product, group, count]:
            one_of("product", product, SHELF_LIFE)
            one_of("blood group", group, GROUPS)
            bank.set_minimum(product, group, parse_count(count))
        case ["donate", code, group, product]:
            one_of("blood group", group, GROUPS)
            bank.donate(code, group, one_of("product", product, SHELF_LIFE))
        case ["request", _, _, _, _, _, *_]:
            bank.request(parse_request(words[1:]))
        case ["reject", unit, request]:
            bank.reject(unit, request)
        case ["transfuse", request]:
            bank.transfuse(request)
        case ["cancel", request]:
            bank.cancel(request)
        case ["discard", unit, *reason] if reason:
            bank.discard(unit, " ".join(reason))
        case ["stock"]:
            bank.print_stock()
        case _:
            raise EntryError(f"cannot understand {' '.join(words)!r}")


def main() -> None:
    bank = BloodBank()
    for number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            enter(bank, words)
        except EntryError as error:
            print(f"line {number}: refused, {error}")
    bank.print_summary()


if __name__ == "__main__":
    main()
