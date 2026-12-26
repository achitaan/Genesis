"""Compute personal income tax returns for a fictional country from a plain key/value file."""
from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal, InvalidOperation, getcontext
from functools import reduce
from typing import Final, NamedTuple

getcontext().prec = 28

D = Decimal
ZERO: Final = D("0")


class Band(NamedTuple):
    upper: Decimal | None
    rate: Decimal


BANDS: Final[dict[str, tuple[Band, ...]]] = {
    "single": (Band(D(12000), D("0")), Band(D(40000), D("0.19")),
               Band(D(90000), D("0.32")), Band(None, D("0.45"))),
    "joint": (Band(D(24000), D("0")), Band(D(80000), D("0.19")),
              Band(D(180000), D("0.32")), Band(None, D("0.45"))),
}

CHILD_CREDIT: Final = D(900)
PENSION_LIMIT: Final = D("0.15")
DONATION_LIMIT: Final = D("0.10")
TAPER_START: Final = D(100000)
INCOME_KINDS: Final = ("salary", "freelance", "rent", "interest", "dividend")


class FormError(Exception):
    pass


@dataclass
class Filing:
    name: str
    status: str = "single"
    age: int | None = None
    children: int = 0
    income: dict[str, Decimal] = field(default_factory=dict)
    deductions: dict[str, Decimal] = field(default_factory=dict)
    withheld: Decimal = ZERO
    faults: list[str] = field(default_factory=list)

    def total(self, *kinds: str) -> Decimal:
        return sum((self.income.get(k, ZERO) for k in kinds), ZERO)


def amount(text: str) -> Decimal:
    try:
        value = D(text.replace(",", "").replace("_", ""))
    except InvalidOperation:
        raise FormError(f"not a number: {text!r}") from None
    if not value.is_finite() or value < 0 or value > D("1e9"):
        raise FormError(f"amount out of range: {text}")
    return value.quantize(D("0.01"), rounding=ROUND_HALF_EVEN)


def whole(text: str, limit: int) -> int:
    if not text.isdigit() or int(text) > limit:
        raise FormError(f"expected a whole number up to {limit}, got {text!r}")
    return int(text)


def set_status(filing: Filing, value: str) -> None:
    if value not in BANDS:
        raise FormError(f"status must be one of {', '.join(BANDS)}")
    filing.status = value


def set_field(filing: Filing, key: str, value: str) -> None:
    setters: dict[str, Callable[[], None]] = {
        "status": lambda: set_status(filing, value),
        "age": lambda: setattr(filing, "age", whole(value, 120)),
        "children": lambda: setattr(filing, "children", whole(value, 20)),
        "withheld": lambda: setattr(filing, "withheld", filing.withheld + amount(value)),
    }
    if key in setters:
        setters[key]()
    elif key in INCOME_KINDS:
        filing.income[key] = filing.income.get(key, ZERO) + amount(value)
    elif key in ("pension", "donation", "expenses", "loss"):
        filing.deductions[key] = filing.deductions.get(key, ZERO) + amount(value)
    else:
        raise FormError(f"unknown field {key!r}")


def read_filings(lines: list[str]) -> Iterator[Filing | str]:
    """Yield each completed filing, and a string for every line outside of one."""
    current: Filing | None = None
    for number, raw in enumerate(lines, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            if current:
                yield current
            current = Filing(line[1:-1].strip() or f"filer on line {number}")
            continue
        if current is None:
            yield f"line {number}: data before the first [name]"
            continue
        key, sep, value = line.partition("=")
        try:
            if not sep:
                raise FormError("missing '='")
            set_field(current, key.strip().lower(), value.strip())
        except FormError as error:
            current.faults.append(f"line {number}: {error}")
    if current:
        yield current


def allowance(filing: Filing, adjusted: Decimal) -> Decimal:
    """Extra allowance for the over-65s, withdrawn by 1 for every 2 earned above the taper."""
    if filing.age is None or filing.age < 65:
        return ZERO
    base = D(2500) if filing.status == "single" else D(4000)
    excess = max(ZERO, adjusted - TAPER_START)
    return max(ZERO, base - excess / 2)


def apply_deductions(filing: Filing) -> tuple[Decimal, list[tuple[str, Decimal]]]:
    notes: list[tuple[str, Decimal]] = []
    earned = filing.total("salary", "freelance")
    gross = filing.total(*INCOME_KINDS)

    expenses = min(filing.deductions.get("expenses", ZERO), filing.total("freelance", "rent"))
    pension = min(filing.deductions.get("pension", ZERO), earned * PENSION_LIMIT)
    savings_relief = min(filing.total("interest"), D(1000))
    loss = min(filing.deductions.get("loss", ZERO), filing.total("rent"))
    for label, value in (("business expenses", expenses), ("pension contributions", pension),
                         ("interest relief", savings_relief), ("rental loss", loss)):
        if value:
            notes.append((label, value))
    adjusted = max(ZERO, gross - sum((v for _, v in notes), ZERO))

    donation = min(filing.deductions.get("donation", ZERO), adjusted * DONATION_LIMIT)
    if donation:
        notes.append(("charitable gifts", donation))
        adjusted -= donation
    extra = allowance(filing, adjusted)
    if extra:
        notes.append(("age allowance", extra))
        adjusted = max(ZERO, adjusted - extra)
    return adjusted.quantize(D(1), rounding=ROUND_DOWN), notes


def banded_tax(taxable: Decimal, bands: tuple[Band, ...]) -> list[tuple[Decimal, Decimal, Decimal]]:
    """Return (slice of income, rate, tax) for each band that is reached."""
    slices = []
    floor = ZERO
    for upper, rate in bands:
        top = taxable if upper is None else min(taxable, upper)
        if top > floor:
            portion = top - floor
            slices.append((portion, rate, (portion * rate).quantize(D("0.01"))))
        if upper is None or taxable <= upper:
            break
        floor = upper
    return slices


def credits(filing: Filing, taxable: Decimal, tax: Decimal) -> Decimal:
    cap = D(60000) if filing.status == "single" else D(110000)
    if not filing.children or taxable > cap * 2:
        return ZERO
    credit = CHILD_CREDIT * filing.children
    if taxable > cap:
        credit = credit * (cap * 2 - taxable) / cap
    return min(credit.quantize(D("0.01")), tax)


def instalments(balance: Decimal) -> list[tuple[str, Decimal]]:
    """Split a large bill into equal parts; the first one absorbs the odd pennies."""
    if balance <= D(1000):
        return []
    dates = ("31 Jan", "30 Apr", "31 Jul", "31 Oct")
    count = 2 if balance <= D(5000) else len(dates)
    step = len(dates) // count
    share = (balance / count).quantize(D("0.01"), rounding=ROUND_DOWN)
    first = balance - share * (count - 1)
    return [(dates[i * step], first if i == 0 else share) for i in range(count)]


def assess(filing: Filing) -> tuple[Decimal, Decimal, Decimal]:
    """Print the assessment and return (gross, liability, balance due)."""
    gross = filing.total(*INCOME_KINDS)
    taxable, notes = apply_deductions(filing)
    print(f"Assessment for {filing.name} ({filing.status})")
    for kind in INCOME_KINDS:
        if kind in filing.income:
            print(f"  {kind:<28}{filing.income[kind]:>14,.2f}")
    print(f"  {'gross income':<28}{gross:>14,.2f}")
    for label, value in notes:
        print(f"  less {label:<23}{value:>14,.2f}")
    print(f"  {'taxable income':<28}{taxable:>14,.0f}")
    slices = banded_tax(taxable, BANDS[filing.status])
    for portion, rate, tax in slices:
        print(f"    {portion:>10,.0f} at {rate:>4.0%} = {tax:>12,.2f}")
    tax = reduce(lambda total, part: total + part[2], slices, ZERO)
    credit = credits(filing, taxable, tax)
    if credit:
        print(f"  {'child credit':<28}{-credit:>14,.2f}")
    liability = tax - credit
    balance = liability - filing.withheld
    print(f"  {'tax':<28}{liability:>14,.2f}")
    print(f"  {'already withheld':<28}{filing.withheld:>14,.2f}")
    verdict = "to pay" if balance > 0 else "refund" if balance < 0 else "settled"
    print(f"  {verdict:<28}{abs(balance):>14,.2f}")
    for due, part in instalments(balance):
        print(f"    due {due:<20}{part:>14,.2f}")
    if gross:
        marginal = slices[-1][1] if slices else ZERO
        print(f"  effective rate {liability / gross:.1%}, marginal rate {marginal:.0%}")
    for fault in filing.faults:
        print(f"  ! {fault}")
    print()
    return gross, liability, balance


def main() -> None:
    strays: list[str] = []
    results: dict[str, tuple[Decimal, Decimal, Decimal]] = {}
    for item in read_filings(sys.stdin.read().splitlines()):
        match item:
            case str():
                strays.append(item)
            case Filing(name=name) if name in results:
                strays.append(f"second return for {name} ignored")
            case Filing(income=income, name=name, faults=faults) if not income:
                strays.append(f"{name}: no income declared")
                strays.extend(f"{name}: {fault}" for fault in faults)
            case Filing():
                results[item.name] = assess(item)
    if results:
        gross, liability, balance = (sum(column, ZERO) for column in zip(*results.values()))
        print(f"{len(results)} return(s): income {gross:,.2f}, tax {liability:,.2f}, net due {balance:,.2f}")
        top = max(results, key=lambda n: results[n][1])
        print(f"Largest bill: {top}")
    else:
        print("No returns to assess.")
    for stray in strays:
        print("!", stray)


if __name__ == "__main__":
    main()
