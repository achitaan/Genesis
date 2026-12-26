"""Firewall rule auditor.

The input is divided into sections:

    [networks]   NAME = CIDR|NAME, ...        address groups
    [services]   NAME = PROTO/PORT[-PORT], ... port groups
    [policy]     default allow|deny
    [rules]      ID allow|deny SERVICE from SOURCE to TARGET [log]
    [packets]    PROTO SOURCE_IP TARGET_IP:PORT [expect allow|deny]

SERVICE is a service name, a literal such as tcp/22, or "any".  SOURCE and
TARGET are network names, literal networks, or "any".  Rules are evaluated in
order and the first match wins.  After the last line the auditor prints a
summary, findings about the rules, and the verdict for every packet.
"""

import re
import sys
from collections import Counter
from collections.abc import Container, Iterable, Iterator
from dataclasses import dataclass, field
from enum import Enum, Flag, auto
from ipaddress import IPv4Address, IPv4Network, collapse_addresses

MAX_PORT = 65535
ANYWHERE = IPv4Network("0.0.0.0/0")
RULE_SHAPE = re.compile(
    r"(?P<id>\S+)\s+(?P<action>\S+)\s+(?P<service>\S+)"
    r"\s+from\s+(?P<source>\S+)\s+to\s+(?P<target>\S+)(?:\s+(?P<extra>.+))?"
)
SENSITIVE_PORTS = {22: "ssh", 3389: "rdp", 5432: "postgres", 6379: "redis"}


class AuditInputError(Exception):
    pass


class Action(Enum):
    ALLOW = "allow"
    DENY = "deny"

    @classmethod
    def parse(cls, text: str) -> "Action":
        try:
            return cls(text)
        except ValueError:
            raise AuditInputError(f"action must be allow or deny, not '{text}'") from None


class Protocol(Flag):
    TCP = auto()
    UDP = auto()
    ANY = TCP | UDP

    @classmethod
    def parse(cls, text: str) -> "Protocol":
        try:
            return cls[text.upper()]
        except KeyError:
            raise AuditInputError(f"unknown protocol '{text}'") from None


class Severity(Enum):
    HIGH = 1
    MEDIUM = 2
    LOW = 3


@dataclass(frozen=True, slots=True)
class PortSpan:
    protocol: Protocol
    low: int
    high: int

    def covers(self, other: "PortSpan") -> bool:
        return (
            other.protocol in self.protocol
            and self.low <= other.low
            and other.high <= self.high
        )

    def overlaps(self, other: "PortSpan") -> bool:
        return (
            bool(self.protocol & other.protocol)
            and self.low <= other.high
            and other.low <= self.high
        )


@dataclass(frozen=True, slots=True)
class Packet:
    line: int
    protocol: Protocol
    source: IPv4Address
    target: IPv4Address
    port: int
    expected: Action | None

    def __str__(self) -> str:
        name = (self.protocol.name or "?").lower()
        return f"{name} {self.source} -> {self.target}:{self.port}"


@dataclass(frozen=True, slots=True)
class Rule:
    ident: str
    action: Action
    ports: tuple[PortSpan, ...]
    sources: tuple[IPv4Network, ...]
    targets: tuple[IPv4Network, ...]
    log: bool

    def matches(self, packet: Packet) -> bool:
        wanted = PortSpan(packet.protocol, packet.port, packet.port)
        return (
            any(span.covers(wanted) for span in self.ports)
            and any(packet.source in network for network in self.sources)
            and any(packet.target in network for network in self.targets)
        )

    def covers(self, other: "Rule") -> bool:
        """Whether every packet matching the other rule also matches this one."""
        return (
            all(any(a.covers(b) for a in self.ports) for b in other.ports)
            and contains_all(self.sources, other.sources)
            and contains_all(self.targets, other.targets)
        )

    def overlaps(self, other: "Rule") -> bool:
        return (
            any(a.overlaps(b) for a in self.ports for b in other.ports)
            and any(a.overlaps(b) for a in self.sources for b in other.sources)
            and any(a.overlaps(b) for a in self.targets for b in other.targets)
        )


def contains_all(outer: Iterable[IPv4Network], inner: Iterable[IPv4Network]) -> bool:
    outer = tuple(outer)
    return all(any(net.subnet_of(big) for big in outer) for net in inner)


@dataclass(frozen=True, slots=True)
class Finding:
    severity: Severity
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.severity.name:<6} {self.rule}: {self.message}"


@dataclass
class Firewall:
    networks: dict[str, tuple[IPv4Network, ...]] = field(default_factory=dict)
    services: dict[str, tuple[PortSpan, ...]] = field(default_factory=dict)
    rules: list[Rule] = field(default_factory=list)
    default: Action = Action.DENY

    def resolve_network(self, text: str) -> tuple[IPv4Network, ...]:
        if text == "any":
            return (ANYWHERE,)
        if text in self.networks:
            return self.networks[text]
        if not text[0].isdigit():
            raise AuditInputError(f"unknown network '{text}'")
        try:
            return (IPv4Network(text),)
        except ValueError:
            raise AuditInputError(f"bad network '{text}'") from None

    def resolve_service(self, text: str) -> tuple[PortSpan, ...]:
        if text == "any":
            return (PortSpan(Protocol.ANY, 0, MAX_PORT),)
        if text in self.services:
            return self.services[text]
        if "/" not in text:
            raise AuditInputError(f"unknown service '{text}'")
        return (parse_span(text),)

    def decide(self, packet: Packet) -> tuple[Action, Rule | None]:
        for rule in self.rules:
            if rule.matches(packet):
                return rule.action, rule
        return self.default, None


def parse_span(text: str) -> PortSpan:
    protocol, _, ports = text.partition("/")
    if ports == "*":
        return PortSpan(Protocol.parse(protocol), 0, MAX_PORT)
    low, dash, high = ports.partition("-")
    first = parse_port(low)
    last = parse_port(high) if dash else first
    if last < first:
        raise AuditInputError(f"port range '{ports}' is reversed")
    return PortSpan(Protocol.parse(protocol), first, last)


def parse_port(text: str) -> int:
    if not text.isdecimal() or int(text) > MAX_PORT:
        raise AuditInputError(f"bad port '{text}'")
    return int(text)


class InputReader:
    """Dispatches lines to a parser for the current section."""

    def __init__(self) -> None:
        self.firewall = Firewall()
        self.packets: list[Packet] = []
        self.section: str | None = None
        self.parsers = {
            "networks": self.read_network,
            "services": self.read_service,
            "policy": self.read_policy,
            "rules": self.read_rule,
            "packets": self.read_packet,
        }

    def feed(self, number: int, line: str) -> None:
        if line.startswith("["):
            name = line.strip("[]")
            self.section = name if name in self.parsers else None
            if self.section is None:
                raise AuditInputError(f"unknown section {line}")
        elif self.section is None:
            raise AuditInputError("line is outside any known section")
        else:
            self.parsers[self.section](number, line)

    def read_network(self, _number: int, line: str) -> None:
        name, members = split_definition(line, self.firewall.networks)
        blocks = [net for item in members for net in self.firewall.resolve_network(item)]
        self.firewall.networks[name] = tuple(collapse_addresses(blocks))

    def read_service(self, _number: int, line: str) -> None:
        name, members = split_definition(line, self.firewall.services)
        spans = [span for item in members for span in self.firewall.resolve_service(item)]
        self.firewall.services[name] = tuple(spans)

    def read_policy(self, _number: int, line: str) -> None:
        match line.split():
            case ["default", action]:
                self.firewall.default = Action.parse(action)
            case _:
                raise AuditInputError("expected: default allow|deny")

    def read_rule(self, _number: int, line: str) -> None:
        parts = RULE_SHAPE.fullmatch(line)
        if parts is None:
            raise AuditInputError("expected: ID ACTION SERVICE from SOURCE to TARGET")
        if parts["extra"] not in (None, "log"):
            raise AuditInputError(f"unexpected '{parts['extra']}' after rule")
        if any(rule.ident == parts["id"] for rule in self.firewall.rules):
            raise AuditInputError(f"rule {parts['id']} already exists")
        self.firewall.rules.append(Rule(
            ident=parts["id"],
            action=Action.parse(parts["action"]),
            ports=self.firewall.resolve_service(parts["service"]),
            sources=self.firewall.resolve_network(parts["source"]),
            targets=self.firewall.resolve_network(parts["target"]),
            log=parts["extra"] == "log",
        ))

    def read_packet(self, number: int, line: str) -> None:
        match line.split():
            case [protocol, source, destination]:
                expected = None
            case [protocol, source, destination, "expect", action]:
                expected = Action.parse(action)
            case _:
                raise AuditInputError("expected: PROTO SOURCE TARGET:PORT [expect ACTION]")
        target, colon, port = destination.rpartition(":")
        if not colon:
            raise AuditInputError(f"missing port in '{destination}'")
        kind = Protocol.parse(protocol)
        if kind is Protocol.ANY:
            raise AuditInputError("a packet needs a single protocol")
        self.packets.append(Packet(
            number, kind, parse_address(source), parse_address(target),
            parse_port(port), expected,
        ))


def split_definition(line: str, known: Container[str]) -> tuple[str, list[str]]:
    name, equals, body = (part.strip() for part in line.partition("="))
    if not equals or not name.isidentifier():
        raise AuditInputError("expected: NAME = MEMBER, ...")
    if name == "any" or name in known:
        raise AuditInputError(f"'{name}' is already defined")
    members = [item.strip() for item in body.split(",")]
    if not all(members):
        raise AuditInputError(f"empty member in '{name}'")
    return name, members


def parse_address(text: str) -> IPv4Address:
    try:
        return IPv4Address(text)
    except ValueError:
        raise AuditInputError(f"bad address '{text}'") from None


def audit(firewall: Firewall) -> Iterator[Finding]:
    for position, rule in enumerate(firewall.rules):
        yield from check_order(rule, firewall.rules[:position])
        yield from check_redundant(rule, firewall.rules[position + 1:], firewall.default)
        yield from check_exposure(rule)


def check_order(rule: Rule, earlier: list[Rule]) -> Iterator[Finding]:
    """Look for earlier rules that hide this one completely or in part."""
    for other in earlier:
        if other.covers(rule):
            if other.action is rule.action:
                yield Finding(Severity.LOW, rule.ident, f"duplicate of {other.ident}")
            else:
                text = f"never applies, {other.ident} decides {other.action.value} first"
                yield Finding(Severity.HIGH, rule.ident, text)
            return
    for other in earlier:
        partly_hidden = other.overlaps(rule) and not rule.covers(other)
        if other.action is not rule.action and partly_hidden:
            text = f"partly hidden by {other.ident} ({other.action.value})"
            yield Finding(Severity.MEDIUM, rule.ident, text)


def check_redundant(rule: Rule, later: list[Rule], default: Action) -> Iterator[Finding]:
    """A rule matching the default is only useful as an exception to a later one."""
    if rule.action is not default or rule.log:
        return
    if not any(o.action is not rule.action and o.overlaps(rule) for o in later):
        yield Finding(Severity.LOW, rule.ident, "has no effect beyond the default policy")


def check_exposure(rule: Rule) -> Iterator[Finding]:
    if rule.action is not Action.ALLOW or ANYWHERE not in rule.sources:
        return
    if any(span.low == 0 and span.high == MAX_PORT for span in rule.ports):
        yield Finding(Severity.HIGH, rule.ident, "opens every port to the world")
        return
    exposed = [
        name
        for port, name in SENSITIVE_PORTS.items()
        if any(span.low <= port <= span.high for span in rule.ports)
    ]
    if exposed:
        yield Finding(Severity.HIGH, rule.ident, f"opens {', '.join(exposed)} to the world")
    if not rule.log:
        yield Finding(Severity.LOW, rule.ident, "world-open rule does not log")


def print_summary(firewall: Firewall) -> None:
    actions = Counter(rule.action for rule in firewall.rules)
    print("== summary ==")
    for name, blocks in firewall.networks.items():
        size = sum(block.num_addresses for block in blocks)
        print(f"network {name}: {', '.join(map(str, blocks))} ({size} addresses)")
    print(f"rules: {actions[Action.ALLOW]} allow, {actions[Action.DENY]} deny, "
          f"default {firewall.default.value}")


def print_findings(firewall: Firewall) -> None:
    print("== findings ==")
    findings = sorted(audit(firewall), key=lambda finding: finding.severity.value)
    for finding in findings:
        print(finding)
    if not findings:
        print("none")


def print_packets(firewall: Firewall, packets: list[Packet]) -> None:
    print("== packets ==")
    hits: Counter[str] = Counter()
    failures = 0
    for packet in packets:
        action, rule = firewall.decide(packet)
        origin = rule.ident if rule else "default"
        hits[origin] += 1
        suffix = " [logged]" if rule and rule.log else ""
        if packet.expected not in (None, action):
            failures += 1
            suffix += f" UNEXPECTED (line {packet.line} wants {packet.expected.value})"
        print(f"{packet}: {action.value} by {origin}{suffix}")
    print("== usage ==")
    for origin, count in hits.most_common():
        print(f"{origin}: {count}")
    unused = [rule.ident for rule in firewall.rules if rule.ident not in hits]
    print(f"unused: {', '.join(unused) or 'none'}")
    print(f"expectations failed: {failures}")


def main() -> None:
    reader = InputReader()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            reader.feed(number, line)
        except AuditInputError as error:
            print(f"line {number}: {error}")
    print_summary(reader.firewall)
    print_findings(reader.firewall)
    print_packets(reader.firewall, reader.packets)


if __name__ == "__main__":
    main()
