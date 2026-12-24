"""A tiny calculator for dates and business days.

Statements, one per line:

    weekend = sat, sun
    holiday "New Year" = 01-01            every year
    holiday "Easter Monday" = easter+1    relative to Easter Sunday
    holiday "Labour Day" = 1st mon of sep
    holiday "Gala" = 2025-07-04           once
    observed on                           weekend holidays move to the next free weekday
    let start = 2025-03-03
    print start + 10 bd                   bd = business days, d, w, mo, y
    print end of month(start) - today_
    print workdays(start, start + 2 mo)

Expressions yield dates, durations or integers.
"""

from __future__ import annotations

import calendar
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache, singledispatch
from typing import NamedTuple

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MONTH_NAMES = ("jan", "feb", "mar", "apr", "may", "jun",
               "jul", "aug", "sep", "oct", "nov", "dec")

TOKEN = re.compile(r"""
    (?P<date>\d{4}-\d{2}-\d{2})
  | (?P<number>\d+)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<op>[-+(),])
  | (?P<space>\s+)
  | (?P<bad>.)
""", re.VERBOSE)


class CalcError(Exception):
    pass


class Token(NamedTuple):
    kind: str
    text: str


@dataclass(frozen=True)
class Span:
    amount: int
    unit: str  # d, w, mo, y or bd

    def __str__(self) -> str:
        return f"{self.amount} {self.unit}"


Value = date | Span | int


def tokenize(text: str) -> Iterator[Token]:
    for match in TOKEN.finditer(text):
        kind = match.lastgroup
        if kind == "bad":
            raise CalcError(f"unexpected character {match[0]!r}")
        if kind != "space":
            yield Token(kind, match[0])
    yield Token("end", "")


def easter(year: int) -> date:
    """Gregorian Easter Sunday (the anonymous 'Meeus' algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * ell) // 433
    month = (h + ell - 7 * m + 90) // 25
    day = (h + ell - 7 * m + 33 * month + 19) % 32
    return date(year, month, day)


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n counts from 1; -1 means the last such weekday of the month."""
    days = [week[weekday] for week in calendar.monthcalendar(year, month) if week[weekday]]
    try:
        return date(year, month, days[n - 1 if n > 0 else n])
    except IndexError:
        raise CalcError(f"month has no weekday number {n}") from None


def shift_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


@dataclass
class Calendar:
    weekend: frozenset[int] = frozenset({5, 6})
    rules: dict[str, tuple] = field(default_factory=dict)
    observed: bool = False

    def occurrence(self, rule: tuple, year: int) -> date | None:
        match rule:
            case ("fixed", month, day):
                # 29 February simply does not happen in common years
                if month == 2 and day == 29 and not calendar.isleap(year):
                    return None
                return date(year, month, day)
            case ("easter", offset):
                return easter(year) + timedelta(days=offset)
            case ("nth", n, weekday, month):
                return nth_weekday(year, month, weekday, n)
            case ("once", when):
                return when if when.year == year else None

    def holidays(self, year: int) -> dict[date, str]:
        return dict(self._holidays(year, self.weekend, self.observed,
                                   tuple(self.rules.items())))

    @staticmethod
    @cache
    def _holidays(year, weekend, observed, rules) -> tuple[tuple[date, str], ...]:
        helper = Calendar(weekend=weekend)
        raw = sorted(
            (when, name) for name, rule in rules
            if (when := helper.occurrence(rule, year)) is not None
        )
        table: dict[date, str] = {}
        for when, name in raw:
            if observed:
                while when.weekday() in weekend or when in table:
                    when += timedelta(days=1)
                    name = name if name.endswith("(observed)") else f"{name} (observed)"
            table.setdefault(when, name)
        return tuple(sorted(table.items()))

    def is_business(self, day: date) -> bool:
        return day.weekday() not in self.weekend and day not in self.holidays(day.year)

    def add_business(self, day: date, count: int) -> date:
        if abs(count) > 100_000:
            raise CalcError("business-day offset is too large")
        step = timedelta(days=1 if count >= 0 else -1)
        for _ in range(abs(count)):
            day += step
            while not self.is_business(day):
                day += step
        return day

    def count_business(self, first: date, last: date) -> int:
        """Business days from first to last, both ends included."""
        if first > last:
            return -self.count_business(last, first)
        total = (last - first).days + 1
        return sum(self.is_business(first + timedelta(days=i)) for i in range(total))


@singledispatch
def render(value) -> str:
    return str(value)


@render.register
def _(value: date) -> str:
    return f"{value.isoformat()} ({value:%a})"


@render.register
def _(value: Span) -> str:
    return f"{value.amount} {value.unit}"


class Interpreter:
    def __init__(self) -> None:
        self.cal = Calendar()
        self.names: dict[str, Value] = {}
        self.tokens: list[Token] = []
        self.pos = 0

    # ----- parser and evaluator -----

    def peek(self) -> Token:
        return self.tokens[self.pos]

    def take(self, expected: str | None = None) -> Token:
        token = self.tokens[self.pos]
        if expected is not None and token.text != expected:
            raise CalcError(f"expected {expected!r}, found {token.text or 'end of line'!r}")
        self.pos += token.kind != "end"
        return token

    def expression(self) -> Value:
        value = self.term()
        while self.peek().text in ("+", "-"):
            sign = 1 if self.take().text == "+" else -1
            value = self.combine(value, self.term(), sign)
        return value

    def combine(self, left: Value, right: Value, sign: int) -> Value:
        match left, right:
            case date(), Span(amount, unit):
                return self.move(left, sign * amount, unit)
            case date(), date() if sign < 0:
                return Span((left - right).days, "d")
            case Span(a, u), Span(b, v) if u == v:
                return Span(a + sign * b, u)
            case int(), int():
                return left + sign * right
        kinds = f"{type(left).__name__.lower()} and {type(right).__name__.lower()}"
        raise CalcError(f"cannot {'add' if sign > 0 else 'subtract'} {kinds}")

    def move(self, day: date, amount: int, unit: str) -> date:
        match unit:
            case "d":
                return day + timedelta(days=amount)
            case "w":
                return day + timedelta(weeks=amount)
            case "mo":
                return shift_months(day, amount)
            case "y":
                return shift_months(day, 12 * amount)
            case _:
                return self.cal.add_business(day, amount)

    def term(self) -> Value:
        token = self.take()
        if token.kind == "date":
            return date.fromisoformat(token.text)
        if token.kind == "number":
            if self.peek().text in ("d", "w", "mo", "y", "bd"):
                return Span(int(token.text), self.take().text)
            return int(token.text)
        if token.text == "(":
            value = self.expression()
            self.take(")")
            return value
        if token.kind == "name":
            if self.peek().text == "(":
                return self.call(token.text)
            if token.text in self.names:
                return self.names[token.text]
            raise CalcError(f"unknown name {token.text!r}")
        raise CalcError(f"unexpected {token.text or 'end of line'!r}")

    def call(self, name: str) -> Value:
        self.take("(")
        args = [self.expression()]
        while self.peek().text == ",":
            self.take()
            args.append(self.expression())
        self.take(")")
        match name, args:
            case "workdays", [date() as a, date() as b]:
                return self.cal.count_business(a, b)
            case "month_end", [date() as a]:
                return a.replace(day=calendar.monthrange(a.year, a.month)[1])
            case "next_workday", [date() as a]:
                return a if self.cal.is_business(a) else self.cal.add_business(a, 1)
            case "easter", [int() as year] if 1583 <= year <= 9999:
                return easter(year)
            case "age", [date() as born, date() as on] if born <= on:
                return on.year - born.year - ((on.month, on.day) < (born.month, born.day))
            case _:
                raise CalcError(f"bad call to {name}")

    def evaluate(self, text: str) -> Value:
        self.tokens, self.pos = list(tokenize(text)), 0
        value = self.expression()
        if self.peek().kind != "end":
            raise CalcError(f"trailing input at {self.peek().text!r}")
        return value

    # ----- statements -----

    def parse_rule(self, text: str) -> tuple:
        if m := re.fullmatch(r"(\d\d)-(\d\d)", text):
            month, day = int(m[1]), int(m[2])
            date(2000, month, day)
            return ("fixed", month, day)
        if m := re.fullmatch(r"easter\s*(?:([+-])\s*(\d{1,3}))?", text):
            offset = int(m[2] or 0)
            return ("easter", -offset if m[1] == "-" else offset)
        if m := re.fullmatch(r"(1st|2nd|3rd|4th|last)\s+(\w{3})\s+of\s+(\w{3})", text):
            if m[2] not in DAY_NAMES or m[3] not in MONTH_NAMES:
                raise CalcError(f"unknown day or month in {text!r}")
            n = -1 if m[1] == "last" else int(m[1][0])
            return ("nth", n, DAY_NAMES.index(m[2]), MONTH_NAMES.index(m[3]) + 1)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return ("once", date.fromisoformat(text))
        raise CalcError(f"unknown holiday rule {text!r}")

    def execute(self, line: str) -> str | None:
        head, _, rest = line.partition(" ")
        rest = rest.strip()
        if head == "print":
            return f"{rest:<36} => {render(self.evaluate(rest))}"
        if head == "let":
            if not (m := re.fullmatch(r"([A-Za-z_]\w*)\s*=\s*(.+)", rest)):
                raise CalcError("expected: let name = expression")
            self.names[m[1]] = self.evaluate(m[2])
        elif head == "holiday":
            if not (m := re.fullmatch(r'"([^"]+)"\s*=\s*(.+)', rest)):
                raise CalcError('expected: holiday "Name" = rule')
            self.cal.rules[m[1]] = self.parse_rule(m[2].strip())
        elif head == "weekend":
            names = [n.strip() for n in rest.lstrip("= ").split(",")]
            if not set(names) <= set(DAY_NAMES) or len(set(names)) >= 7:
                raise CalcError("weekend needs up to six of " + " ".join(DAY_NAMES))
            self.cal.weekend = frozenset(map(DAY_NAMES.index, names))
        elif head == "observed" and rest in ("on", "off"):
            self.cal.observed = rest == "on"
        elif head == "list" and rest.isdigit() and 1583 <= int(rest) <= 9999:
            days = self.cal.holidays(int(rest))
            return "\n".join([f"Holidays {rest}:"]
                             + [f"  {render(d)}  {name}" for d, name in days.items()])
        else:
            raise CalcError(f"unknown statement {line!r}")
        return None


def main() -> None:
    interp = Interpreter()
    failures = 0
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            if (output := interp.execute(line)) is not None:
                print(output)
        except (CalcError, ValueError, OverflowError) as err:
            failures += 1
            print(f"line {number}: error: {err}")
        except RecursionError:
            failures += 1
            print(f"line {number}: error: expression nested too deeply")
    if failures:
        print(f"{failures} statement(s) failed")


if __name__ == "__main__":
    main()
