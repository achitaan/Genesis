"""Blood bank inventory: donations, screening, crossmatching and expiry.

Commands are read one per line; time is counted in whole days.
"""

import shlex
import sys
from dataclasses import dataclass
from enum import Enum

ABO_ANTIGENS = {"O": set(), "A": {"A"}, "B": {"B"}, "AB": {"A", "B"}}
SHELF_LIFE = {"rbc": 42, "platelets": 5, "plasma": 365}
MIN_DONATION_GAP = 56


class BankError(Exception):
    """A command that cannot be carried out."""


@dataclass(frozen=True)
class BloodType:
    abo: str
    rh_positive: bool

    @classmethod
    def parse(cls, text):
        abo, sign = text[:-1].upper(), text[-1:]
        if abo not in ABO_ANTIGENS or sign not in ("+", "-"):
            raise BankError(f"unknown blood type '{text}'")
        return cls(abo, sign == "+")

    def __str__(self):
        return self.abo + ("+" if self.rh_positive else "-")

    def accepts(self, donor, component):
        """Whether a patient of this type may receive the donor's component."""
        mine, theirs = ABO_ANTIGENS[self.abo], ABO_ANTIGENS[donor.abo]
        if component == "plasma":
            # Plasma carries antibodies, so the direction is reversed.
            return mine <= theirs
        if not theirs <= mine:
            return False
        return component != "rbc" or self.rh_positive or not donor.rh_positive


class Status(Enum):
    QUARANTINE = "quarantine"
    AVAILABLE = "available"
    RESERVED = "reserved"
    ISSUED = "issued"
    DISCARDED = "discarded"


@dataclass
class Unit:
    number: int
    component: str
    blood_type: BloodType
    collected: int
    donor: str
    status: Status = Status.QUARANTINE
    reserved_for: "Request | None" = None

    @property
    def expires(self):
        return self.collected + SHELF_LIFE[self.component]

    @property
    def label(self):
        return f"U{self.number:03d}"


@dataclass
class Donor:
    name: str
    blood_type: BloodType
    last_donation: int | None = None
    deferred: bool = False


@dataclass(eq=False)
class Request:
    patient: str
    blood_type: BloodType
    component: str
    count: int
    urgent: bool
    order: int


class Inventory:
    def __init__(self):
        self.units = []

    def add(self, component, donor, day):
        unit = Unit(len(self.units) + 1, component, donor.blood_type, day, donor.name)
        self.units.append(unit)
        return unit

    def find(self, label):
        for unit in self.units:
            if unit.label == label.upper():
                return unit
        raise BankError(f"no such unit '{label}'")

    def with_status(self, *statuses):
        return [u for u in self.units if u.status in statuses]

    def compatible(self, request):
        """Available units for a request: exact type first, then oldest."""
        candidates = [
            u for u in self.with_status(Status.AVAILABLE)
            if u.component == request.component
            and request.blood_type.accepts(u.blood_type, u.component)
        ]
        candidates.sort(key=lambda u: (u.blood_type != request.blood_type,
                                       u.expires, u.number))
        return candidates


class BloodBank:
    def __init__(self):
        self.day = 0
        self.donors = {}
        self.inventory = Inventory()
        self.requests = []
        self.request_counter = 0
        self.wasted = 0
        self.issued = 0

    def donor(self, name):
        if name not in self.donors:
            raise BankError(f"unknown donor '{name}'")
        return self.donors[name]

    # -- commands -----------------------------------------------------------

    def cmd_donor(self, name, type_text):
        if name in self.donors:
            raise BankError(f"donor '{name}' already registered")
        self.donors[name] = Donor(name, BloodType.parse(type_text))
        return [f"registered {name} ({self.donors[name].blood_type})"]

    def cmd_donate(self, name, *components):
        donor = self.donor(name)
        if donor.deferred:
            raise BankError(f"{name} is deferred from donating")
        if donor.last_donation is not None:
            wait = donor.last_donation + MIN_DONATION_GAP - self.day
            if wait > 0:
                raise BankError(f"{name} must wait {wait} more day(s)")
        components = components or ("rbc",)
        for component in components:
            if component not in SHELF_LIFE:
                raise BankError(f"unknown component '{component}'")
        donor.last_donation = self.day
        units = [self.inventory.add(c, donor, self.day) for c in components]
        return [f"collected {u.label} {u.component} {u.blood_type}" for u in units]

    def cmd_screen(self, label, result):
        unit = self.inventory.find(label)
        if unit.status is not Status.QUARANTINE:
            raise BankError(f"{unit.label} is not awaiting screening")
        if result == "pass":
            unit.status = Status.AVAILABLE
            return [f"{unit.label} released"] + self.fill_requests()
        if result != "fail":
            raise BankError("screening result must be 'pass' or 'fail'")
        # A failed screen defers the donor and pulls their other stock.
        self.donors[unit.donor].deferred = True
        pulled = [
            u for u in self.inventory.with_status(
                Status.QUARANTINE, Status.AVAILABLE, Status.RESERVED)
            if u.donor == unit.donor
        ]
        lines = [f"{unit.donor} deferred"]
        for other in pulled:
            lines += self.discard(other, "failed screening")
        return lines + self.fill_requests()

    def cmd_request(self, patient, type_text, component, count, priority="routine"):
        if component not in SHELF_LIFE:
            raise BankError(f"unknown component '{component}'")
        if priority not in ("routine", "urgent"):
            raise BankError(f"unknown priority '{priority}'")
        number = parse_positive(count)
        self.request_counter += 1
        request = Request(patient, BloodType.parse(type_text), component,
                          number, priority == "urgent", self.request_counter)
        self.requests.append(request)
        lines = [f"request #{request.order}: {number} x {component} for {patient}"]
        return lines + self.fill_requests()

    def cmd_issue(self, patient):
        held = [u for u in self.inventory.with_status(Status.RESERVED)
                if u.reserved_for.patient == patient]
        if not held:
            raise BankError(f"nothing reserved for {patient}")
        for unit in held:
            unit.status = Status.ISSUED
        self.issued += len(held)
        return [f"issued to {patient}: " + ", ".join(u.label for u in held)]

    def cmd_cancel(self, patient):
        before = len(self.requests)
        self.requests = [r for r in self.requests if r.patient != patient]
        released = 0
        for unit in self.inventory.with_status(Status.RESERVED):
            if unit.reserved_for.patient == patient:
                unit.status, unit.reserved_for = Status.AVAILABLE, None
                released += 1
        if before == len(self.requests) and not released:
            raise BankError(f"nothing to cancel for {patient}")
        return [f"cancelled {patient}, released {released} unit(s)"] + self.fill_requests()

    def cmd_advance(self, days):
        lines = []
        for _ in range(parse_positive(days)):
            self.day += 1
            live = self.inventory.with_status(
                Status.QUARANTINE, Status.AVAILABLE, Status.RESERVED)
            for unit in live:
                if unit.expires <= self.day:
                    lines += self.discard(unit, "expired")
        return [f"now day {self.day}"] + lines + self.fill_requests()

    def cmd_stock(self):
        counts = {}
        for unit in self.inventory.with_status(Status.AVAILABLE):
            key = (unit.component, str(unit.blood_type))
            counts[key] = counts.get(key, 0) + 1
        if not counts:
            return ["stock: empty"]
        return ["stock:"] + [f"  {c:<10}{t:<4}{n:>3}"
                             for (c, t), n in sorted(counts.items())]

    def cmd_pending(self):
        if not self.requests:
            return ["no pending requests"]
        return [f"#{r.order} {r.patient} {r.blood_type} {r.component} "
                f"short {r.count}{' URGENT' if r.urgent else ''}"
                for r in self.queue()]

    # -- internals ----------------------------------------------------------

    def queue(self):
        return sorted(self.requests, key=lambda r: (not r.urgent, r.order))

    def fill_requests(self):
        lines = []
        for request in self.queue():
            for unit in self.inventory.compatible(request)[:request.count]:
                unit.status, unit.reserved_for = Status.RESERVED, request
                request.count -= 1
                lines.append(f"  reserved {unit.label} ({unit.blood_type}) "
                             f"for {request.patient}")
        self.requests = [r for r in self.requests if r.count > 0]
        return lines

    def discard(self, unit, reason):
        lines = [f"  discarded {unit.label}: {reason}"]
        if unit.status is Status.RESERVED:
            # Put the shortfall back in the queue so it can be refilled.
            request = unit.reserved_for
            request.count += 1
            if request not in self.requests:
                request.urgent = True
                self.requests.append(request)
            lines.append(f"  re-queued 1 {unit.component} for {request.patient}")
        unit.status, unit.reserved_for = Status.DISCARDED, None
        self.wasted += 1
        return lines

    def summary(self):
        lines = [f"--- day {self.day} summary ---",
                 f"donors: {len(self.donors)} "
                 f"({sum(d.deferred for d in self.donors.values())} deferred)",
                 f"units collected: {len(self.inventory.units)}",
                 f"issued: {self.issued}  discarded: {self.wasted}",
                 f"unfilled requests: {len(self.requests)}"]
        return lines + self.cmd_stock()

    def execute(self, words):
        name, args = words[0], words[1:]
        handler = getattr(self, f"cmd_{name}", None)
        if handler is None:
            raise BankError(f"unknown command '{name}'")
        try:
            return handler(*args)
        except TypeError:
            raise BankError(f"wrong number of arguments for '{name}'") from None


def parse_positive(text):
    if not text.isdigit() or int(text) == 0:
        raise BankError(f"expected a positive whole number, got '{text}'")
    return int(text)


def main():
    bank = BloodBank()
    for number, raw in enumerate(sys.stdin, 1):
        try:
            words = shlex.split(raw, comments=True)
            if words:
                print("\n".join(bank.execute(words)))
        except (BankError, ValueError) as error:
            print(f"error line {number}: {error}")
    print("\n".join(bank.summary()))


if __name__ == "__main__":
    main()
