# Dispensary stock book: batches with expiry dates, first-expiry-first-out
# dispensing, recalls, stock counts and a reorder suggestion.
#
#   drug CODE "Name" pack=N min=N [controlled]
#   2025-01-03 receive CODE BATCH EXPIRY QTY [@unit_cost]
#   2025-01-04 dispense CODE QTY PATIENT [rx=REF]
#   2025-01-09 return CODE QTY PATIENT
#   2025-01-10 recall CODE BATCH
#   2025-01-11 count CODE QTY
#   2025-01-12 destroy

import shlex
import sys
import textwrap
from bisect import insort
from collections import Counter, defaultdict, namedtuple
from datetime import date, timedelta
from functools import total_ordering
from math import ceil
from statistics import fmean
from string import Template

WARN_WINDOW = timedelta(days=60)
USAGE_DAYS = 28
COVER_DAYS = 14

Movement = namedtuple("Movement", "day kind code batch qty who")

ORDER_LINE = Template("  $code  $name: order $packs x $pack (have $have, $why)")


class StockError(Exception):
    pass


@total_ordering
class Batch:
    """Batches sort by expiry, then by the order they arrived."""

    serial = 0

    def __init__(self, number, expiry, qty, cost):
        Batch.serial += 1
        self.number = number
        self.expiry = expiry
        self.qty = qty
        self.cost = cost
        self.arrived = Batch.serial
        self.quarantined = False

    def _key(self):
        return self.expiry, self.arrived

    def __eq__(self, other):
        return self._key() == other._key()

    def __lt__(self, other):
        return self._key() < other._key()

    def usable(self, day):
        return self.qty > 0 and not self.quarantined and self.expiry > day


class Drug:
    def __init__(self, code, name, pack, minimum, controlled):
        self.code = code
        self.name = name
        self.pack = pack
        self.minimum = minimum
        self.controlled = controlled
        self.batches = []
        self.outstanding = Counter()      # patient -> units they hold

    def on_hand(self, day):
        return sum(b.qty for b in self.batches if b.usable(day))

    def find_batch(self, number):
        for batch in self.batches:
            if batch.number == number:
                return batch
        raise StockError(f"{self.code} has no batch {number}")


def number(text, what="quantity", allow_zero=False):
    if not text.isdigit() or (int(text) == 0 and not allow_zero):
        raise StockError(f"bad {what} {text!r}")
    return int(text)


def calendar_day(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise StockError(f"bad date {text!r}") from None


class Dispensary:
    def __init__(self):
        self.drugs = {}
        self.journal = []
        self.today = None
        self.alerts = []

    def drug(self, code):
        try:
            return self.drugs[code]
        except KeyError:
            raise StockError(f"unknown drug code {code}") from None

    def record(self, kind, drug, batch, qty, who=""):
        self.journal.append(Movement(self.today, kind, drug.code, batch, qty, who))

    def register(self, words):
        if len(words) < 4:
            raise StockError("drug needs CODE NAME pack= min=")
        code, name = words[0], words[1]
        settings, controlled = {}, False
        for word in words[2:]:
            key, sep, value = word.partition("=")
            if word == "controlled":
                controlled = True
            elif sep and key in ("pack", "min"):
                settings[key] = number(value, key, allow_zero=key == "min")
            else:
                raise StockError(f"unknown setting {word!r}")
        if settings.keys() != {"pack", "min"}:
            raise StockError(f"{code} needs both pack= and min=")
        if code in self.drugs:
            raise StockError(f"{code} is already registered")
        self.drugs[code] = Drug(code, name, settings["pack"], settings["min"], controlled)

    # ----- the dated events; each method is named do_<verb> -----

    def do_receive(self, code, batch_no, expiry, qty, cost="@0"):
        drug = self.drug(code)
        expiry, qty = calendar_day(expiry), number(qty)
        if not cost.startswith("@"):
            raise StockError("unit cost is written @0.25")
        try:
            price = float(cost[1:])
        except ValueError:
            raise StockError(f"bad unit cost {cost!r}") from None
        if not 0 <= price < 1e6:
            raise StockError(f"bad unit cost {cost!r}")
        if expiry <= self.today:
            raise StockError(f"batch {batch_no} of {code} arrived already expired")
        if any(b.number == batch_no for b in drug.batches):
            raise StockError(f"batch {batch_no} of {code} was already booked in")
        insort(drug.batches, Batch(batch_no, expiry, qty, price))
        self.record("receive", drug, batch_no, qty)

    def do_dispense(self, code, qty, patient, rx=None):
        drug, qty = self.drug(code), number(qty)
        if rx is not None and not (rx.startswith("rx=") and rx[3:]):
            raise StockError(f"expected rx=REF, got {rx!r}")
        if drug.controlled and rx is None:
            raise StockError(f"{drug.name} is controlled: a prescription reference is required")
        available = drug.on_hand(self.today)
        if qty > available:
            raise StockError(f"only {available} of {drug.name} usable, {qty} asked")
        left = qty
        for batch in drug.batches:
            if not left:
                break
            if batch.usable(self.today):
                taken = min(left, batch.qty)
                batch.qty -= taken
                left -= taken
                self.record("dispense", drug, batch.number, taken, patient)
        drug.outstanding[patient] += qty
        if drug.on_hand(self.today) < drug.minimum:
            self.alert(f"{drug.name} is below its minimum of {drug.minimum}")

    def do_return(self, code, qty, patient):
        drug, qty = self.drug(code), number(qty)
        if qty > drug.outstanding[patient]:
            raise StockError(f"{patient} only holds {drug.outstanding[patient]} of {drug.name}")
        drug.outstanding[patient] -= qty
        # returned medicines are never put back on the shelf
        self.record("return", drug, "-", qty, patient)

    def do_recall(self, code, batch_no):
        drug = self.drug(code)
        batch = drug.find_batch(batch_no)
        if batch.quarantined:
            raise StockError(f"batch {batch_no} is already quarantined")
        batch.quarantined = True
        self.record("recall", drug, batch_no, batch.qty)
        exposed = sorted({m.who for m in self.journal
                          if (m.kind, m.code, m.batch) == ("dispense", code, batch_no)})
        if exposed:
            self.alert(f"RECALL {drug.name} {batch_no}: contact {', '.join(exposed)}")

    def do_count(self, code, qty):
        """Reconcile the shelf with the book; differences come off early batches."""
        drug, counted = self.drug(code), number(qty, "count", allow_zero=True)
        expected = drug.on_hand(self.today)
        delta = counted - expected
        if not delta:
            return
        live = [b for b in drug.batches if b.usable(self.today)]
        if delta > 0:
            if not live:
                raise StockError(f"{delta} units of {drug.name} found with no batch to hold them")
            live[-1].qty += delta
            self.record("adjust", drug, live[-1].number, delta)
        else:
            short = -delta
            for batch in live:
                taken = min(short, batch.qty)
                if taken:
                    batch.qty -= taken
                    short -= taken
                    self.record("adjust", drug, batch.number, -taken)
        if drug.controlled:
            self.alert(f"controlled drug discrepancy: {drug.name} {delta:+d}")

    def do_destroy(self):
        for drug in self.drugs.values():
            for batch in drug.batches:
                if batch.qty and (batch.quarantined or batch.expiry <= self.today):
                    self.record("destroy", drug, batch.number, batch.qty)
                    batch.qty = 0

    def alert(self, text):
        self.alerts.append(f"{self.today}  {text}")

    def handle(self, words):
        if words[0] == "drug":
            self.register(words[1:])
            return
        day = calendar_day(words[0])
        if self.today and day < self.today:
            raise StockError(f"{day} is out of order")
        self.today = day
        if len(words) < 2:
            raise StockError("a date on its own does nothing")
        action = getattr(self, "do_" + words[1], None)
        if action is None:
            raise StockError(f"unknown action {words[1]!r}")
        try:
            action(*words[2:])
        except TypeError:
            raise StockError(f"wrong number of values for {words[1]}") from None

    # ----- analysis -----

    def daily_usage(self, code):
        start = self.today - timedelta(days=USAGE_DAYS - 1)
        per_day = defaultdict(int)
        for move in self.journal:
            if move.kind == "dispense" and move.code == code and move.day >= start:
                per_day[move.day] += move.qty
        return fmean(per_day[start + timedelta(days=i)] for i in range(USAGE_DAYS))

    def suggestions(self):
        for drug in self.drugs.values():
            have = drug.on_hand(self.today)
            rate = self.daily_usage(drug.code)
            target = max(drug.minimum, ceil(rate * COVER_DAYS))
            if have >= target:
                continue
            why = f"uses {rate:.1f}/day" if target > drug.minimum else f"minimum {drug.minimum}"
            packs = ceil((target - have) / drug.pack)
            yield ORDER_LINE.substitute(code=drug.code, name=drug.name, packs=packs,
                                        pack=drug.pack, have=have, why=why)


def stock_report(shop):
    day = shop.today
    yield f"STOCK AT {day}"
    total = 0.0
    for code in sorted(shop.drugs):
        drug = shop.drugs[code]
        flag = " [CD]" if drug.controlled else ""
        yield f"{code}  {drug.name}{flag}: {drug.on_hand(day)} usable"
        for batch in drug.batches:
            if not batch.qty:
                continue
            if batch.quarantined:
                state = "QUARANTINED"
            elif batch.expiry <= day:
                state = "EXPIRED"
            elif batch.expiry - day <= WARN_WINDOW:
                state = f"expires in {(batch.expiry - day).days} days"
            else:
                state = ""
            if batch.usable(day):
                total += batch.qty * batch.cost
            line = f"    {batch.number:<8}{batch.expiry}  {batch.qty:>5}  {state}"
            yield line.rstrip()
    yield f"Usable stock value: {total:.2f}"


def register_of_controlled(shop):
    entries = [m for m in shop.journal if shop.drugs[m.code].controlled]
    if not entries:
        return
    yield ""
    yield "CONTROLLED DRUG REGISTER"
    balance = Counter()
    for m in entries:
        if m.kind in ("receive", "adjust"):
            balance[m.code] += m.qty
        elif m.kind in ("dispense", "destroy"):
            balance[m.code] -= m.qty
        yield f"  {m.day} {m.kind:<8} {m.code} {m.batch:<8}{m.qty:>5}  bal {balance[m.code]:>4}  {m.who}".rstrip()


def main():
    shop = Dispensary()
    problems = []
    for line_no, line in enumerate(sys.stdin, 1):
        try:
            words = shlex.split(line, comments=True)
            if words:
                shop.handle(words)
        except (StockError, ValueError) as err:
            problems.append(f"line {line_no}: {err}")
    for problem in problems:
        print("!", problem)
    if shop.today is None:
        print("No dated events.")
        return
    if shop.alerts:
        print("ALERTS")
        for alert in shop.alerts:
            print(textwrap.fill(alert, width=72, initial_indent="  ",
                                subsequent_indent=" " * 14))
        print()
    print(*stock_report(shop), sep="\n")
    orders = list(shop.suggestions())
    if orders:
        print("\nREORDER")
        print(*orders, sep="\n")
    for line in register_of_controlled(shop):
        print(line)


if __name__ == "__main__":
    main()
