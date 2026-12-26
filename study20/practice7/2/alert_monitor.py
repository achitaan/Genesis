"""Evaluate alert rules against a stream of metric samples.

    rule NAME when EXPR [for SECONDS] severity LEVEL
    silence NAME host=GLOB from=T to=T
    inhibit SOURCE_ALERT TARGET_ALERT
    sample T HOST METRIC=VALUE [METRIC=VALUE ...]

EXPR combines comparisons with and / or / not and parentheses. Operands are
numbers, metric names (latest value) or func(metric, window) where func is one
of avg, min, max, sum, count, rate. Samples must arrive in time order.
"""
from __future__ import annotations

import operator
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from fnmatch import fnmatch
from typing import Callable, NamedTuple

History = dict[str, deque[tuple[int, float]]]
Numeric = Callable[[History, int], "float | None"]
Predicate = Callable[[History, int], "bool | None"]

MAX_WINDOW = 3600
TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<name>[A-Za-z_]\w*)|(?P<op>>=|<=|==|!=|[<>(),+\-*/]))")
COMPARE = {">": operator.gt, "<": operator.lt, ">=": operator.ge,
           "<=": operator.le, "==": operator.eq, "!=": operator.ne}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
SEVERITIES = ("info", "warning", "critical")


class RuleError(Exception):
    pass


class Token(NamedTuple):
    kind: str
    text: str


def tokenize(text: str) -> list[Token]:
    tokens, position = [], 0
    text = text.rstrip()
    while position < len(text):
        found = TOKEN.match(text, position)
        if not found:
            raise RuleError(f"unexpected character {text[position:].strip()[0]!r}")
        kind = found.lastgroup or "op"
        tokens.append(Token(kind, found[kind]))
        position = found.end()
    return tokens


def _rate(points: list[tuple[int, float]]) -> float | None:
    if len(points) < 2 or points[-1][0] == points[0][0]:
        return None
    return (points[-1][1] - points[0][1]) / (points[-1][0] - points[0][0])


FUNCTIONS: dict[str, Callable[[list[tuple[int, float]]], float | None]] = {
    "avg": lambda p: sum(v for _, v in p) / len(p),
    "min": lambda p: min(v for _, v in p),
    "max": lambda p: max(v for _, v in p),
    "sum": lambda p: sum(v for _, v in p),
    "count": lambda p: float(len(p)),
    "rate": _rate,
}


class Parser:
    """Recursive descent; compiles straight into closures.

    A closure returns None when data is missing, and None propagates the way it
    does in three-valued logic.
    """

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def peek(self) -> str:
        return self.tokens[self.index].text if self.index < len(self.tokens) else ""

    def take(self, expected: str | None = None) -> Token:
        if self.index >= len(self.tokens):
            raise RuleError(f"expression ends early, wanted {expected or 'more'}")
        token = self.tokens[self.index]
        if expected is not None and token.text != expected:
            raise RuleError(f"wanted {expected!r} but found {token.text!r}")
        self.index += 1
        return token

    def condition(self) -> Predicate:
        left = self.conjunction()
        while self.peek() == "or":
            self.take()
            left = self._logic(left, self.conjunction(), decisive=True)
        return left

    def conjunction(self) -> Predicate:
        left = self.negation()
        while self.peek() == "and":
            self.take()
            left = self._logic(left, self.negation(), decisive=False)
        return left

    @staticmethod
    def _logic(left: Predicate, right: Predicate, decisive: bool) -> Predicate:
        def evaluate(history: History, now: int) -> bool | None:
            a, b = left(history, now), right(history, now)
            if decisive in (a, b):
                return decisive
            return None if None in (a, b) else not decisive

        return evaluate

    def negation(self) -> Predicate:
        if self.peek() == "not":
            self.take()
            inner = self.negation()
            return lambda h, t: None if (v := inner(h, t)) is None else not v
        if self.peek() == "(":
            self.take()
            inner = self.condition()
            self.take(")")
            return inner
        return self.comparison()

    def comparison(self) -> Predicate:
        left = self.sum()
        symbol = self.take().text
        if symbol not in COMPARE:
            raise RuleError(f"{symbol!r} is not a comparison")
        return self._binary(left, self.sum(), COMPARE[symbol])

    @staticmethod
    def _binary(left: Numeric, right: Numeric, apply: Callable) -> Callable:
        def evaluate(history: History, now: int):
            a, b = left(history, now), right(history, now)
            if a is None or b is None or (apply is operator.truediv and b == 0):
                return None
            return apply(a, b)

        return evaluate

    def sum(self) -> Numeric:
        left = self.product()
        while self.peek() in ("+", "-"):
            symbol = self.take().text
            left = self._binary(left, self.product(), ARITHMETIC[symbol])
        return left

    def product(self) -> Numeric:
        left = self.operand()
        while self.peek() in ("*", "/"):
            symbol = self.take().text
            left = self._binary(left, self.operand(), ARITHMETIC[symbol])
        return left

    def operand(self) -> Numeric:
        token = self.take()
        if token.kind == "num":
            constant = float(token.text)
            return lambda h, t: constant
        if token.kind != "name":
            raise RuleError(f"unexpected {token.text!r}")
        if self.peek() != "(":
            metric = token.text
            return lambda h, t: h[metric][-1][1] if metric in h else None
        if token.text not in FUNCTIONS:
            raise RuleError(f"unknown function {token.text}")
        function = FUNCTIONS[token.text]
        self.take("(")
        metric = self.take().text
        self.take(",")
        window_token = self.take()
        self.take(")")
        if window_token.kind != "num" or not 0 < float(window_token.text) <= MAX_WINDOW:
            raise RuleError(f"window must be 1..{MAX_WINDOW} seconds")
        window = float(window_token.text)

        def aggregate(history: History, now: int) -> float | None:
            points = [p for p in history.get(metric, ()) if p[0] > now - window]
            return function(points) if points else None

        return aggregate


class Phase(Enum):
    OK = "ok"
    PENDING = "pending"
    FIRING = "firing"


@dataclass
class Rule:
    name: str
    test: Predicate
    hold: int
    severity: str


@dataclass
class Alert:
    phase: Phase = Phase.OK
    since: int = 0
    fired: int = 0
    total_firing: int = 0
    notified: bool = False


@dataclass
class Silence:
    rule: str
    host: str
    start: int
    end: int

    def covers(self, rule: str, host: str, now: int) -> bool:
        return self.rule == rule and self.start <= now < self.end and fnmatch(host, self.host)


@dataclass
class Monitor:
    rules: dict[str, Rule] = field(default_factory=dict)
    silences: list[Silence] = field(default_factory=list)
    inhibits: list[tuple[str, str]] = field(default_factory=list)
    hosts: dict[str, History] = field(default_factory=dict)
    alerts: dict[tuple[str, str], Alert] = field(default_factory=dict)
    now: int = 0
    samples: int = 0

    def add_rule(self, text: str) -> None:
        found = re.fullmatch(r"(\w+)\s+when\s+(.+?)(?:\s+for\s+(\d+))?\s+severity\s+(\w+)", text)
        if not found:
            raise RuleError("expected: rule NAME when EXPR [for N] severity LEVEL")
        name, expression, hold, severity = found.groups()
        if name in self.rules:
            raise RuleError(f"rule {name} is already defined")
        if severity not in SEVERITIES:
            raise RuleError(f"severity must be one of {', '.join(SEVERITIES)}")
        parser = Parser(tokenize(expression))
        test = parser.condition()
        if parser.peek():
            raise RuleError(f"trailing input at {parser.peek()!r}")
        self.rules[name] = Rule(name, test, int(hold or 0), severity)

    def add_silence(self, words: list[str]) -> None:
        options = dict(w.split("=", 1) for w in words[1:] if "=" in w)
        if not words or words[0] not in self.rules or options.keys() != {"host", "from", "to"}:
            raise RuleError("expected: silence RULE host=GLOB from=T to=T")
        start, end = int(options["from"]), int(options["to"])
        if end <= start:
            raise RuleError("silence ends before it starts")
        self.silences.append(Silence(words[0], options["host"], start, end))

    def ingest(self, words: list[str]) -> None:
        if len(words) < 3 or not words[0].isdigit():
            raise RuleError("expected: sample T HOST metric=value ...")
        time, host = int(words[0]), words[1]
        if time < self.now:
            raise RuleError(f"sample at {time} is older than {self.now}")
        readings = {}
        for item in words[2:]:
            metric, sep, value = item.partition("=")
            if not sep:
                raise RuleError(f"bad reading {item!r}")
            readings[metric] = float(value)
        self.now = time
        self.samples += 1
        history = self.hosts.setdefault(host, {})
        for metric, value in readings.items():
            series = history.setdefault(metric, deque())
            series.append((time, value))
            while series[0][0] <= time - MAX_WINDOW:
                series.popleft()
        for rule in self.rules.values():
            self.step(rule, host, rule.test(history, time))

    def muted_by(self, rule: str, host: str) -> str | None:
        if any(s.covers(rule, host, self.now) for s in self.silences):
            return "silenced"
        for source, target in self.inhibits:
            other = self.alerts.get((source, host))
            if target == rule and other is not None and other.phase is Phase.FIRING:
                return f"inhibited by {source}"
        return None

    def emit(self, verb: str, rule: Rule, host: str, detail: str = "") -> None:
        print(f"{self.now:>5} {verb:<8} {rule.severity:<8} {rule.name} on {host}{detail}")

    def step(self, rule: Rule, host: str, result: bool | None) -> None:
        if result is None:
            return  # not enough data: keep the previous state
        alert = self.alerts.setdefault((rule.name, host), Alert())
        if result:
            if alert.phase is Phase.OK:
                alert.phase, alert.since = Phase.PENDING, self.now
                if rule.hold:
                    self.emit("pending", rule, host)
            if alert.phase is Phase.PENDING and self.now - alert.since >= rule.hold:
                alert.phase = Phase.FIRING
                alert.fired += 1
                alert.since = self.now
                muted = self.muted_by(rule.name, host)
                alert.notified = muted is None
                self.emit("FIRING", rule, host, f" ({muted})" if muted else "")
            elif alert.phase is Phase.FIRING and not alert.notified and not self.muted_by(rule.name, host):
                alert.notified = True
                self.emit("NOTIFY", rule, host, " (no longer muted)")
        elif alert.phase is Phase.FIRING:
            lasted = self.now - alert.since
            alert.total_firing += lasted
            alert.phase = Phase.OK
            self.emit("resolved", rule, host, f" after {lasted}s")
        else:
            alert.phase = Phase.OK

    def summary(self) -> None:
        print(f"-- {self.samples} samples, {len(self.hosts)} hosts, {len(self.rules)} rules")
        by_severity = {level: 0 for level in SEVERITIES}
        for (name, host), alert in sorted(self.alerts.items()):
            if not alert.fired:
                continue
            by_severity[self.rules[name].severity] += alert.fired
            total = alert.total_firing
            if alert.phase is Phase.FIRING:
                total += self.now - alert.since
            print(f"{name}/{host}: fired {alert.fired}x, {total}s firing, now {alert.phase.value}")
        print("fired by severity: " + ", ".join(f"{k}={v}" for k, v in by_severity.items()))

    def handle(self, line: str) -> None:
        verb, _, rest = line.partition(" ")
        match verb:
            case "rule":
                self.add_rule(rest.strip())
            case "silence":
                self.add_silence(rest.split())
            case "inhibit":
                names = rest.split()
                if len(names) != 2 or not set(names) <= self.rules.keys():
                    raise RuleError("inhibit needs two known rules")
                self.inhibits.append((names[0], names[1]))
            case "sample":
                self.ingest(rest.split())
            case _:
                raise RuleError(f"unknown statement {verb!r}")


def main() -> None:
    monitor = Monitor()
    for number, line in enumerate(sys.stdin, 1):
        line = line.split("#")[0].strip()
        if not line:
            continue
        try:
            monitor.handle(line)
        except RuleError as error:
            print(f"line {number}: {error}")
        except ValueError:
            print(f"line {number}: not a number")
    monitor.summary()


if __name__ == "__main__":
    main()
