"""Blood bank inventory ledger.

Processes a dated event log (days are plain integers and must not go backwards):

    DAY DONATE unit_id GROUP component
    DAY TEST unit_id pass|fail
    DAY REQUEST request_id GROUP component quantity [urgent]
    DAY ISSUE request_id
    DAY CANCEL request_id
    DAY RETURN unit_id

Units are issued oldest-expiry first, preferring an exact group match.
"""

import sys
from collections import Counter
from dataclasses import dataclass, field

GROUPS = ("O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+")
SHELF_LIFE = {"red": 42, "platelets": 5, "plasma": 365}
LOW_STOCK = {"red": 2, "platelets": 1, "plasma": 1}
RETURN_WINDOW = 1


class LedgerError(Exception):
    pass


@dataclass
class Unit:
    unit_id: str
    group: str
    component: str
    donated: int
    status: str = "quarantine"
    issued_on: int = 0

    @property
    def expires(self):
        """First day on which the unit may no longer be used."""
        return self.donated + SHELF_LIFE[self.component]


@dataclass
class Request:
    request_id: str
    group: str
    component: str
    wanted: int
    urgent: bool
    day: int
    supplied: list = field(default_factory=list)
    cancelled: bool = False

    @property
    def outstanding(self):
        return 0 if self.cancelled else self.wanted - len(self.supplied)


def antigens(group):
    letters = group[:-1].replace("O", "")
    return set(letters) | ({"D"} if group.endswith("+") else set())


def compatible(donor, recipient, component):
    """Whether a donor's component may be given to the recipient.

    Red cells carry antigens, so the donor's must be a subset of the recipient's.
    Plasma carries antibodies, so the ABO rule is reversed and Rh is ignored.
    Platelets are treated like plasma, but Rh-negative patients need Rh-negative.
    """
    donor_abo, recipient_abo = antigens(donor) - {"D"}, antigens(recipient) - {"D"}
    if component == "red":
        return antigens(donor) <= antigens(recipient)
    if not recipient_abo <= donor_abo:
        return False
    return component != "platelets" or recipient.endswith("+") or donor.endswith("-")


class BloodBank:
    def __init__(self):
        self.today = 0
        self.units = {}
        self.requests = {}
        self.journal = []
        self.tally = Counter()

    def log(self, message):
        self.journal.append(f"day {self.today:>3}  {message}")

    def advance_to(self, day):
        if day < self.today:
            raise LedgerError(f"day {day} is before day {self.today}")
        self.today = day
        for unit in self.units.values():
            if unit.status in ("quarantine", "available") and unit.expires <= day:
                unit.status = "expired"
                self.tally["expired"] += 1
                self.log(f"{unit.unit_id} expired ({unit.group} {unit.component})")

    def unit(self, unit_id):
        try:
            return self.units[unit_id]
        except KeyError:
            raise LedgerError(f"unknown unit {unit_id}") from None

    def request(self, request_id):
        try:
            return self.requests[request_id]
        except KeyError:
            raise LedgerError(f"unknown request {request_id}") from None

    def donate(self, unit_id, group, component):
        check_product(group, component)
        if unit_id in self.units:
            raise LedgerError(f"unit id {unit_id} already used")
        self.units[unit_id] = Unit(unit_id, group, component, self.today)
        self.tally["donated"] += 1

    def test(self, unit_id, result):
        unit = self.unit(unit_id)
        if result not in ("pass", "fail"):
            raise LedgerError("test result must be pass or fail")
        if unit.status != "quarantine":
            raise LedgerError(f"{unit_id} is {unit.status}, not awaiting a test")
        if result == "pass":
            unit.status = "available"
        else:
            unit.status = "discarded"
            self.tally["failed test"] += 1
            self.log(f"{unit_id} discarded after failed test")

    def open_request(self, request_id, group, component, quantity, *flags):
        check_product(group, component)
        if request_id in self.requests:
            raise LedgerError(f"request id {request_id} already used")
        if not quantity.isdecimal() or int(quantity) < 1:
            raise LedgerError("quantity must be a positive whole number")
        if flags not in ((), ("urgent",)):
            raise LedgerError("only the 'urgent' flag is allowed")
        self.requests[request_id] = Request(
            request_id, group, component, int(quantity), bool(flags), self.today)

    def candidates(self, request):
        usable = (u for u in self.units.values()
                  if u.status == "available" and u.component == request.component
                  and compatible(u.group, request.group, request.component))
        # O- is the universal red-cell donor: spend it only when nothing else fits.
        return sorted(usable, key=lambda u: (
            u.group != request.group,
            u.group == "O-" and request.group != "O-",
            u.expires,
            u.unit_id))

    def reserve_for_urgent(self, request):
        """Units a routine issue must leave behind for open urgent requests."""
        held = set()
        for other in self.requests.values():
            if other is request or not other.urgent or other.outstanding == 0:
                continue
            free = [u for u in self.candidates(other) if u.unit_id not in held]
            held.update(u.unit_id for u in free[: other.outstanding])
        return held

    def issue(self, request_id):
        request = self.request(request_id)
        if request.outstanding == 0:
            state = "cancelled" if request.cancelled else "already filled"
            raise LedgerError(f"request {request_id} is {state}")
        held = set() if request.urgent else self.reserve_for_urgent(request)
        chosen = [u for u in self.candidates(request) if u.unit_id not in held]
        chosen = chosen[: request.outstanding]
        for unit in chosen:
            unit.status, unit.issued_on = "issued", self.today
            request.supplied.append(unit.unit_id)
            self.tally["issued"] += 1
        names = ", ".join(f"{u.unit_id}({u.group})" for u in chosen) or "nothing"
        short = f", short {request.outstanding}" if request.outstanding else ""
        note = " [stock held for urgent requests]" if held and request.outstanding else ""
        self.log(f"{request_id} gets {names}{short}{note}")

    def cancel(self, request_id):
        request = self.request(request_id)
        if request.outstanding == 0:
            raise LedgerError(f"request {request_id} has nothing left to cancel")
        request.cancelled = True
        self.log(f"{request_id} cancelled")

    def give_back(self, unit_id):
        unit = self.unit(unit_id)
        if unit.status != "issued":
            raise LedgerError(f"{unit_id} was not issued")
        self.tally["returned"] += 1
        if self.today - unit.issued_on > RETURN_WINDOW:
            unit.status = "discarded"
            self.log(f"{unit_id} returned too late, discarded")
        elif unit.expires <= self.today:
            unit.status = "expired"
            self.tally["expired"] += 1
            self.log(f"{unit_id} returned after expiry")
        else:
            unit.status = "available"
            self.log(f"{unit_id} returned to stock")
        # A return does not reopen the request; the ward orders again if needed.

    def handle(self, words):
        if len(words) < 3 or not words[0].isdecimal():
            raise LedgerError("expected: DAY ACTION arguments")
        day, action, *args = words
        handlers = {
            "DONATE": (self.donate, 3, 3),
            "TEST": (self.test, 2, 2),
            "REQUEST": (self.open_request, 4, 5),
            "ISSUE": (self.issue, 1, 1),
            "CANCEL": (self.cancel, 1, 1),
            "RETURN": (self.give_back, 1, 1),
        }
        if action not in handlers:
            raise LedgerError(f"unknown action {action}")
        handler, fewest, most = handlers[action]
        if not fewest <= len(args) <= most:
            raise LedgerError(f"wrong number of arguments for {action}")
        self.advance_to(int(day))
        handler(*args)

    def stock_table(self):
        counts = Counter((u.group, u.component)
                         for u in self.units.values() if u.status == "available")
        yield "group " + "".join(f"{c:>11}" for c in SHELF_LIFE)
        for group in GROUPS:
            cells = []
            for component in SHELF_LIFE:
                count = counts[group, component]
                mark = "!" if count < LOW_STOCK[component] else " "
                cells.append(f"{count:>10}{mark}")
            yield f"{group:<6}" + "".join(cells)

    def report(self):
        yield from self.journal
        yield ""
        yield f"Stock at end of day {self.today} ('!' marks low stock)"
        yield from self.stock_table()
        yield ""
        pending = sorted((r for r in self.requests.values() if r.outstanding),
                         key=lambda r: (not r.urgent, r.day, r.request_id))
        yield "Open requests"
        for r in pending:
            flag = " URGENT" if r.urgent else ""
            yield (f"  {r.request_id}: {r.outstanding} of {r.wanted} {r.group} "
                   f"{r.component}, waiting {self.today - r.day} days{flag}")
        if not pending:
            yield "  none"
        yield ""
        waiting = [u.unit_id for u in self.units.values() if u.status == "quarantine"]
        yield f"Awaiting test: {', '.join(waiting) or 'none'}"
        for key in ("donated", "issued", "returned", "expired", "failed test"):
            yield f"{key:<12}{self.tally[key]:>4}"


def check_product(group, component):
    if group not in GROUPS:
        raise LedgerError(f"unknown blood group {group}")
    if component not in SHELF_LIFE:
        raise LedgerError(f"unknown component {component}")


def main():
    bank = BloodBank()
    for number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            bank.handle(words)
        except LedgerError as error:
            bank.log(f"REJECTED line {number}: {error}")
    print("\n".join(bank.report()))


if __name__ == "__main__":
    main()
