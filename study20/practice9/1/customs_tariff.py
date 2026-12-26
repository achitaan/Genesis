"""Customs tariff desk: work out import duty from a tariff and written rules.

Statements, one per line ('--' starts a comment):

    tariff 0901.21 "Roasted coffee" duty 7.5% + 2.10/kg
    rule gsp on 09 when origin in {KE, TZ} set duty = duty / 2
    rule vat on * set vat = 20% * (value + duty)
    entry E1 code 0901.21 origin KE value 1200 kg 300 units 0
    assess E1        the amounts due
    explain E1       the same with every rule that fired
    list 09          tariff lines below a heading
    drop gsp         remove a rule
    totals           everything assessed so far

A tariff line applies to all codes that start with its digits; the longest
one wins.  Rules run in the order in which they were written.  Conditions
and amounts share one small expression language.
"""

import re
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, DivisionByZero, InvalidOperation
from typing import NamedTuple, NoReturn

Value = Decimal | str | bool
Env = Mapping[str, Value]

CHARGES = ("duty", "excise", "vat", "fee")
FACTS = ("origin", "value", "kg", "units", "code")


class TariffError(Exception):
    """Something in a statement is wrong; the text is shown to the user."""


# --- Expressions ----------------------------------------------------------

class Token(NamedTuple):
    kind: str
    text: str


TOKEN_PATTERN = re.compile(r"""
    (?P<number>\d+(?:\.\d+)?)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<string>'[^']*')
  | (?P<op><=|>=|<>|[-+*/%<>=(){},])
  | (?P<space>\s+)
  | (?P<bad>.)
""", re.VERBOSE)


def tokenize(text: str) -> Iterator[Token]:
    for match in TOKEN_PATTERN.finditer(text):
        kind = match.lastgroup or "bad"
        if kind == "bad":
            raise TariffError(f"unexpected character {match.group()!r}")
        if kind != "space":
            yield Token(kind, match.group())
    yield Token("end", "end of line")


@dataclass(frozen=True)
class Literal:
    value: Decimal | str


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Unary:
    op: str
    operand: "Expr"


@dataclass(frozen=True)
class Binary:
    op: str
    left: "Expr"
    right: "Expr"


@dataclass(frozen=True)
class Member:
    item: "Expr"
    choices: frozenset[str]


@dataclass(frozen=True)
class Call:
    function: str
    args: tuple["Expr", ...]


Expr = Literal | Name | Unary | Binary | Member | Call


class Parser:
    """Precedence climbing over a list of tokens."""

    LEVELS = {"or": 1, "and": 2, "=": 4, "<>": 4, "<": 4, ">": 4, "<=": 4,
              ">=": 4, "in": 4, "+": 5, "-": 5, "*": 6, "/": 6}
    UNITS = {"kg": "kg", "unit": "units"}

    def __init__(self, text: str) -> None:
        self.tokens = list(tokenize(text))
        self.position = 0

    @property
    def current(self) -> Token:
        return self.tokens[self.position]

    def advance(self) -> Token:
        token = self.current
        self.position += 1
        return token

    def accept(self, text: str) -> bool:
        if self.current.text == text and self.current.kind != "string":
            self.position += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            self.fail(f"expected {text!r}")

    def fail(self, message: str) -> NoReturn:
        raise TariffError(f"{message}, found {self.current.text!r}")

    def parse(self) -> Expr:
        tree = self.expression(0)
        if self.current.kind != "end":
            self.fail("expected an operator")
        return tree

    def expression(self, minimum: int) -> Expr:
        left = self.operand()
        while (level := self.LEVELS.get(self.current.text, -1)) > minimum:
            op = self.advance().text
            if op == "in":
                left = Member(left, self.choices())
            elif op == "/" and self.current.text in self.UNITS:
                quantity = Name(self.UNITS[self.advance().text])
                left = Binary("*", left, quantity)
            else:
                left = Binary(op, left, self.expression(level))
        return left

    def operand(self) -> Expr:
        if self.accept("not"):
            return Unary("not", self.expression(3))
        if self.accept("-"):
            return Unary("-", self.expression(6))
        if self.accept("("):
            inner = self.expression(0)
            self.expect(")")
            return inner
        token = self.current
        match token.kind:
            case "number":
                self.advance()
                number = Decimal(token.text)
                return Literal(number / 100 if self.accept("%") else number)
            case "string":
                self.advance()
                return Literal(token.text[1:-1])
            case "name" if token.text not in self.LEVELS:
                self.advance()
                return self.call(token.text) if self.accept("(") else self.name(token.text)
        self.fail("expected a value")

    def name(self, text: str) -> Expr:
        if text in CHARGES or text in FACTS:
            return Name(text)
        if re.fullmatch("[A-Z]{2}", text):
            return Literal(text)
        raise TariffError(f"unknown name {text!r}")

    def call(self, function: str) -> Expr:
        if function not in ("min", "max"):
            raise TariffError(f"unknown function {function!r}")
        args = [self.expression(0)]
        while self.accept(","):
            args.append(self.expression(0))
        self.expect(")")
        return Call(function, tuple(args))

    def choices(self) -> frozenset[str]:
        self.expect("{")
        found = set()
        while True:
            if self.current.kind != "name":
                self.fail("expected a country")
            found.add(self.advance().text)
            if self.accept("}"):
                return frozenset(found)
            self.expect(",")


def number(value: Value) -> Decimal:
    if not isinstance(value, Decimal):
        raise TariffError(f"{value!r} is not a number")
    return value


def truth(value: Value) -> bool:
    if not isinstance(value, bool):
        raise TariffError(f"{value} is not a condition")
    return value


def evaluate(expr: Expr, env: Env) -> Value:
    match expr:
        case Literal(value):
            return value
        case Name(name):
            return env[name]
        case Unary("not", operand):
            return not truth(evaluate(operand, env))
        case Unary(_, operand):
            return -number(evaluate(operand, env))
        case Member(item, choices):
            return evaluate(item, env) in choices
        case Call(function, args):
            values = [number(evaluate(arg, env)) for arg in args]
            return min(values) if function == "min" else max(values)
        case Binary("and", left, right):
            return truth(evaluate(left, env)) and truth(evaluate(right, env))
        case Binary("or", left, right):
            return truth(evaluate(left, env)) or truth(evaluate(right, env))
        case Binary("=", left, right):
            return evaluate(left, env) == evaluate(right, env)
        case Binary("<>", left, right):
            return evaluate(left, env) != evaluate(right, env)
        case Binary(op, left, right):
            return arithmetic(op, number(evaluate(left, env)), number(evaluate(right, env)))
    raise AssertionError(f"unhandled expression {expr}")


def arithmetic(op: str, a: Decimal, b: Decimal) -> Value:
    match op:
        case "+":
            return a + b
        case "-":
            return a - b
        case "*":
            return a * b
        case "/":
            try:
                return a / b
            except (DivisionByZero, InvalidOperation):
                raise TariffError("division by zero") from None
        case "<":
            return a < b
        case "<=":
            return a <= b
        case ">":
            return a > b
        case _:
            return a >= b


# --- The tariff -----------------------------------------------------------

def digits(code: str) -> str:
    plain = code.replace(".", "")
    if not plain.isdigit() or not 2 <= len(plain) <= 10:
        raise TariffError(f"bad tariff code {code!r}")
    return plain


def cents(amount: Decimal) -> Decimal:
    try:
        return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)
    except InvalidOperation:
        raise TariffError("amount too large") from None


@dataclass(frozen=True)
class Line:
    code: str
    title: str
    source: str
    duty: Expr


@dataclass(frozen=True)
class Rule:
    name: str
    prefix: str
    condition: Expr | None
    target: str
    amount: Expr

    def applies(self, env: dict[str, Value]) -> bool:
        if not str(env["code"]).startswith(self.prefix):
            return False
        return self.condition is None or truth(evaluate(self.condition, env))


@dataclass(frozen=True)
class Entry:
    name: str
    code: str
    origin: str
    value: Decimal
    kg: Decimal
    units: Decimal


@dataclass(frozen=True)
class Assessment:
    entry: Entry
    line: Line
    charges: dict[str, Decimal]
    trail: list[str]

    @property
    def total(self) -> Decimal:
        return sum(self.charges.values(), Decimal(0))


class Tariff:
    def __init__(self) -> None:
        self.lines: dict[str, Line] = {}
        self.rules: dict[str, Rule] = {}

    def find(self, code: str) -> Line:
        for length in range(len(code), 1, -1):
            if line := self.lines.get(code[:length]):
                return line
        raise TariffError(f"no tariff line covers {code}")

    def assess(self, entry: Entry) -> Assessment:
        line = self.find(entry.code)
        env: dict[str, Value] = {name: getattr(entry, name) for name in FACTS}
        env.update(dict.fromkeys(CHARGES, cents(Decimal(0))))
        env["duty"] = cents(number(evaluate(line.duty, env)))
        trail = [f"{line.code} {line.title}: duty {line.source} = {env['duty']}"]
        for rule in self.rules.values():
            try:
                if not rule.applies(env):
                    continue
                before = env[rule.target]
                after = cents(max(Decimal(0), number(evaluate(rule.amount, env))))
            except TariffError as error:
                raise TariffError(f"rule {rule.name}: {error}") from None
            env[rule.target] = after
            trail.append(f"{rule.name}: {rule.target} {before} -> {after}")
        charges = {name: number(env[name]) for name in CHARGES if env[name]}
        return Assessment(entry, line, charges, trail)


# --- Statements -----------------------------------------------------------

class Desk:
    TARIFF = re.compile(r'([\d.]+)\s+"([^"]+)"\s+duty\s+(.+)')
    RULE = re.compile(r"(\w+)\s+on\s+(\*|[\d.]+)(?:\s+when\s+(.+?))?\s+set\s+(\w+)\s*=\s*(.+)")

    def __init__(self) -> None:
        self.tariff = Tariff()
        self.entries: dict[str, Entry] = {}
        self.assessed: dict[str, Assessment] = {}

    def execute(self, statement: str) -> Iterator[str]:
        verb, _, rest = statement.partition(" ")
        rest = rest.strip()
        match verb:
            case "tariff":
                self.add_line(rest)
            case "rule":
                self.add_rule(rest)
            case "drop":
                if self.tariff.rules.pop(rest, None) is None:
                    raise TariffError(f"no rule {rest!r}")
            case "entry":
                self.add_entry(rest.split())
            case "assess":
                result = self.assess(rest)
                parts = [f"{name} {amount}" for name, amount in result.charges.items()]
                yield f"{rest}: {', '.join(parts) or 'free'}; total {cents(result.total)}"
            case "explain":
                result = self.assess(rest)
                yield f"{rest}: total {cents(result.total)}"
                yield from (f"    {step}" for step in result.trail)
            case "list":
                yield from self.list_lines(digits(rest))
            case "totals":
                yield from self.totals()
            case _:
                raise TariffError(f"unknown statement {verb!r}")

    def add_line(self, text: str) -> None:
        if not (match := self.TARIFF.fullmatch(text)):
            raise TariffError('expected: tariff CODE "TITLE" duty AMOUNT')
        code, title, source = match.groups()
        # A leading percentage is a share of the customs value.
        expression = re.sub(r"(\d+(?:\.\d+)?%)(?!\s*\*)", r"(\1 * value)", source)
        self.tariff.lines[digits(code)] = Line(code, title, source, Parser(expression).parse())

    def add_rule(self, text: str) -> None:
        if not (match := self.RULE.fullmatch(text)):
            raise TariffError("expected: rule NAME on CODE [when CONDITION] set CHARGE = AMOUNT")
        name, code, condition, target, amount = match.groups()
        if name in self.tariff.rules:
            raise TariffError(f"rule {name} already exists")
        if target not in CHARGES:
            raise TariffError(f"cannot set {target!r}")
        self.tariff.rules[name] = Rule(
            name,
            "" if code == "*" else digits(code),
            Parser(condition).parse() if condition else None,
            target,
            Parser(amount).parse(),
        )

    def add_entry(self, words: list[str]) -> None:
        name, *pairs = words or [""]
        given = dict(zip(pairs[::2], pairs[1::2]))
        if not name or len(pairs) % 2 or not given.keys() <= set(FACTS):
            raise TariffError("expected: entry NAME followed by facts and values")
        if missing := {"code", "origin", "value"} - given.keys():
            raise TariffError(f"entry {name} lacks {', '.join(sorted(missing))}")
        amounts = {}
        for fact in ("value", "kg", "units"):
            text = given.get(fact, "0")
            if not re.fullmatch(r"\d+(\.\d+)?", text):
                raise TariffError(f"bad {fact} {text!r}")
            amounts[fact] = Decimal(text)
        self.entries[name] = Entry(name, digits(given["code"]), given["origin"], **amounts)
        self.assessed.pop(name, None)

    def assess(self, name: str) -> Assessment:
        if name not in self.entries:
            raise TariffError(f"no entry {name!r}")
        result = self.tariff.assess(self.entries[name])
        self.assessed[name] = result
        return result

    def list_lines(self, prefix: str) -> Iterator[str]:
        found = [item for item in sorted(self.tariff.lines.items()) if item[0].startswith(prefix)]
        for plain, line in found:
            indent = "  " * (len(plain) // 2)
            yield f"{indent}{line.code} {line.title} ({line.source})"
        if not found:
            yield f"nothing under {prefix}"

    def totals(self) -> Iterator[str]:
        sums = dict.fromkeys(CHARGES, Decimal(0))
        for result in self.assessed.values():
            for name, amount in result.charges.items():
                sums[name] += amount
        yield f"{len(self.assessed)} entries assessed"
        for name, amount in sums.items():
            yield f"    {name:<8}{cents(amount):>12,}"
        yield f"    {'total':<8}{cents(sum(sums.values(), Decimal(0))):>12,}"


def main() -> None:
    desk = Desk()
    for number_, line in enumerate(sys.stdin, start=1):
        statement = line.split("--")[0].strip()
        if not statement:
            continue
        try:
            for reply in desk.execute(statement):
                print(reply)
        except TariffError as error:
            print(f"{number_}: {error}")


if __name__ == "__main__":
    main()
