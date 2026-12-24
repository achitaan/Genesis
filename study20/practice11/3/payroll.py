"""Payroll calculator with progressive tax bands.

Input is CSV-like records, the first field naming the record type:

    band,UPPER,RATE%            upper limit of annual income; '-' = no limit
    allowance,AMOUNT[,TAPER]    annual; lost 1 per 2 earned above TAPER
    insurance,THRESHOLD,RATE%   annual threshold
    grade,NAME,salaried|hourly,RATE
    employee,ID,NAME,GRADE,PENSION%,CODE    CODE: STD, NOALLOW or FLAT20
    hours,ID,NORMAL,OVERTIME
    bonus,ID,AMOUNT,reason
    expense,ID,AMOUNT,reason

Pay is computed for one month.  Money is rounded to the penny, half up,
once per payslip line.
"""

import csv
import sys
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext
from functools import singledispatch

ZERO = Decimal(0)
MONTHS = 12
OVERTIME_RATE = Decimal("1.5")
MAX_HOURS = Decimal(250)


class RecordError(ValueError):
    pass


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def number(text: str, what: str, *, maximum: Decimal | None = None) -> Decimal:
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        raise RecordError(f"{what}: {text!r} is not a number") from None
    if not value.is_finite() or value < 0:
        raise RecordError(f"{what} must not be negative")
    if value > (Decimal(10) ** 9 if maximum is None else maximum):
        raise RecordError(f"{what} is implausibly large: {text}")
    return value


@dataclass(frozen=True)
class Grade:
    name: str
    rate: Decimal


class Salaried(Grade):
    pass


class Hourly(Grade):
    pass


@dataclass(frozen=True)
class Employee:
    ident: str
    name: str
    grade: Grade
    pension_rate: Decimal
    tax_code: str
    hours: Decimal = ZERO
    overtime: Decimal = ZERO
    bonuses: tuple[tuple[str, Decimal], ...] = ()
    expenses: tuple[tuple[str, Decimal], ...] = ()


@singledispatch
def basic_lines(grade: Grade, employee: Employee) -> list[tuple[str, Decimal]]:
    raise TypeError(f"no pay rule for {type(grade).__name__}")


@basic_lines.register
def _(grade: Salaried, employee: Employee):
    return [("salary", money(grade.rate / MONTHS))]


@basic_lines.register
def _(grade: Hourly, employee: Employee):
    lines = [(f"basic {employee.hours}h", money(employee.hours * grade.rate))]
    if employee.overtime:
        extra = employee.overtime * grade.rate * OVERTIME_RATE
        lines.append((f"overtime {employee.overtime}h", money(extra)))
    return lines


@dataclass
class TaxTable:
    limits: list[Decimal] = field(default_factory=list)
    rates: list[Decimal] = field(default_factory=list)
    allowance: Decimal = ZERO
    taper_from: Decimal | None = None
    insurance_threshold: Decimal = ZERO
    insurance_rate: Decimal = ZERO

    def add_band(self, upper: str, rate: str) -> None:
        limit = Decimal("Infinity") if upper == "-" else number(upper, "band limit")
        if self.limits and limit <= self.limits[-1]:
            raise RecordError("band limits must increase")
        self.rates.append(number(rate, "tax rate", maximum=Decimal(100)) / 100)
        self.limits.append(limit)

    def allowance_for(self, annual: Decimal) -> Decimal:
        if self.taper_from is None or annual <= self.taper_from:
            return self.allowance
        return max(ZERO, self.allowance - (annual - self.taper_from) / 2)

    def breakdown(self, taxable: Decimal) -> list[tuple[Decimal, Decimal]]:
        """Split annual taxable income into (rate, amount) slices."""
        if taxable <= 0:
            return []
        top = bisect_left(self.limits, taxable)
        floors = [ZERO, *self.limits]
        return [
            (self.rates[i], min(taxable, self.limits[i]) - floors[i])
            for i in range(min(top + 1, len(self.limits)))
        ]

    def monthly_tax(self, gross: Decimal, code: str) -> Decimal:
        with localcontext(prec=28):
            annual = gross * MONTHS
            if code == "FLAT20":
                return money(gross * Decimal("0.20"))
            free = ZERO if code == "NOALLOW" else self.allowance_for(annual)
            owed = sum((r * a for r, a in self.breakdown(annual - free)), ZERO)
            return money(owed / MONTHS)

    def monthly_insurance(self, gross: Decimal) -> Decimal:
        excess = gross - self.insurance_threshold / MONTHS
        return money(max(ZERO, excess) * self.insurance_rate)


@dataclass(frozen=True)
class Payslip:
    employee: Employee
    earnings: tuple[tuple[str, Decimal], ...]
    deductions: tuple[tuple[str, Decimal], ...]
    reimbursed: Decimal

    @property
    def gross(self) -> Decimal:
        return sum((v for _, v in self.earnings), ZERO)

    @property
    def net(self) -> Decimal:
        return self.gross - sum((v for _, v in self.deductions), ZERO) + self.reimbursed


class Payroll:
    def __init__(self) -> None:
        self.table = TaxTable()
        self.grades: dict[str, Grade] = {}
        self.employees: dict[str, Employee] = {}

    def apply(self, row: list[str]) -> None:
        kind, *args = (cell.strip() for cell in row)
        handler = getattr(self, f"on_{kind}", None)
        if handler is None:
            raise RecordError(f"unknown record type {kind!r}")
        try:
            handler(*args)
        except TypeError:
            raise RecordError(f"wrong number of fields for {kind!r}") from None

    def find(self, ident: str) -> Employee:
        if ident not in self.employees:
            raise RecordError(f"unknown employee {ident}")
        return self.employees[ident]

    def on_band(self, upper, rate):
        self.table.add_band(upper, rate)

    def on_allowance(self, amount, taper=None):
        self.table.allowance = number(amount, "allowance")
        if taper is not None:
            self.table.taper_from = number(taper, "taper start")

    def on_insurance(self, threshold, rate):
        self.table.insurance_threshold = number(threshold, "threshold")
        self.table.insurance_rate = number(rate, "rate", maximum=Decimal(100)) / 100

    def on_grade(self, name, basis, rate):
        kinds = {"salaried": Salaried, "hourly": Hourly}
        if basis not in kinds:
            raise RecordError(f"grade basis must be salaried or hourly, not {basis!r}")
        if name in self.grades:
            raise RecordError(f"grade {name} defined twice")
        self.grades[name] = kinds[basis](name, number(rate, "pay rate"))

    def on_employee(self, ident, name, grade, pension, code):
        if ident in self.employees:
            raise RecordError(f"duplicate employee id {ident}")
        if grade not in self.grades:
            raise RecordError(f"{name}: unknown grade {grade}")
        if code not in ("STD", "NOALLOW", "FLAT20"):
            raise RecordError(f"{name}: unknown tax code {code}")
        share = number(pension, "pension", maximum=Decimal(40)) / 100
        self.employees[ident] = Employee(ident, name, self.grades[grade], share, code)

    def on_hours(self, ident, normal, overtime):
        worker = self.find(ident)
        if not isinstance(worker.grade, Hourly):
            raise RecordError(f"{worker.name} is salaried; hours ignored")
        normal = number(normal, "hours", maximum=MAX_HOURS)
        overtime = number(overtime, "overtime", maximum=MAX_HOURS)
        total = worker.hours + worker.overtime + normal + overtime
        if total > MAX_HOURS:
            raise RecordError(f"{worker.name}: {total} hours exceeds {MAX_HOURS}")
        self.employees[ident] = replace(
            worker, hours=worker.hours + normal, overtime=worker.overtime + overtime
        )

    def on_bonus(self, ident, amount, reason):
        worker = self.find(ident)
        entry = (reason, money(number(amount, "bonus")))
        self.employees[ident] = replace(worker, bonuses=(*worker.bonuses, entry))

    def on_expense(self, ident, amount, reason):
        worker = self.find(ident)
        entry = (reason, money(number(amount, "expense")))
        self.employees[ident] = replace(worker, expenses=(*worker.expenses, entry))

    def payslip(self, worker: Employee) -> Payslip:
        earnings = basic_lines(worker.grade, worker)
        earnings += [(f"bonus: {why}", value) for why, value in worker.bonuses]
        gross = sum((v for _, v in earnings), ZERO)
        pension = money(gross * worker.pension_rate)
        # Pension contributions come out before income tax, not insurance.
        deductions = [
            ("pension", pension),
            ("income tax", self.table.monthly_tax(gross - pension, worker.tax_code)),
            ("insurance", self.table.monthly_insurance(gross)),
        ]
        repaid = sum((v for _, v in worker.expenses), ZERO)
        return Payslip(worker, tuple(earnings), tuple(d for d in deductions if d[1]), repaid)


def render(slip: Payslip) -> str:
    def line(label: str, value: Decimal) -> str:
        return f"  {label:<30.30}{value:>12,.2f}"

    worker = slip.employee
    out = [f"{worker.ident}  {worker.name}  [{worker.grade.name}, {worker.tax_code}]"]
    out += [line(label, value) for label, value in slip.earnings]
    out.append(line("GROSS", slip.gross))
    out += [line(f"less {label}", -value) for label, value in slip.deductions]
    if slip.reimbursed:
        out.append(line("expenses repaid", slip.reimbursed))
    out.append(line("NET PAY", slip.net))
    if slip.gross:
        kept = (slip.net - slip.reimbursed) / slip.gross
        out.append(f"  take-home {kept:.1%} of gross")
    else:
        out.append("  nothing earned this month")
    return "\n".join(out)


def main() -> None:
    payroll, errors = Payroll(), []
    lines = (line for line in sys.stdin)
    reader = csv.reader(lines, skipinitialspace=True)
    for row in reader:
        if not row or row[0].lstrip().startswith("#"):
            continue
        try:
            payroll.apply(row)
        except RecordError as exc:
            errors.append(f"line {reader.line_num}: {exc}")

    if not payroll.table.limits:
        print("No tax bands were given; cannot run payroll.")
    elif payroll.table.limits[-1].is_finite():
        print("The top tax band must be open-ended ('-'); cannot run payroll.")
    else:
        slips = [payroll.payslip(e) for _, e in sorted(payroll.employees.items())]
        for slip in slips:
            print(render(slip), end="\n\n")
        print(f"Employees paid: {len(slips)}")
        for label, total in (
            ("gross", sum((s.gross for s in slips), ZERO)),
            ("net", sum((s.net for s in slips), ZERO)),
        ):
            print(f"Total {label:<6}{total:>14,.2f}")
        owed: dict[str, Decimal] = {}
        for slip in slips:
            for label, value in slip.deductions:
                owed[label] = owed.get(label, ZERO) + value
        for label, value in sorted(owed.items()):
            print(f"  remit {label:<12}{value:>12,.2f}")
    if errors:
        print("\nRejected records:", *errors, sep="\n  ")


if __name__ == "__main__":
    main()
