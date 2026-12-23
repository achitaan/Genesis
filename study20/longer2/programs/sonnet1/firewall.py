#!/usr/bin/env python3
"""A stateful firewall with address translation, driven from stdin.

The module is split into operand parsing, the configuration (interfaces,
groups, rules, translation), the connection table, the packet pipeline and
the command handlers.

Every command is checked in the order the error messages take priority:
syntax first, then names, then everything that depends on the current state.
"""
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass

ACTIONS = ("accept", "drop", "reject")
PROTOCOLS = ("tcp", "udp", "icmp")
PORT_PROTOCOLS = ("tcp", "udp")
FLAGS = ("syn", "fin", "rst")
RULE_KEYS = ("in", "out", "src", "dst", "proto", "dport")
IDLE_LIMIT = {"tcp": 300, "udp": 30, "icmp": 10}
NAT_PORTS = range(40000, 65536)
LOCAL = "local"

NUMBER = r"(?:0|[1-9][0-9]*)"
NUMBER_RE = re.compile(NUMBER)
IP_RE = re.compile(rf"({NUMBER})\.({NUMBER})\.({NUMBER})\.({NUMBER})")
NAME_RE = re.compile(r"[a-z][a-z0-9_-]*")


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


# --------------------------------------------------------------------------
# Operand parsing
# --------------------------------------------------------------------------

def require(condition):
    if not condition:
        raise CommandError("bad syntax")


def parse_number(text):
    require(NUMBER_RE.fullmatch(text))
    return int(text)


def parse_port(text):
    port = parse_number(text)
    require(1 <= port <= 65535)
    return port


def parse_ip(text):
    match = IP_RE.fullmatch(text)
    require(match)
    value = 0
    for part in match.groups():
        require(len(part) <= 3 and int(part) <= 255)
        value = value << 8 | int(part)
    return value


def format_ip(ip):
    return ".".join(str(ip >> shift & 255) for shift in (24, 16, 8, 0))


def parse_name(text):
    require(NAME_RE.fullmatch(text))
    return text


def parse_choice(text, choices):
    require(text in choices)
    return text


@dataclass(frozen=True)
class Network:
    base: int
    length: int

    def __contains__(self, ip):
        return (ip ^ self.base) >> (32 - self.length) == 0


def parse_prefixed(text):
    """Parse "IP/LEN" into (address, network); host bits may be set."""
    address, separator, length_text = text.partition("/")
    require(separator)
    ip, length = parse_ip(address), parse_number(length_text)
    require(length <= 32)
    mask = (0xFFFFFFFF << (32 - length)) & 0xFFFFFFFF
    return ip, Network(ip & mask, length)


def parse_net(text):
    if "/" not in text:
        return Network(parse_ip(text), 32)
    ip, network = parse_prefixed(text)
    require(ip == network.base)
    return network


def parse_list(text):
    """A comma list as a tuple of Networks and group names."""
    return tuple(parse_net(item) if item[:1].isdigit() else parse_name(item)
                 for item in text.split(","))


@dataclass(frozen=True)
class Endpoint:
    ip: int
    port: int = None     # None for icmp

    def __str__(self):
        ip = format_ip(self.ip)
        return ip if self.port is None else f"{ip}:{self.port}"


def parse_endpoint(text, with_port):
    if not with_port:
        return Endpoint(parse_ip(text))
    ip, separator, port = text.partition(":")
    require(separator)
    return Endpoint(parse_ip(ip), parse_port(port))


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class AddressMatch:
    networks: frozenset
    negated: bool

    def matches(self, ip):
        return any(ip in net for net in self.networks) != self.negated


@dataclass
class Rule:
    action: str
    text: str                    # the keys as typed, in canonical order
    in_iface: str = None
    out_iface: str = None
    src: AddressMatch = None
    dst: AddressMatch = None
    proto: str = None
    dports: range = None
    hits: int = 0

    def matches(self, packet):
        return (
            (self.in_iface is None or self.in_iface == packet.iface)
            and (self.out_iface is None or self.out_iface == packet.out)
            and (self.src is None or self.src.matches(packet.src.ip))
            and (self.dst is None or self.dst.matches(packet.dst.ip))
            and (self.proto is None or self.proto == packet.proto)
            and (self.dports is None or packet.dst.port in self.dports))


@dataclass(frozen=True)
class RuleSpec:
    """A syntactically valid rule whose names are not yet resolved."""
    action: str
    values: dict         # key -> parsed value, in the order typed
    text: str


def parse_rule(words):
    require(words)
    action = parse_choice(words[0], ACTIONS)
    values, typed = {}, {}
    for word in words[1:]:
        key, separator, value = word.partition("=")
        require(separator and key in RULE_KEYS and key not in values)
        typed[key] = word
        if key in ("in", "out"):
            values[key] = parse_name(value)
        elif key in ("src", "dst"):
            negated = value.startswith("!")
            values[key] = (negated, parse_list(value[negated:]))
        elif key == "proto":
            values[key] = parse_choice(value, PROTOCOLS)
        else:
            low, separator, high = value.partition("-")
            low = parse_port(low)
            high = parse_port(high) if separator else low
            require(low <= high)
            values[key] = range(low, high + 1)
    require("dport" not in values or values.get("proto") in PORT_PROTOCOLS)
    return RuleSpec(action, values,
                    " ".join(typed[k] for k in RULE_KEYS if k in typed))


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Interface:
    name: str
    address: int
    network: Network


class Config:
    def __init__(self):
        self.interfaces = {}
        self.groups = {}            # name -> frozenset of Networks
        self.default = None         # name of the default interface
        self.rules = []
        self.policy = "drop"
        self.policy_hits = 0
        self.masquerade = set()
        self.forwards = {}          # (iface, proto, port) -> Endpoint

    def interface(self, name):
        if name not in self.interfaces:
            raise CommandError(f"unknown name {name}")
        return self.interfaces[name]

    def check_new_name(self, name):
        if name in self.interfaces or name in self.groups:
            raise CommandError(f"duplicate name {name}")

    def resolve_list(self, items):
        """Expand group names; the set keeps nested groups small."""
        networks = set()
        for item in items:
            if isinstance(item, Network):
                networks.add(item)
            elif item in self.groups:
                networks |= self.groups[item]
            else:
                raise CommandError(f"unknown name {item}")
        return frozenset(networks)

    def build_rule(self, spec):
        rule = Rule(spec.action, spec.text)
        for key, value in spec.values.items():     # typed order, for errors
            if key == "in":
                rule.in_iface = self.interface(value).name
            elif key == "out":
                rule.out_iface = (value if value == LOCAL
                                  else self.interface(value).name)
            elif key in ("src", "dst"):
                negated, items = value
                setattr(rule, key,
                        AddressMatch(self.resolve_list(items), negated))
            elif key == "proto":
                rule.proto = value
            else:
                rule.dports = value
        return rule

    def route(self, ip):
        """Name of the interface leading to ip, or None."""
        containing = [i for i in self.interfaces.values() if ip in i.network]
        if containing:
            return max(containing, key=lambda i: i.network.length).name
        return self.default

    def is_own_address(self, ip):
        return any(i.address == ip for i in self.interfaces.values())


# --------------------------------------------------------------------------
# Connection tracking
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Flow:
    """One direction of a connection."""
    proto: str
    src: Endpoint
    dst: Endpoint


@dataclass
class Connection:
    id: int
    original: Flow
    reply: Flow
    last_seen: int

    @property
    def proto(self):
        return self.original.proto


class ConnectionTable:
    def __init__(self):
        self.connections = {}       # id -> Connection, in id order
        self.by_flow = {}           # Flow -> set of ids using it
        # Per protocol, least recently used first; time never goes back.
        self.idle_order = {proto: OrderedDict() for proto in PROTOCOLS}
        self.next_id = 1

    def expire(self, now):
        for proto, queue in self.idle_order.items():
            while queue:
                conn = self.connections[next(iter(queue))]
                if now - conn.last_seen < IDLE_LIMIT[proto]:
                    break
                self.remove(conn)

    def uses(self, flow):
        return flow in self.by_flow

    def find(self, flow):
        """The lowest numbered connection with the flow in either direction."""
        ids = self.by_flow.get(flow)
        return self.connections[min(ids)] if ids else None

    def touch(self, conn, now):
        conn.last_seen = now
        self.idle_order[conn.proto].move_to_end(conn.id)

    def add(self, original, reply, now):
        conn = Connection(self.next_id, original, reply, now)
        self.next_id += 1
        self.connections[conn.id] = conn
        for flow in (original, reply):
            self.by_flow.setdefault(flow, set()).add(conn.id)
        self.idle_order[conn.proto][conn.id] = None
        return conn

    def remove(self, conn):
        del self.connections[conn.id]
        del self.idle_order[conn.proto][conn.id]
        for flow in {conn.original, conn.reply}:
            ids = self.by_flow[flow]
            ids.discard(conn.id)
            if not ids:
                del self.by_flow[flow]


# --------------------------------------------------------------------------
# Packet processing
# --------------------------------------------------------------------------

@dataclass
class Packet:
    time: int
    iface: str
    proto: str
    src: Endpoint
    dst: Endpoint
    flag: str = None
    out: str = None          # decided during processing


class Firewall:
    def __init__(self):
        self.config = Config()
        self.table = ConnectionTable()
        self.now = 0             # time of the latest valid packet

    def process(self, packet):
        """Handle a valid packet and return its verdict line (without time)."""
        self.now = packet.time
        self.table.expire(packet.time)
        if self.config.route(packet.src.ip) != packet.iface:
            return "drop spoof"
        arrived = Flow(packet.proto, packet.src, packet.dst)
        conn = self.table.find(arrived)
        if conn:
            return self._continue(conn, arrived, packet)
        if packet.proto == "tcp" and packet.flag != "syn":
            return "drop invalid"
        return self._open(arrived, packet)

    def _continue(self, conn, arrived, packet):
        other = conn.reply if arrived == conn.original else conn.original
        self.table.touch(conn, packet.time)
        if packet.flag in ("fin", "rst"):
            self.table.remove(conn)
        return f"accept conn={conn.id} {other.dst} -> {other.src}"

    def _open(self, arrived, packet):
        config = self.config
        if packet.dst.ip == config.interfaces[packet.iface].address:
            packet.dst = config.forwards.get(
                (packet.iface, packet.proto, packet.dst.port), packet.dst)

        if config.is_own_address(packet.dst.ip):
            packet.out = LOCAL
        else:
            packet.out = config.route(packet.dst.ip)
        if packet.out is None:
            return "drop no-route"
        if packet.out == packet.iface:
            return "drop hairpin"

        action, reason = self._decide(packet)
        if action != "accept":
            return f"{action} ({reason})"

        if packet.out in config.masquerade:
            address = config.interfaces[packet.out].address
            packet.src = Endpoint(address, packet.src.port)
        reply = self._free_reply(packet)
        if reply is None:
            return "drop no-port"
        conn = self.table.add(arrived, reply, packet.time)
        return (f"accept new conn={conn.id} {packet.src} -> {packet.dst} "
                f"via {packet.out} ({reason})")

    def _decide(self, packet):
        for number, rule in enumerate(self.config.rules, 1):
            if rule.matches(packet):
                rule.hits += 1
                return rule.action, f"rule {number}"
        self.config.policy_hits += 1
        return self.config.policy, "policy"

    def _free_reply(self, packet):
        """An unused reply flow, moving the source port if necessary."""
        reply = Flow(packet.proto, packet.dst, packet.src)
        if not self.table.uses(reply):
            return reply
        if packet.proto == "icmp":
            return None
        for port in NAT_PORTS:
            packet.src = Endpoint(packet.src.ip, port)
            reply = Flow(packet.proto, packet.dst, packet.src)
            if not self.table.uses(reply):
                return reply
        return None


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_iface(fw, args):
    require(len(args) == 2 or (len(args) == 3 and args[2] == "default"))
    name = parse_name(args[0])
    require(name != LOCAL)
    address, network = parse_prefixed(args[1])
    config, is_default = fw.config, len(args) == 3
    config.check_new_name(name)
    if any(i.network == network for i in config.interfaces.values()):
        raise CommandError("duplicate network")
    if is_default and config.default:
        raise CommandError("duplicate default")
    config.interfaces[name] = Interface(name, address, network)
    if is_default:
        config.default = name


def cmd_group(fw, args):
    require(len(args) == 2)
    name = parse_name(args[0])
    require(name != LOCAL)
    items = parse_list(args[1])
    networks = fw.config.resolve_list(items)
    fw.config.check_new_name(name)
    fw.config.groups[name] = networks


def cmd_policy(fw, args):
    require(len(args) == 1)
    fw.config.policy = parse_choice(args[0], ACTIONS)


def cmd_rule(fw, args):
    spec = parse_rule(args)
    fw.config.rules.append(fw.config.build_rule(spec))


def cmd_insert(fw, args):
    require(args)
    index = parse_number(args[0])
    rule = fw.config.build_rule(parse_rule(args[1:]))
    if not 1 <= index <= len(fw.config.rules) + 1:
        raise CommandError("bad index")
    fw.config.rules.insert(index - 1, rule)


def cmd_delete(fw, args):
    require(len(args) == 1)
    index = parse_number(args[0])
    if not 1 <= index <= len(fw.config.rules):
        raise CommandError("bad index")
    del fw.config.rules[index - 1]


def cmd_masquerade(fw, args):
    require(len(args) == 1)
    fw.config.masquerade.add(fw.config.interface(parse_name(args[0])).name)


def cmd_forward(fw, args):
    require(len(args) == 4)
    name = parse_name(args[0])
    proto = parse_choice(args[1], PORT_PROTOCOLS)
    port = parse_port(args[2])
    target = parse_endpoint(args[3], with_port=True)
    key = (fw.config.interface(name).name, proto, port)
    if key in fw.config.forwards:
        raise CommandError("duplicate forward")
    fw.config.forwards[key] = target


def cmd_packet(fw, args):
    require(len(args) in (5, 6))
    time = parse_number(args[0])
    name = parse_name(args[1])
    proto = parse_choice(args[2], PROTOCOLS)
    with_port = proto in PORT_PROTOCOLS
    src = parse_endpoint(args[3], with_port)
    dst = parse_endpoint(args[4], with_port)
    flag = None
    if len(args) == 6:
        require(proto == "tcp")
        flag = parse_choice(args[5], FLAGS)
    fw.config.interface(name)
    if time < fw.now:
        raise CommandError("time goes backwards")
    return [f"{time} {fw.process(Packet(time, name, proto, src, dst, flag))}"]


def show_rules(fw):
    lines = [" ".join(filter(None, (str(number), rule.action, rule.text,
                                    f"hits={rule.hits}")))
             for number, rule in enumerate(fw.config.rules, 1)]
    lines.append(f"policy {fw.config.policy} hits={fw.config.policy_hits}")
    return lines


def show_conns(fw):
    lines = [f"{c.id} {c.proto} {c.original.src} -> {c.original.dst} "
             f"reply {c.reply.src} -> {c.reply.dst} idle={fw.now - c.last_seen}"
             for c in fw.table.connections.values()]
    return lines or ["none"]


def cmd_show(fw, args):
    reports = {"rules": show_rules, "conns": show_conns}
    require(len(args) == 1 and args[0] in reports)
    return reports[args[0]](fw)


COMMANDS = {
    "iface": cmd_iface,
    "group": cmd_group,
    "policy": cmd_policy,
    "rule": cmd_rule,
    "insert": cmd_insert,
    "delete": cmd_delete,
    "masquerade": cmd_masquerade,
    "forward": cmd_forward,
    "packet": cmd_packet,
    "show": cmd_show,
}


def main():
    firewall = Firewall()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [w for w in re.split(r"[ \t\r]+", line) if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in COMMANDS:
                raise CommandError("unknown command")
            output = COMMANDS[words[0]](firewall, words[1:]) or []
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
