#!/usr/bin/env python3
"""A stateful firewall simulator with address translation.

Addresses are 32-bit integers. An endpoint is (address, port), with port None
for icmp. A flow is (protocol, source endpoint, destination endpoint).

Layout:
  syntax       -- words to values ("bad syntax")
  model        -- networks, rules and connections
  ConnTable    -- connection tracking and expiry
  Firewall     -- configuration and the packet pipeline
  Commands     -- the command language

Every command is checked in the order the errors are ranked: all syntax first,
then names, then other conflicts, and only then is anything changed.
"""
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass

LOCAL = "local"
ACTIONS = ("accept", "drop", "reject")
PROTOCOLS = ("tcp", "udp", "icmp")
PORT_PROTOCOLS = ("tcp", "udp")
FLAGS = ("syn", "fin", "rst")
TIMEOUTS = {"tcp": 300, "udp": 30, "icmp": 10}
NAT_PORTS = range(40000, 65536)
RULE_KEYS = ("in", "out", "src", "dst", "proto", "dport")  # display order


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


def bad_syntax():
    return CommandError("bad syntax")


def check(condition):
    if not condition:
        raise bad_syntax()


# --------------------------------------------------------------------- syntax

NUMBER = r"(?:0|[1-9][0-9]*)"


def parse_number(word, low=0, high=None):
    check(re.fullmatch(NUMBER, word))
    value = int(word)
    check(value >= low and (high is None or value <= high))
    return value


def parse_port(word):
    return parse_number(word, 1, 65535)


def parse_ip(word):
    parts = word.split(".")
    check(len(parts) == 4)
    address = 0
    for part in parts:
        address = address * 256 + parse_number(part, 0, 255)
    return address


def parse_name(word):
    check(re.fullmatch(r"[a-z][a-z0-9_-]*", word))
    return word


def parse_choice(word, choices):
    check(word in choices)
    return word


def parse_endpoint(word, proto):
    if proto == "icmp":
        return parse_ip(word), None
    ip, colon, port = word.partition(":")
    check(colon)
    return parse_ip(ip), parse_port(port)


def format_ip(address):
    return ".".join(str(address >> shift & 255) for shift in (24, 16, 8, 0))


def format_endpoint(endpoint):
    address, port = endpoint
    return format_ip(address) + ("" if port is None else f":{port}")


# ---------------------------------------------------------------------- model

@dataclass(frozen=True)
class Network:
    base: int
    length: int

    @classmethod
    def containing(cls, address, length):
        mask = (0xFFFFFFFF << (32 - length)) & 0xFFFFFFFF
        return cls(address & mask, length)

    def __contains__(self, address):
        return Network.containing(address, self.length).base == self.base


def parse_interface_address(word):
    """IP/LEN with host bits allowed: (own address, its network)."""
    ip, slash, length = word.partition("/")
    check(slash)
    address = parse_ip(ip)
    return address, Network.containing(address, parse_number(length, 0, 32))


def parse_list(word):
    """A LIST as items that are each a Network or a group name."""
    items = []
    for part in word.split(","):
        if part[:1].isdigit():
            ip, slash, length = part.partition("/")
            address = parse_ip(ip)
            network = Network.containing(
                address, parse_number(length, 0, 32) if slash else 32)
            check(network.base == address)
            items.append(network)
        else:
            items.append(parse_name(part))
    return items


@dataclass(frozen=True)
class Interface:
    name: str
    address: int
    network: Network


@dataclass(frozen=True)
class AddressMatch:
    networks: tuple
    negated: bool

    def __call__(self, address):
        return any(address in n for n in self.networks) != self.negated


@dataclass
class Rule:
    action: str
    words: dict              # key -> "key=value" as typed
    conditions: dict         # key -> parsed value
    hits: int = 0

    def matches(self, facts):
        """facts holds in, out, src, dst, proto and dport of a packet."""
        for key, wanted in self.conditions.items():
            actual = facts[key]
            if key in ("src", "dst"):
                if not wanted(actual):
                    return False
            elif key == "dport":
                if actual is None or not wanted[0] <= actual <= wanted[1]:
                    return False
            elif actual != wanted:
                return False
        return True

    def describe(self):
        return " ".join([self.action]
                        + [self.words[k] for k in RULE_KEYS if k in self.words])


def parse_rule(words):
    """Syntax only: names inside src and dst are not yet looked up."""
    check(words)
    action = parse_choice(words[0], ACTIONS)
    typed, conditions = {}, {}
    for word in words[1:]:
        key, equals, value = word.partition("=")
        check(equals and key in RULE_KEYS and key not in typed)
        typed[key] = word
        if key in ("in", "out"):
            conditions[key] = parse_name(value)
        elif key in ("src", "dst"):
            negated = value.startswith("!")
            conditions[key] = (parse_list(value[negated:]), negated)
        elif key == "proto":
            conditions[key] = parse_choice(value, PROTOCOLS)
        else:
            low, dash, high = value.partition("-")
            low = parse_port(low)
            high = parse_port(high) if dash else low
            check(low <= high)
            conditions[key] = (low, high)
    if "dport" in conditions:
        check(conditions.get("proto") in PORT_PROTOCOLS)
    return Rule(action, typed, conditions)


@dataclass
class Connection:
    id: int
    original: tuple          # the flow as the first packet arrived
    reply: tuple             # the flow expected back
    last: int                # time of the latest packet

    @property
    def proto(self):
        return self.original[0]


class ConnTable:
    """Live connections, indexed by flow and ordered by age per protocol."""

    def __init__(self):
        self.by_id = {}                                    # in id order
        self._by_flow = {}                                 # flow -> set of ids
        self._by_age = {p: OrderedDict() for p in PROTOCOLS}
        self._next_id = 1

    def add(self, original, reply, now):
        conn = Connection(self._next_id, original, reply, now)
        self._next_id += 1
        self.by_id[conn.id] = conn
        for flow in (original, reply):
            self._by_flow.setdefault(flow, set()).add(conn.id)
        self._by_age[conn.proto][conn.id] = conn
        return conn

    def remove(self, conn):
        del self.by_id[conn.id]
        del self._by_age[conn.proto][conn.id]
        for flow in {conn.original, conn.reply}:
            ids = self._by_flow[flow]
            ids.discard(conn.id)
            if not ids:
                del self._by_flow[flow]

    def find(self, flow):
        ids = self._by_flow.get(flow)
        return self.by_id[min(ids)] if ids else None

    def uses(self, flow):
        return flow in self._by_flow

    def touch(self, conn, now):
        conn.last = now
        self._by_age[conn.proto].move_to_end(conn.id)

    def expire(self, now):
        # Packet times never decrease, so each queue is oldest first.
        for proto, queue in self._by_age.items():
            while queue:
                oldest = next(iter(queue.values()))
                if now - oldest.last < TIMEOUTS[proto]:
                    break
                self.remove(oldest)


@dataclass
class Packet:
    time: int
    arrival: str
    proto: str
    src: tuple
    dst: tuple
    flag: str = None


# ------------------------------------------------------------------- firewall

class Firewall:
    def __init__(self):
        self.interfaces = {}     # name -> Interface
        self.groups = {}         # name -> tuple of Network
        self.default = None      # default interface name
        self.masquerading = set()
        self.forwards = {}       # (iface, proto, port) -> endpoint
        self.rules = []
        self.policy = "drop"
        self.policy_hits = 0
        self.conns = ConnTable()
        self.now = 0             # time of the latest valid packet

    # -- configuration

    def require_interface(self, name):
        if name not in self.interfaces:
            raise CommandError(f"unknown name {name}")

    def expand(self, items):
        """Replace group names by their networks."""
        networks = []
        for item in items:
            if isinstance(item, Network):
                networks.append(item)
            elif item in self.groups:
                networks.extend(self.groups[item])
            else:
                raise CommandError(f"unknown name {item}")
        return tuple(dict.fromkeys(networks))

    def check_new_name(self, name):
        if name in self.interfaces or name in self.groups:
            raise CommandError(f"duplicate name {name}")

    def add_interface(self, name, address, network, is_default):
        self.check_new_name(name)
        if any(i.network == network for i in self.interfaces.values()):
            raise CommandError("duplicate network")
        if is_default and self.default:
            raise CommandError("duplicate default")
        self.interfaces[name] = Interface(name, address, network)
        if is_default:
            self.default = name

    def add_group(self, name, items):
        networks = self.expand(items)
        self.check_new_name(name)
        self.groups[name] = networks

    def add_forward(self, iface, proto, port, target):
        self.require_interface(iface)
        if (iface, proto, port) in self.forwards:
            raise CommandError("duplicate forward")
        self.forwards[iface, proto, port] = target

    def bind(self, rule):
        """Look up a parsed rule's names, leftmost first."""
        for key in rule.words:       # typed order
            value = rule.conditions[key]
            if key == "in" or (key == "out" and value != LOCAL):
                self.require_interface(value)
            elif key in ("src", "dst"):
                items, negated = value
                rule.conditions[key] = AddressMatch(self.expand(items), negated)
        return rule

    def insert_rule(self, number, rule):
        """Put the rule before rule `number`; None appends."""
        self.bind(rule)
        if number is None:
            number = len(self.rules) + 1
        if not 1 <= number <= len(self.rules) + 1:
            raise CommandError("bad index")
        self.rules.insert(number - 1, rule)

    def delete_rule(self, number):
        if not 1 <= number <= len(self.rules):
            raise CommandError("bad index")
        del self.rules[number - 1]

    # -- packets

    def route(self, address):
        containing = [i for i in self.interfaces.values() if address in i.network]
        if containing:
            return max(containing, key=lambda i: i.network.length).name
        return self.default

    def handle(self, packet):
        """Process a packet and return the line describing its fate."""
        self.require_interface(packet.arrival)
        if packet.time < self.now:
            raise CommandError("time goes backwards")
        self.now = packet.time
        return f"{packet.time} {self._verdict(packet)}"

    def _verdict(self, packet):
        self.conns.expire(packet.time)
        if self.route(packet.src[0]) != packet.arrival:
            return "drop spoof"

        flow = (packet.proto, packet.src, packet.dst)
        conn = self.conns.find(flow)
        if conn:
            return self._established(packet, conn, flow)
        if packet.proto == "tcp" and packet.flag != "syn":
            return "drop invalid"

        dst = self._destination(packet)
        if any(i.address == dst[0] for i in self.interfaces.values()):
            out = LOCAL
        else:
            out = self.route(dst[0])
        if out is None:
            return "drop no-route"
        if out == packet.arrival:
            return "drop hairpin"

        action, reason = self._decide({
            "in": packet.arrival, "out": out, "src": packet.src[0],
            "dst": dst[0], "proto": packet.proto, "dport": dst[1]})
        if action != "accept":
            return f"{action} ({reason})"

        src = self._source(packet.proto, packet.src, dst, out)
        if src is None:
            return "drop no-port"
        conn = self.conns.add(flow, (packet.proto, dst, src), packet.time)
        return (f"accept new conn={conn.id} {format_endpoint(src)} -> "
                f"{format_endpoint(dst)} via {out} ({reason})")

    def _established(self, packet, conn, flow):
        other = conn.reply if flow == conn.original else conn.original
        _, other_src, other_dst = other
        self.conns.touch(conn, packet.time)
        if packet.flag in ("fin", "rst"):
            self.conns.remove(conn)
        return (f"accept conn={conn.id} {format_endpoint(other_dst)} -> "
                f"{format_endpoint(other_src)}")

    def _destination(self, packet):
        """Apply destination translation."""
        address, port = packet.dst
        if address == self.interfaces[packet.arrival].address:
            return self.forwards.get((packet.arrival, packet.proto, port), packet.dst)
        return packet.dst

    def _decide(self, facts):
        for number, rule in enumerate(self.rules, 1):
            if rule.matches(facts):
                rule.hits += 1
                return rule.action, f"rule {number}"
        self.policy_hits += 1
        return self.policy, "policy"

    def _source(self, proto, src, dst, out):
        """Apply source translation; None if no usable port is left."""
        address, port = src
        if out in self.masquerading:
            address = self.interfaces[out].address
        if not self.conns.uses((proto, dst, (address, port))):
            return address, port
        if proto == "icmp":
            return None
        for candidate in NAT_PORTS:
            if not self.conns.uses((proto, dst, (address, candidate))):
                return address, candidate
        return None

    # -- reports

    def rule_lines(self):
        for number, rule in enumerate(self.rules, 1):
            yield f"{number} {rule.describe()} hits={rule.hits}"
        yield f"policy {self.policy} hits={self.policy_hits}"

    def connection_lines(self):
        if not self.conns.by_id:
            yield "none"
        for c in self.conns.by_id.values():
            (_, a, b), (_, d, e) = c.original, c.reply
            yield (f"{c.id} {c.proto} {format_endpoint(a)} -> {format_endpoint(b)}"
                   f" reply {format_endpoint(d)} -> {format_endpoint(e)}"
                   f" idle={self.now - c.last}")


# ------------------------------------------------------------------- commands

class Commands:
    def __init__(self, firewall):
        self.firewall = firewall
        self.handlers = {
            name: getattr(self, "do_" + name)
            for name in ("iface", "group", "policy", "rule", "insert", "delete",
                         "masquerade", "forward", "packet", "show")}

    def execute(self, words):
        handler = self.handlers.get(words[0])
        if not handler:
            raise CommandError("unknown command")
        handler(words[1:])

    def do_iface(self, args):
        check(len(args) == 2 or (len(args) == 3 and args[2] == "default"))
        name = parse_name(args[0])
        check(name != LOCAL)
        address, network = parse_interface_address(args[1])
        self.firewall.add_interface(name, address, network, len(args) == 3)

    def do_group(self, args):
        check(len(args) == 2)
        name = parse_name(args[0])
        check(name != LOCAL)
        self.firewall.add_group(name, parse_list(args[1]))

    def do_policy(self, args):
        check(len(args) == 1)
        self.firewall.policy = parse_choice(args[0], ACTIONS)

    def do_rule(self, args):
        self.firewall.insert_rule(None, parse_rule(args))

    def do_insert(self, args):
        check(args)
        number = parse_number(args[0])
        self.firewall.insert_rule(number, parse_rule(args[1:]))

    def do_delete(self, args):
        check(len(args) == 1)
        self.firewall.delete_rule(parse_number(args[0]))

    def do_masquerade(self, args):
        check(len(args) == 1)
        name = parse_name(args[0])
        self.firewall.require_interface(name)
        self.firewall.masquerading.add(name)

    def do_forward(self, args):
        check(len(args) == 4)
        iface = parse_name(args[0])
        proto = parse_choice(args[1], PORT_PROTOCOLS)
        port = parse_port(args[2])
        target = parse_endpoint(args[3], proto)
        self.firewall.add_forward(iface, proto, port, target)

    def do_packet(self, args):
        check(len(args) in (5, 6))
        time = parse_number(args[0])
        arrival = parse_name(args[1])
        proto = parse_choice(args[2], PROTOCOLS)
        src, dst = (parse_endpoint(word, proto) for word in args[3:5])
        flag = None
        if len(args) == 6:
            check(proto == "tcp")
            flag = parse_choice(args[5], FLAGS)
        print(self.firewall.handle(Packet(time, arrival, proto, src, dst, flag)))

    def do_show(self, args):
        check(len(args) == 1)
        what = parse_choice(args[0], ("rules", "conns"))
        lines = (self.firewall.rule_lines() if what == "rules"
                 else self.firewall.connection_lines())
        for line in lines:
            print(line)


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    commands = Commands(Firewall())
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = re.findall(r"[^ \t\r]+", line)
        if not words or words[0].startswith("#"):
            continue
        try:
            commands.execute(words)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
