"""Authoritative DNS zone checker and resolver.

Zones are written in a subset of the RFC 1035 master file format:

    zone example.com
    $TTL 1h
    @     IN SOA ns1 admin 2024010101 1h 15m 1w 5m
    www   300 IN A 192.0.2.1
          IN AAAA 2001:db8::1        (a leading blank repeats the previous owner)
    end

Outside a zone block the commands are:

    query NAME TYPE     answer as a server holding all the zones would
    check [ZONE]        look for mistakes in one zone or in all of them
    dump ZONE           print the zone in canonical order
"""

import ipaddress
import re
import sys
from dataclasses import dataclass, field
from enum import Enum

MAX_CNAME_CHAIN = 8
DEFAULT_TTL = 3600
TTL_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
LABEL = re.compile(r"(?!-)[a-z0-9_-]{1,63}(?<!-)")


class ZoneError(Exception):
    """Bad zone data or a bad command."""


@dataclass(frozen=True)
class Name:
    """A fully qualified domain name, stored as lower-case labels."""

    labels: tuple[str, ...]

    @classmethod
    def parse(cls, text: str, origin: "Name | None" = None) -> "Name":
        if text == "@":
            if origin is None:
                raise ZoneError("'@' is only allowed inside a zone")
            return origin
        absolute = text.endswith(".") or origin is None
        labels = tuple(text.lower().removesuffix(".").split(".")) if text != "." else ()
        for position, label in enumerate(labels):
            if not LABEL.fullmatch(label) and not (label == "*" and position == 0):
                raise ZoneError(f"bad domain name '{text}'")
        name = cls(labels if absolute else labels + origin.labels)
        if len(str(name)) > 254:
            raise ZoneError(f"domain name '{text}' is too long")
        return name

    @property
    def parent(self) -> "Name":
        return Name(self.labels[1:])

    @property
    def is_wildcard(self) -> bool:
        return self.labels[:1] == ("*",)

    def is_within(self, other: "Name") -> bool:
        size = len(other.labels)
        return size == 0 or self.labels[-size:] == other.labels

    def child(self, label: str) -> "Name":
        return Name((label,) + self.labels)

    def sort_key(self) -> tuple[str, ...]:
        return self.labels[::-1]

    def __str__(self) -> str:
        return ".".join(self.labels) + "."


# --- record data -----------------------------------------------------------


@dataclass(frozen=True)
class Address:
    value: ipaddress.IPv4Address | ipaddress.IPv6Address

    def __str__(self) -> str:
        return str(self.value)


@dataclass(frozen=True)
class Target:
    """Data that is just another name: CNAME and NS."""

    host: Name

    def __str__(self) -> str:
        return str(self.host)


@dataclass(frozen=True)
class MailExchange:
    preference: int
    host: Name

    def __str__(self) -> str:
        return f"{self.preference} {self.host}"


@dataclass(frozen=True)
class Text:
    value: str

    def __str__(self) -> str:
        return f'"{self.value}"'


@dataclass(frozen=True)
class Authority:
    primary: Name
    contact: Name
    serial: int
    timers: tuple[int, ...]  # refresh, retry, expire, negative-answer TTL

    def __str__(self) -> str:
        return f"{self.primary} {self.contact} {self.serial} {' '.join(map(str, self.timers))}"


RecordData = Address | Target | MailExchange | Text | Authority


@dataclass(frozen=True)
class Record:
    owner: Name
    ttl: int
    type: str
    data: RecordData

    def __str__(self) -> str:
        return f"{self.owner} {self.ttl} {self.type} {self.data}"


def parse_ttl(text: str) -> int:
    match = re.fullmatch(r"(\d+)([smhdw]?)", text.lower())
    if match is None:
        raise ZoneError(f"bad time value '{text}'")
    return int(match[1]) * TTL_UNITS[match[2]]


def parse_number(text: str, what: str, maximum: int) -> int:
    if not text.isdecimal() or int(text) > maximum:
        raise ZoneError(f"bad {what} '{text}'")
    return int(text)


def _parse_address(kind, fields: list[str], origin: Name) -> Address:
    [text] = fields
    try:
        return Address(kind(text))
    except ipaddress.AddressValueError:
        raise ZoneError(f"bad address '{text}'") from None


def _parse_target(fields: list[str], origin: Name) -> Target:
    [host] = fields
    return Target(Name.parse(host, origin))


def _parse_mx(fields: list[str], origin: Name) -> MailExchange:
    preference, host = fields
    return MailExchange(parse_number(preference, "preference", 65535), Name.parse(host, origin))


def _parse_text(fields: list[str], origin: Name) -> Text:
    return Text("".join(field.strip('"') for field in fields))


def _parse_soa(fields: list[str], origin: Name) -> Authority:
    primary, contact, serial, refresh, retry, expire, negative = fields
    return Authority(
        Name.parse(primary, origin),
        Name.parse(contact, origin),
        parse_number(serial, "serial number", 2**32 - 1),
        tuple(parse_ttl(timer) for timer in (refresh, retry, expire, negative)),
    )


# Record type -> (number of data fields or None for "one or more", parser)
RECORD_TYPES = {
    "A": (1, lambda fields, origin: _parse_address(ipaddress.IPv4Address, fields, origin)),
    "AAAA": (1, lambda fields, origin: _parse_address(ipaddress.IPv6Address, fields, origin)),
    "CNAME": (1, _parse_target),
    "NS": (1, _parse_target),
    "MX": (2, _parse_mx),
    "TXT": (None, _parse_text),
    "SOA": (7, _parse_soa),
}


# --- zones -----------------------------------------------------------------


class Zone:
    def __init__(self, origin: Name) -> None:
        self.origin = origin
        self.nodes: dict[Name, dict[str, list[Record]]] = {}
        self.existing = {origin}  # includes empty names that only have children

    def add(self, record: Record) -> None:
        if not record.owner.is_within(self.origin):
            raise ZoneError(f"{record.owner} is outside zone {self.origin}")
        node = self.nodes.get(record.owner, {})
        if record.type == "CNAME" and node or "CNAME" in node:
            raise ZoneError(f"{record.owner} cannot have a CNAME and other records")
        if record.type == "SOA" and (record.owner != self.origin or "SOA" in node):
            raise ZoneError("a zone has exactly one SOA, at its top")
        if any(other.data == record.data for other in node.get(record.type, [])):
            raise ZoneError(f"duplicate record {record}")
        self.nodes.setdefault(record.owner, node).setdefault(record.type, []).append(record)
        name = record.owner
        while name not in self.existing:
            self.existing.add(name)
            name = name.parent

    def get(self, name: Name, type_: str) -> list[Record]:
        return self.nodes.get(name, {}).get(type_, [])

    def records(self) -> list[Record]:
        order = list(RECORD_TYPES)
        order.sort(key=lambda type_: type_ != "SOA")
        return [
            record
            for name in sorted(self.nodes, key=Name.sort_key)
            for type_ in order
            for record in self.get(name, type_)
        ]

    def delegation(self, name: Name) -> list[Record]:
        """NS records of the highest zone cut at or above a name, if any."""
        depth = len(self.origin.labels)
        for size in range(depth + 1, len(name.labels) + 1):
            servers = self.get(Name(name.labels[-size:]), "NS")
            if servers:
                return servers
        return []

    def wildcard_for(self, name: Name) -> Name | None:
        """The wildcard that covers a name that does not exist in the zone."""
        encloser = name.parent
        while encloser not in self.existing:
            encloser = encloser.parent
        wildcard = encloser.child("*")
        return wildcard if wildcard in self.nodes else None


class ZoneParser:
    """Turns the lines of one zone block into records."""

    def __init__(self, origin: Name) -> None:
        self.zone = Zone(origin)
        self.origin = origin
        self.default_ttl = DEFAULT_TTL
        self.owner: Name | None = None

    def feed(self, line: str) -> None:
        fields = re.findall(r'"[^"]*"|\S+', line)
        if fields[0] == "$ORIGIN" and len(fields) == 2:
            self.origin = Name.parse(fields[1], self.origin)
        elif fields[0] == "$TTL" and len(fields) == 2:
            self.default_ttl = parse_ttl(fields[1])
        elif fields[0].startswith("$"):
            raise ZoneError(f"bad directive '{fields[0]}'")
        else:
            if not line[0].isspace():
                self.owner = Name.parse(fields.pop(0), self.origin)
            self._feed_record(fields)

    def _feed_record(self, fields: list[str]) -> None:
        if self.owner is None:
            raise ZoneError("the first record needs an owner name")
        ttl = self.default_ttl
        while fields and fields[0].upper() not in RECORD_TYPES:
            word = fields.pop(0)
            if word.upper() == "IN":
                continue
            if not word[0].isdigit():
                raise ZoneError(f"unsupported record type '{word}'")
            ttl = parse_ttl(word)
        if not fields:
            raise ZoneError("record has no type")
        type_, *data = fields
        type_ = type_.upper()
        count, parser = RECORD_TYPES[type_]
        if len(data) != count if count is not None else not data:
            raise ZoneError(f"wrong number of fields for {type_}")
        self.zone.add(Record(self.owner, ttl, type_, parser(data, self.origin)))


# --- resolving -------------------------------------------------------------


class Status(Enum):
    OK = "NOERROR"
    NO_NAME = "NXDOMAIN"
    REFUSED = "REFUSED"
    FAILED = "SERVFAIL"


@dataclass
class Answer:
    status: Status = Status.OK
    answer: list[Record] = field(default_factory=list)
    authority: list[Record] = field(default_factory=list)
    additional: list[Record] = field(default_factory=list)

    def lines(self) -> list[str]:
        sections = (("answer", self.answer), ("authority", self.authority),
                    ("additional", self.additional))
        return [f"  {title}: {record}" for title, records in sections for record in records]


class Server:
    """Answers questions from a collection of zones."""

    def __init__(self) -> None:
        self.zones: dict[Name, Zone] = {}

    def zone_for(self, name: Name) -> Zone | None:
        candidates = [zone for origin, zone in self.zones.items() if name.is_within(origin)]
        return max(candidates, key=lambda zone: len(zone.origin.labels), default=None)

    def resolve(self, name: Name, type_: str) -> Answer:
        result = Answer()
        visited = set()
        while True:
            zone = self.zone_for(name)
            if zone is None:
                if not result.answer:
                    result.status = Status.REFUSED
                break  # a CNAME that leaves our zones is the client's to follow
            if name in visited or len(visited) == MAX_CNAME_CHAIN:
                return Answer(Status.FAILED)
            visited.add(name)
            alias = self._answer_from(zone, name, type_, result)
            if alias is None:
                break
            name = alias
        self._add_glue(result)
        return result

    def _answer_from(self, zone: Zone, name: Name, type_: str, result: Answer) -> Name | None:
        """Add one zone's knowledge to the result; return a CNAME target to follow."""
        referral = zone.delegation(name)
        if referral:
            result.authority += referral
            return None
        source = name
        if name not in zone.existing:
            wildcard = zone.wildcard_for(name)
            if wildcard is None:
                result.status = Status.NO_NAME
                result.authority += zone.get(zone.origin, "SOA")
                return None
            source = wildcard
        aliases = zone.get(source, "CNAME")
        found = aliases or zone.get(source, type_)
        result.answer += [Record(name, r.ttl, r.type, r.data) for r in found]
        if not found:
            result.authority += zone.get(zone.origin, "SOA")
        if aliases and type_ != "CNAME":
            return aliases[0].data.host
        return None

    def _add_glue(self, result: Answer) -> None:
        for record in result.answer + result.authority:
            if record.type not in ("NS", "MX"):
                continue
            zone = self.zone_for(record.data.host)
            if zone is None:
                continue
            for type_ in ("A", "AAAA"):
                for glue in zone.get(record.data.host, type_):
                    if glue not in result.additional:
                        result.additional.append(glue)


class Checker:
    """Finds configuration mistakes that are legal syntax but bad practice."""

    def __init__(self, server: Server, zone: Zone) -> None:
        self.server = server
        self.zone = zone

    def problems(self) -> list[str]:
        return [*self._check_apex(), *self._check_targets(), *self._check_ttls(),
                *self._check_unreachable()]

    def _check_apex(self):
        if not self.zone.get(self.zone.origin, "SOA"):
            yield "no SOA record"
        servers = self.zone.get(self.zone.origin, "NS")
        if len(servers) < 2:
            yield f"only {len(servers)} name server(s) at the top of the zone"

    def _check_targets(self):
        for record in self.zone.records():
            if record.type not in ("NS", "MX", "CNAME"):
                continue
            host = record.data.host
            zone = self.server.zone_for(host)
            if zone is None:
                continue
            label = f"{record.owner} {record.type}"
            if record.type != "CNAME" and zone.get(host, "CNAME"):
                yield f"{label} points to the alias {host}"
            elif record.type == "CNAME":
                status = self.server.resolve(record.owner, "A").status
                if status is not Status.OK:
                    yield f"{label} to {host} ends in {status.value}"
            elif not zone.get(host, "A") and not zone.get(host, "AAAA"):
                yield f"{label} host {host} has no address"

    def _check_ttls(self):
        for types in self.zone.nodes.values():
            for type_, records in types.items():
                if len({record.ttl for record in records}) > 1:
                    yield f"{records[0].owner} {type_} records have different TTLs"

    def _check_unreachable(self):
        for record in self.zone.records():
            cut = self.zone.delegation(record.owner)
            if not cut or record.type == "NS" and record.owner == cut[0].owner:
                continue
            is_glue = record.type in ("A", "AAAA") and any(
                server.data.host == record.owner for server in cut)
            if not is_glue:
                yield f"{record.owner} {record.type} is hidden by the delegation of {cut[0].owner}"


class Console:
    """Reads zone blocks and commands, printing results."""

    def __init__(self) -> None:
        self.server = Server()
        self.parser: ZoneParser | None = None

    def handle(self, line: str) -> None:
        if self.parser is None:
            self.command(line.split())
        elif line.strip() == "end":
            zone, self.parser = self.parser.zone, None
            self.server.zones[zone.origin] = zone
            print(f"loaded {zone.origin} with {len(zone.records())} records")
        else:
            self.parser.feed(line)

    def command(self, words: list[str]) -> None:
        match words:
            case ["zone", name]:
                origin = Name.parse(name)
                if origin in self.server.zones:
                    raise ZoneError(f"zone {origin} is already loaded")
                self.parser = ZoneParser(origin)
            case ["query", name, type_]:
                self.query(Name.parse(name), type_.upper())
            case ["check"]:
                for zone in self.server.zones.values():
                    self.check(zone)
            case ["check", name]:
                self.check(self.find_zone(name))
            case ["dump", name]:
                for record in self.find_zone(name).records():
                    print(f"  {record}")
            case _:
                raise ZoneError(f"bad command '{' '.join(words)}'")

    def query(self, name: Name, type_: str) -> None:
        if type_ not in RECORD_TYPES:
            raise ZoneError(f"unsupported record type '{type_}'")
        result = self.server.resolve(name, type_)
        print(f"{name} {type_}: {result.status.value}")
        for line in result.lines():
            print(line)

    def check(self, zone: Zone) -> None:
        problems = Checker(self.server, zone).problems()
        print(f"check {zone.origin} {len(problems)} problem(s)")
        for problem in problems:
            print(f"  {problem}")

    def find_zone(self, name: str) -> Zone:
        origin = Name.parse(name)
        if origin not in self.server.zones:
            raise ZoneError(f"zone {origin} is not loaded")
        return self.server.zones[origin]


def strip_comment(line: str) -> str:
    """Remove a ';' comment, respecting quoted strings."""
    return re.match(r'(?:[^";]|"[^"]*"|")*', line)[0].rstrip()


def main() -> None:
    console = Console()
    for number, raw in enumerate(sys.stdin, start=1):
        line = strip_comment(raw.rstrip("\n"))
        if not line:
            continue
        try:
            console.handle(line)
        except ZoneError as error:
            print(f"line {number}: {error}")
    if console.parser is not None:
        print(f"zone {console.parser.zone.origin} was never closed with 'end'")


if __name__ == "__main__":
    main()
