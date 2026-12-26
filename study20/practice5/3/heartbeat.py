"""Service monitoring: evaluate metric samples against alert rules.

  service NAME [depends=OTHER,...]
  rule NAME SERVICE METRIC above|below LIMIT [for=SAMPLES]
  rule NAME SERVICE METRIC silent SECONDS
  rule NAME SERVICE METRIC jump PERCENT
  sample TIME SERVICE METRIC VALUE
  tick TIME                       let time pass without a sample
  ack RULE WHO
  maintenance SERVICE FROM UNTIL
  status
  summary
"""

from __future__ import annotations

import math
import sys
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from typing import Protocol


class ConfigError(Exception):
    pass


class Notifier(Protocol):
    def raised(self, time: int, alert: Alert) -> None: ...

    def cleared(self, time: int, alert: Alert) -> None: ...

    def muted(self, time: int, alert: Alert, why: str) -> None: ...


class Printer:
    def raised(self, time, alert):
        print(f"[{stamp(time)}] ALERT {alert.rule.name}: {alert.detail}")

    def cleared(self, time, alert):
        print(f"[{stamp(time)}] ok    {alert.rule.name} after {time - alert.since}s")

    def muted(self, time, alert, why):
        print(f"[{stamp(time)}] muted {alert.rule.name} ({why})")


@dataclass
class Service:
    name: str
    depends: tuple[str, ...] = ()
    windows: list[tuple[int, int]] = field(default_factory=list)

    def in_maintenance(self, time: int) -> bool:
        return any(start <= time < end for start, end in self.windows)


@dataclass
class Alert:
    rule: Rule
    since: int
    detail: str
    acked_by: str | None = None


class Rule(ABC):
    def __init__(self, name: str, service: str, metric: str) -> None:
        self.name = name
        self.service = service
        self.metric = metric
        self.fired = 0

    def on_sample(self, time: int, value: float) -> str | bool | None:
        """Return a detail string to raise, False to clear, None for no change."""
        return None

    def on_time(self, time: int) -> str | None:
        return None

    @abstractmethod
    def describe(self) -> str: ...


class Threshold(Rule):
    def __init__(self, name, service, metric, direction, limit, needed=1):
        super().__init__(name, service, metric)
        self.direction = direction
        self.limit = limit
        self.needed = needed
        self.streak = 0

    def breaches(self, value):
        return value > self.limit if self.direction == "above" else value < self.limit

    def on_sample(self, time, value):
        if not self.breaches(value):
            self.streak = 0
            return False
        self.streak += 1
        if self.streak >= self.needed:
            return f"{self.metric} {value:g} is {self.direction} {self.limit:g}"
        return None

    def describe(self):
        return f"{self.metric} {self.direction} {self.limit:g} x{self.needed}"


class Silence(Rule):
    def __init__(self, name, service, metric, seconds):
        super().__init__(name, service, metric)
        self.seconds = seconds
        self.last: int | None = None

    def on_sample(self, time, value):
        self.last = time
        return False

    def on_time(self, time):
        if self.last is not None and time - self.last > self.seconds:
            return f"no {self.metric} for {time - self.last}s"
        return None

    def describe(self):
        return f"{self.metric} silent {self.seconds}s"


class Jump(Rule):
    """Fires when a value rises far above the average of recent samples."""

    def __init__(self, name, service, metric, percent):
        super().__init__(name, service, metric)
        self.percent = percent
        self.recent: deque[float] = deque(maxlen=4)

    def on_sample(self, time, value):
        outcome = None
        if len(self.recent) >= 3:
            mean = math.fsum(self.recent) / len(self.recent)
            if mean > 0 and value > mean * (1 + self.percent / 100):
                outcome = f"{self.metric} jumped to {value:g} from about {mean:.1f}"
            else:
                outcome = False
        if not isinstance(outcome, str):
            self.recent.append(value)
        return outcome

    def describe(self):
        return f"{self.metric} jump {self.percent:g}%"


class Monitor:
    def __init__(self, notifier: Notifier) -> None:
        self.notifier = notifier
        self.services: dict[str, Service] = {}
        self.rules: dict[str, Rule] = {}
        self.active: dict[str, Alert] = {}
        self.now = 0

    def service(self, name: str) -> Service:
        try:
            return self.services[name]
        except KeyError:
            raise ConfigError(f"unknown service {name}") from None

    def broken_dependency(self, name: str) -> str | None:
        stack = list(self.services[name].depends)
        while stack:
            current = stack.pop(0)
            if any(a.rule.service == current for a in self.active.values()):
                return current
            stack.extend(self.services[current].depends)
        return None

    def apply(self, rule: Rule, outcome: str | bool | None) -> None:
        if outcome is None:
            return
        current = self.active.get(rule.name)
        if outcome is False:
            if current:
                del self.active[rule.name]
                self.notifier.cleared(self.now, current)
            return
        if current:
            current.detail = outcome
            return
        alert = Alert(rule, self.now, outcome)
        if self.services[rule.service].in_maintenance(self.now):
            self.notifier.muted(self.now, alert, "maintenance")
            return
        if cause := self.broken_dependency(rule.service):
            self.notifier.muted(self.now, alert, f"{cause} is already failing")
            return
        rule.fired += 1
        self.active[rule.name] = alert
        self.notifier.raised(self.now, alert)

    def advance(self, time: int) -> None:
        if time < self.now:
            raise ConfigError(f"time {stamp(time)} is earlier than {stamp(self.now)}")
        self.now = time
        for rule in self.rules.values():
            self.apply(rule, rule.on_time(time))

    def sample(self, time: int, service: str, metric: str, value: float) -> None:
        self.service(service)
        watching = [r for r in self.rules.values() if (r.service, r.metric) == (service, metric)]
        if not watching:
            raise ConfigError(f"nothing watches {service}.{metric}")
        if time < self.now:
            raise ConfigError("sample is out of order")
        # Feed the sample first so a fresh heartbeat is not reported as silence.
        self.now = time
        outcomes = [(rule, rule.on_sample(time, value)) for rule in watching]
        for rule, outcome in outcomes:
            self.apply(rule, outcome)
        self.advance(time)


def stamp(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    return f"{hours:02}:{rest // 60:02}:{rest % 60:02}"


def clock(text: str) -> int:
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(p.isdecimal() for p in parts):
        raise ConfigError(f"bad time '{text}'")
    hours, minutes, seconds = (*map(int, parts), 0)[:3]
    if hours > 23 or minutes > 59 or seconds > 59:
        raise ConfigError(f"bad time '{text}'")
    return hours * 3600 + minutes * 60 + seconds


def real(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ConfigError(f"'{text}' is not a number") from None
    if not math.isfinite(value):
        raise ConfigError(f"'{text}' is not a finite number")
    return value


def whole(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise ConfigError(f"'{text}' is not a positive whole number")
    return int(text)


def build_rule(name: str, service: str, metric: str, kind: str, args: list[str]) -> Rule:
    match kind, args:
        case ("above" | "below"), [limit]:
            return Threshold(name, service, metric, kind, real(limit))
        case ("above" | "below"), [limit, option] if option.startswith("for="):
            return Threshold(name, service, metric, kind, real(limit), whole(option[4:]))
        case "silent", [seconds]:
            return Silence(name, service, metric, whole(seconds))
        case "jump", [percent]:
            return Jump(name, service, metric, real(percent))
    raise ConfigError(f"unknown or malformed '{kind}' rule")


def show_status(monitor: Monitor) -> None:
    print(f"status at {stamp(monitor.now)}: {len(monitor.active)} active")
    for name, alert in sorted(monitor.active.items()):
        owner = f", acked by {alert.acked_by}" if alert.acked_by else ""
        print(f"  {name} [{alert.rule.service}] since {stamp(alert.since)}{owner}: {alert.detail}")


def show_summary(monitor: Monitor) -> None:
    print("summary")
    for service in monitor.services.values():
        rules = [r for r in monitor.rules.values() if r.service == service.name]
        down = any(r.name in monitor.active for r in rules)
        print(f"  {service.name:<8} {'FAILING' if down else 'healthy'}")
        for rule in rules:
            print(f"    {rule.name:<14} {rule.describe():<28} fired {rule.fired}")


def handle(monitor: Monitor, command: str, args: list[str]) -> None:
    match command, args:
        case "service", [name, *rest] if len(rest) <= 1:
            if name in monitor.services:
                raise ConfigError(f"service {name} already defined")
            depends: tuple[str, ...] = ()
            if rest:
                if not rest[0].startswith("depends="):
                    raise ConfigError(f"unknown option {rest[0]}")
                depends = tuple(rest[0][8:].split(","))
                for other in depends:
                    monitor.service(other)
            monitor.services[name] = Service(name, depends)
        case "rule", [name, service, metric, kind, *rest]:
            if name in monitor.rules:
                raise ConfigError(f"rule {name} already defined")
            monitor.service(service)
            monitor.rules[name] = build_rule(name, service, metric, kind, rest)
        case "sample", [time, service, metric, value]:
            monitor.sample(clock(time), service, metric, real(value))
        case "tick", [time]:
            monitor.advance(clock(time))
        case "ack", [rule, who]:
            if rule not in monitor.active:
                raise ConfigError(f"{rule} is not alerting")
            monitor.active[rule].acked_by = who
            print(f"{who} acknowledged {rule}")
        case "maintenance", [service, start, end]:
            window = clock(start), clock(end)
            if window[0] >= window[1]:
                raise ConfigError("maintenance must end after it starts")
            monitor.service(service).windows.append(window)
        case "status", []:
            show_status(monitor)
        case "summary", []:
            show_summary(monitor)
        case _:
            raise ConfigError(f"cannot parse '{command}' with {len(args)} argument(s)")


def main() -> None:
    monitor = Monitor(Printer())
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            handle(monitor, words[0], words[1:])
        except ConfigError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
