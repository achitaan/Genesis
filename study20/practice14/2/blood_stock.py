"""Blood bank stock control: donations, compatibility, reservations and expiry.

Commands (days are whole numbers, the clock starts at day 0):

    donate UNIT DONOR GROUP PRODUCT [cmv-]   PRODUCT is red, plasma or platelets
    test UNIT ok|reactive                    release a unit from quarantine or reject it
    patient NAME GROUP [cmv-]                register a patient
    request NAME PRODUCT COUNT [urgent]      reserve the most suitable units
    issue NAME                               hand over everything reserved
    return UNIT                              take back an issued unit (same day only)
    cancel NAME                              release a patient's reservations
    recall DONOR                             trace and quarantine a donor's units
    day N                                    move the clock forward to day N
    stock | unit UNIT | report               inspect
"""

import sys
from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum

RESERVATION_DAYS = 3
LOW_STOCK = 2


class StockError(Exception):
    """A request the blood bank must refuse."""


@dataclass(frozen=True)
class BloodGroup:
    antigens: frozenset[str]  # subset of A, B
    rhesus: bool

    @classmethod
    def parse(cls, text: str) -> "BloodGroup":
        letters, sign = text[:-1], text[-1]
        if letters not in ("O", "A", "B", "AB") or sign not in "+-":
            raise StockError(f"unknown blood group '{text}'")
        return cls(frozenset(letters) - {"O"}, sign == "+")

    def __str__(self) -> str:
        return ("".join(sorted(self.antigens)) or "O") + ("+" if self.rhesus else "-")


ALL_GROUPS = [BloodGroup.parse(abo + rh) for abo in ("O", "A", "B", "AB") for rh in "-+"]


class Product(StrEnum):
    RED = "red"
    PLASMA = "plasma"
    PLATELETS = "platelets"

    @property
    def shelf_life(self) -> int:
        return {Product.RED: 42, Product.PLASMA: 365, Product.PLATELETS: 5}[self]

    def accepts(self, patient: BloodGroup, donor: BloodGroup) -> bool:
        """Whether a patient can safely receive this product from a donor group."""
        match self:
            case Product.RED:
                # The patient must not meet an antigen they lack.
                return donor.antigens <= patient.antigens and donor.rhesus <= patient.rhesus
            case Product.PLASMA:
                # Donor antibodies must not attack the patient; rhesus is irrelevant.
                return patient.antigens <= donor.antigens
            case Product.PLATELETS:
                # ABO mismatch is tolerated, rhesus is not.
                return donor.rhesus <= patient.rhesus


class Status(StrEnum):
    QUARANTINED = "quarantined"
    AVAILABLE = "available"
    RESERVED = "reserved"
    ISSUED = "issued"
    REJECTED = "rejected"
    EXPIRED = "expired"
    RECALLED = "recalled"


IN_STOCK = (Status.QUARANTINED, Status.AVAILABLE, Status.RESERVED)


@dataclass
class Unit:
    code: str
    donor: str
    group: BloodGroup
    product: Product
    cmv_negative: bool
    donated: int
    status: Status = Status.QUARANTINED
    patient: str | None = None
    history: list[tuple[int, str]] = field(default_factory=list)

    @property
    def expires(self) -> int:
        return self.donated + self.product.shelf_life

    def move(self, day: int, status: Status, patient: str | None = None) -> None:
        self.status = status
        self.patient = patient
        self.history.append((day, f"{status} for {patient}" if patient else str(status)))

    def __str__(self) -> str:
        cmv = " cmv-" if self.cmv_negative else ""
        return f"{self.code} {self.group} {self.product}{cmv}"


@dataclass(frozen=True)
class Patient:
    name: str
    group: BloodGroup
    needs_cmv_negative: bool

    def can_receive(self, unit: Unit) -> bool:
        return (unit.product.accepts(self.group, unit.group)
                and (unit.cmv_negative or not self.needs_cmv_negative))


@dataclass
class Reservation:
    patient: Patient
    units: list[Unit]
    until: int


class BloodBank:
    def __init__(self) -> None:
        self.day = 0
        self.units: dict[str, Unit] = {}
        self.donors: dict[str, BloodGroup] = {}
        self.deferred: set[str] = set()
        self.patients: dict[str, Patient] = {}
        self.reservations: dict[str, Reservation] = {}
        self.unmet: Counter[Product] = Counter()

    # --- donors and units ---

    def donate(self, code: str, donor: str, group: BloodGroup, product: Product, cmv: bool) -> Unit:
        if code in self.units:
            raise StockError(f"unit {code} already exists")
        if donor in self.deferred:
            raise StockError(f"donor {donor} is deferred")
        known = self.donors.setdefault(donor, group)
        if known != group:
            raise StockError(f"donor {donor} is on file as {known}, not {group}")
        unit = Unit(code, donor, group, product, cmv, self.day)
        unit.move(self.day, Status.QUARANTINED)
        self.units[code] = unit
        return unit

    def test(self, code: str, reactive: bool) -> Unit:
        unit = self.unit(code)
        if unit.status is not Status.QUARANTINED:
            raise StockError(f"unit {code} is {unit.status}, not quarantined")
        unit.move(self.day, Status.REJECTED if reactive else Status.AVAILABLE)
        if reactive:
            self.deferred.add(unit.donor)
        return unit

    def unit(self, code: str) -> Unit:
        if code not in self.units:
            raise StockError(f"unknown unit {code}")
        return self.units[code]

    def recall(self, donor: str) -> list[tuple[Unit, str | None]]:
        """Block a donor; return affected units and the patient each had gone to."""
        if donor not in self.donors:
            raise StockError(f"unknown donor {donor}")
        self.deferred.add(donor)
        affected = []
        for unit in self.units.values():
            if unit.donor != donor or unit.status not in (*IN_STOCK, Status.ISSUED):
                continue
            affected.append((unit, unit.patient if unit.status is Status.ISSUED else None))
            if unit.status is Status.RESERVED:
                self._withdraw(unit)
            unit.move(self.day, Status.RECALLED)
        return affected

    # --- patients and reservations ---

    def register(self, patient: Patient) -> None:
        if patient.name in self.patients:
            raise StockError(f"patient {patient.name} is already registered")
        self.patients[patient.name] = patient

    def patient(self, name: str) -> Patient:
        if name not in self.patients:
            raise StockError(f"unknown patient {name}")
        return self.patients[name]

    def request(self, name: str, product: Product, count: int, urgent: bool) -> list[Unit]:
        """Reserve units; only an urgent request accepts fewer than asked for."""
        patient = self.patient(name)
        candidates = sorted(
            (unit for unit in self.units.values()
             if unit.status is Status.AVAILABLE and unit.product is product
             and patient.can_receive(unit)),
            key=lambda unit: self._suitability(patient, unit))
        chosen = candidates[:count]
        missing = count - len(chosen)
        self.unmet[product] += missing
        if missing and not (urgent and chosen):
            raise StockError(f"only {len(chosen)} of {count} suitable {product} units for {name}")
        reservation = self.reservations.setdefault(name, Reservation(patient, [], 0))
        reservation.until = self.day + RESERVATION_DAYS
        for unit in chosen:
            unit.move(self.day, Status.RESERVED, name)
            reservation.units.append(unit)
        return chosen

    @staticmethod
    def _suitability(patient: Patient, unit: Unit) -> tuple:
        """Sort key: spare scarce units first, then use the oldest stock."""
        mismatch = len(unit.group.antigens ^ patient.group.antigens)
        wasted_rhesus = unit.group.rhesus != patient.group.rhesus
        wasted_cmv = unit.cmv_negative and not patient.needs_cmv_negative
        return mismatch, wasted_rhesus, wasted_cmv, unit.expires, unit.code

    def issue(self, name: str) -> list[Unit]:
        units = self._take_reservation(name).units
        for unit in units:
            unit.move(self.day, Status.ISSUED, name)
        return units

    def cancel(self, name: str) -> list[Unit]:
        units = self._take_reservation(name).units
        for unit in units:
            unit.move(self.day, Status.AVAILABLE)
        return units

    def give_back(self, code: str) -> Unit:
        unit = self.unit(code)
        if unit.status is not Status.ISSUED:
            raise StockError(f"unit {code} is {unit.status}, not issued")
        issued_on, _ = unit.history[-1]
        if issued_on != self.day:
            raise StockError(f"unit {code} was issued on day {issued_on} and cannot come back")
        unit.move(self.day, Status.AVAILABLE)
        return unit

    def _take_reservation(self, name: str) -> Reservation:
        self.patient(name)
        if name not in self.reservations:
            raise StockError(f"nothing is reserved for {name}")
        return self.reservations.pop(name)

    def _withdraw(self, unit: Unit) -> None:
        """Remove a reserved unit from its reservation."""
        reservation = self.reservations[unit.patient]
        reservation.units.remove(unit)
        if not reservation.units:
            del self.reservations[unit.patient]

    # --- time ---

    def advance(self, day: int) -> list[str]:
        if day <= self.day:
            raise StockError(f"day {day} is not after day {self.day}")
        events = []
        while self.day < day:
            self.day += 1
            events += [f"day {self.day}: {event}" for event in self._daily_events()]
        return events

    def _daily_events(self):
        for unit in self.units.values():
            if unit.status in IN_STOCK and unit.expires <= self.day:
                holder = f" (was reserved for {unit.patient})" if unit.patient else ""
                if unit.status is Status.RESERVED:
                    self._withdraw(unit)
                unit.move(self.day, Status.EXPIRED)
                yield f"{unit} expired{holder}"
        lapsed = [name for name, held in self.reservations.items() if held.until <= self.day]
        for name in lapsed:
            released = self.cancel(name)
            yield f"reservation for {name} lapsed, {len(released)} unit(s) released"


class CommandLine:
    """Translates text commands into BloodBank calls and prints the outcome."""

    def __init__(self) -> None:
        self.bank = BloodBank()

    def execute(self, line: str) -> None:
        match line.split():
            case ["donate", code, donor, group, product, *flags]:
                unit = self.bank.donate(code, donor, BloodGroup.parse(group),
                                        parse_product(product), parse_flag(flags, "cmv-"))
                print(f"received {unit}, use before day {unit.expires}")
            case ["test", code, ("ok" | "reactive") as outcome]:
                unit = self.bank.test(code, outcome == "reactive")
                print(f"{unit} is now {unit.status}")
            case ["patient", name, group, *flags]:
                self.bank.register(Patient(name, BloodGroup.parse(group), parse_flag(flags, "cmv-")))
            case ["request", name, product, count, *flags]:
                self.request(name, parse_product(product), parse_count(count),
                             parse_flag(flags, "urgent"))
            case ["issue", name]:
                print(f"issued to {name}: {join_units(self.bank.issue(name))}")
            case ["cancel", name]:
                print(f"released: {join_units(self.bank.cancel(name))}")
            case ["return", code]:
                print(f"{self.bank.give_back(code)} is back in stock")
            case ["recall", donor]:
                self.recall(donor)
            case ["day", number]:
                for event in self.bank.advance(parse_count(number)):
                    print(event)
            case ["stock"]:
                self.print_stock()
            case ["unit", code]:
                self.print_unit(self.bank.unit(code))
            case ["report"]:
                self.print_report()
            case _:
                raise StockError(f"cannot understand '{line}'")

    def request(self, name: str, product: Product, count: int, urgent: bool) -> None:
        units = self.bank.request(name, product, count, urgent)
        shortage = f" ({count - len(units)} short)" if len(units) < count else ""
        until = self.bank.reservations[name].until
        print(f"reserved for {name} until day {until}: {join_units(units)}{shortage}")

    def recall(self, donor: str) -> None:
        affected = self.bank.recall(donor)
        print(f"recall of donor {donor}: {len(affected)} unit(s)")
        for unit, patient in affected:
            print(f"  {unit}: " + (f"ALERT, given to {patient}" if patient else "removed from stock"))

    def print_stock(self) -> None:
        counts = Counter(
            (unit.product, unit.group)
            for unit in self.bank.units.values() if unit.status is Status.AVAILABLE)
        print(f"available on day {self.bank.day}")
        print(f"  {'':10}" + "".join(f"{group!s:>5}" for group in ALL_GROUPS) + "  total")
        for product in Product:
            row = [counts[product, group] for group in ALL_GROUPS]
            note = "  LOW" if sum(row) < LOW_STOCK else ""
            print(f"  {product:10}" + "".join(f"{n or '.':>5}" for n in row) + f"{sum(row):>7}{note}")

    def print_unit(self, unit: Unit) -> None:
        print(f"{unit} from {unit.donor}, expires on day {unit.expires}")
        for day, event in unit.history:
            print(f"  day {day}: {event}")

    def print_report(self) -> None:
        units = self.bank.units.values()
        by_status = Counter(unit.status for unit in units)
        print(f"report for day {self.bank.day}: {len(units)} unit(s) from "
              f"{len(self.bank.donors)} donor(s)")
        for status in Status:
            if by_status[status]:
                print(f"  {status}: {by_status[status]}")
        finished = by_status[Status.ISSUED] + by_status[Status.EXPIRED]
        if finished:
            print(f"  wastage: {by_status[Status.EXPIRED] / finished:.0%}")
        for product, missing in sorted(self.bank.unmet.items()):
            if missing:
                print(f"  unmet demand for {product}: {missing}")
        if self.bank.deferred:
            print(f"  deferred donors: {', '.join(sorted(self.bank.deferred))}")


def join_units(units: list[Unit]) -> str:
    return ", ".join(f"{unit.code} ({unit.group})" for unit in units)


def parse_product(text: str) -> Product:
    try:
        return Product(text)
    except ValueError:
        raise StockError(f"unknown product '{text}'") from None


def parse_count(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise StockError(f"'{text}' is not a positive whole number")
    return int(text)


def parse_flag(words: list[str], flag: str) -> bool:
    """Accept either no words or exactly the given flag."""
    if words not in ([], [flag]):
        raise StockError(f"unexpected '{' '.join(words)}', only '{flag}' may follow")
    return bool(words)


def main() -> None:
    command_line = CommandLine()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            command_line.execute(line)
        except StockError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
