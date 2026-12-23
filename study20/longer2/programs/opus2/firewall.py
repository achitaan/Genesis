"""A stateful firewall simulator driven by commands on standard input.

Layers, from bottom to top:
  * addresses           - IPs, networks and endpoints
  * parsing             - syntax of command operands
  * Rule, ConnectionTable
  * Firewall            - configuration and packet handling
  * Interpreter         - command syntax and dispatch

Operand syntax is checked before any name is looked up, because syntax errors
take precedence over all others.
"""

import re
import sys
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple, Optional

LOCAL = "local"
ACTIONS = ("accept", "drop", "reject")
IDLE_LIMITS = {"tcp": 300, "udp": 30, "icmp": 10}
PORT_PROTOCOLS = ("tcp", "udp")
FLAGS = ("syn", "fin", "rst")
MAX_PORT = 65535
FIRST_NAT_PORT = 40000


class CommandError(Exception):
    """A rejected command; the text is the message."""


# --------------------------------------------------------------------------
# Addresses
# --------------------------------------------------------------------------

def format_ip(ip):
    return ".".join(str(byte) for byte in ip.to_bytes(4, "big"))


class Network(NamedTuple):
    address: int
    length: int

    @classmethod
    def around(cls, ip, length):
        """The network of the given length that contains an address."""
        return cls(ip >> (32 - length) << (32 - length), length)

    def __contains__(self, ip):
        return (ip ^ self.address) >> (32 - self.length) == 0


class Endpoint(NamedTuple):
    ip: int
    port: Optional[int]  # None for icmp

    def __str__(self):
        text = format_ip(self.ip)
        return text if self.port is None else f"{text}:{self.port}"


class Flow(NamedTuple):
    """The tuple that identifies one direction of a connection."""
    protocol: str
    source: Endpoint
    destination: Endpoint

    def __str__(self):
        return f"{self.source} -> {self.destination}"


# --------------------------------------------------------------------------
# Parsing of operands
# --------------------------------------------------------------------------

NUMBER = re.compile(r"0|[1-9][0-9]*")
NAME = re.compile(r"[a-z][a-z0-9_-]*")


def require_syntax(condition):
    if not condition:
        raise CommandError("bad syntax")


def parse_number(text, low=0, high=None):
    require_syntax(NUMBER.fullmatch(text))
    if high is not None:
        # The length check avoids converting absurdly long numbers.
        require_syntax(len(text) <= len(str(high)) and int(text) <= high)
    number = int(text)
    require_syntax(number >= low)
    return number


def parse_choice(text, choices):
    require_syntax(text in choices)
    return text


def parse_name(text):
    require_syntax(NAME.fullmatch(text))
    return text


def parse_new_name(text):
    require_syntax(text != LOCAL)
    return parse_name(text)


def parse_port(text):
    return parse_number(text, 1, MAX_PORT)


def parse_port_range(text):
    low, dash, high = text.partition("-")
    ports = parse_port(low), parse_port(high if dash else low)
    require_syntax(ports[0] <= ports[1])
    return ports


def parse_ip(text):
    parts = text.split(".")
    require_syntax(len(parts) == 4)
    return int.from_bytes(bytes(parse_number(part, 0, 255) for part in parts), "big")


def parse_ip_and_length(text):
    ip, slash, length = text.partition("/")
    require_syntax(slash)
    return parse_ip(ip), parse_number(length, 0, 32)


def parse_network(text):
    ip, length = parse_ip_and_length(text if "/" in text else text + "/32")
    network = Network.around(ip, length)
    require_syntax(network.address == ip)
    return network


def parse_endpoint(text, protocol):
    if protocol not in PORT_PROTOCOLS:
        return Endpoint(parse_ip(text), None)
    ip, colon, port = text.partition(":")
    require_syntax(colon)
    return Endpoint(parse_ip(ip), parse_port(port))


def parse_address_list(text):
    """A list of Networks and group names (str)."""
    return [parse_name(item) if item[:1].isalpha() else parse_network(item)
            for item in text.split(",")]


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------

RULE_KEYS = ("in", "out", "src", "dst", "proto", "dport")  # in display order


def parse_rule_keys(words):
    """Check the syntax of KEY=VALUE words; returns a dict in typed order."""
    keys = {}
    for word in words:
        key, equals, value = word.partition("=")
        require_syntax(equals and key in RULE_KEYS and key not in keys)
        keys[key] = value
        if key in ("in", "out"):
            parse_name(value)
        elif key in ("src", "dst"):
            parse_address_list(value.removeprefix("!"))
        elif key == "proto":
            parse_choice(value, IDLE_LIMITS)
        else:
            parse_port_range(value)
    require_syntax("dport" not in keys or keys.get("proto") in PORT_PROTOCOLS)
    return keys


@dataclass
class AddressFilter:
    networks: list
    negated: bool

    def matches(self, ip):
        return any(ip in network for network in self.networks) != self.negated


@dataclass
class Rule:
    """A filter rule; conditions that are None match everything."""
    action: str
    keys: dict  # as typed
    source: Optional[AddressFilter] = None
    destination: Optional[AddressFilter] = None
    ports: Optional[tuple] = None
    hits: int = 0

    def __post_init__(self):
        if "dport" in self.keys:
            self.ports = parse_port_range(self.keys["dport"])

    def matches(self, arrival, out, flow):
        """Whether the rule applies, given the names of the interfaces."""
        keys = self.keys
        return (keys.get("in", arrival) == arrival
                and keys.get("out", out) == out
                and keys.get("proto", flow.protocol) == flow.protocol
                and (self.ports is None
                     or self.ports[0] <= flow.destination.port <= self.ports[1])
                and (self.source is None or self.source.matches(flow.source.ip))
                and (self.destination is None
                     or self.destination.matches(flow.destination.ip)))

    def __str__(self):
        words = [self.action]
        words += [f"{key}={self.keys[key]}" for key in RULE_KEYS if key in self.keys]
        return " ".join(words)


# --------------------------------------------------------------------------
# Connections
# --------------------------------------------------------------------------

@dataclass
class Connection:
    id: int
    original: Flow
    reply: Flow
    last_time: int

    @property
    def flows(self):
        return {self.original, self.reply}


class ConnectionTable:
    def __init__(self):
        self._last_id = 0
        self._connections = {}
        self._ids_by_flow = defaultdict(set)
        # protocol -> connections by id, least recently used first
        self._by_age = {protocol: OrderedDict() for protocol in IDLE_LIMITS}
        # (protocol, flow source, destination IP) -> port below which all
        # translation ports are known to be taken
        self._first_candidate = {}

    def __iter__(self):
        return iter(self._connections.values())  # ids only ever grow

    def add(self, original, reply, time):
        self._last_id += 1
        connection = Connection(self._last_id, original, reply, time)
        self._connections[connection.id] = connection
        self._by_age[original.protocol][connection.id] = connection
        for flow in connection.flows:
            self._ids_by_flow[flow].add(connection.id)
        return connection

    def remove(self, connection):
        del self._connections[connection.id]
        del self._by_age[connection.original.protocol][connection.id]
        for flow in connection.flows:
            ids = self._ids_by_flow[flow]
            ids.remove(connection.id)
            if not ids:
                del self._ids_by_flow[flow]
                self._release_port(flow)

    def touch(self, connection, time):
        connection.last_time = time
        self._by_age[connection.original.protocol].move_to_end(connection.id)

    def expire(self, time):
        for protocol, connections in self._by_age.items():
            while connections:
                oldest = next(iter(connections.values()))
                if time - oldest.last_time < IDLE_LIMITS[protocol]:
                    break
                self.remove(oldest)

    def find(self, flow):
        """The lowest numbered connection with this flow, or None."""
        ids = self._ids_by_flow.get(flow)
        return self._connections[min(ids)] if ids else None

    def free_reply(self, reply):
        """The reply flow, with its destination port changed if it is in use.

        Returns None if there is no free alternative.
        """
        if reply not in self._ids_by_flow:
            return reply
        protocol, source, destination = reply
        if protocol not in PORT_PROTOCOLS:
            return None
        key = protocol, source, destination.ip
        port = self._first_candidate.get(key, FIRST_NAT_PORT)
        while port <= MAX_PORT:
            candidate = Flow(protocol, source, Endpoint(destination.ip, port))
            if candidate not in self._ids_by_flow:
                break
            port += 1
        self._first_candidate[key] = port
        return candidate if port <= MAX_PORT else None

    def _release_port(self, flow):
        key = flow.protocol, flow.source, flow.destination.ip
        port = flow.destination.port
        if key in self._first_candidate and port >= FIRST_NAT_PORT:
            self._first_candidate[key] = min(self._first_candidate[key], port)


# --------------------------------------------------------------------------
# Firewall
# --------------------------------------------------------------------------

@dataclass
class Interface:
    name: str
    ip: int
    network: Network
    is_default: bool
    masquerade: bool = False
    forwards: dict = field(default_factory=dict)  # (protocol, port) -> Endpoint


class Firewall:
    def __init__(self):
        self._interfaces = {}
        self._groups = {}  # name -> list of Networks
        self._rules = []
        self._policy = "drop"
        self._policy_hits = 0
        self._connections = ConnectionTable()
        self._time = 0  # of the latest valid packet

    # Configuration. Names are looked up in the order they were typed.

    def add_interface(self, name, ip, length, is_default):
        self._check_new_name(name)
        network = Network.around(ip, length)
        others = self._interfaces.values()
        if any(other.network == network for other in others):
            raise CommandError("duplicate network")
        if is_default and any(other.is_default for other in others):
            raise CommandError("duplicate default")
        self._interfaces[name] = Interface(name, ip, network, is_default)

    def add_group(self, name, items):
        networks = self._resolve_list(items)
        self._check_new_name(name)
        self._groups[name] = networks

    def set_policy(self, action):
        self._policy = action

    def add_rule(self, action, keys, number=None):
        """Insert a rule before the given number, or append it."""
        rule = self._build_rule(action, keys)
        if number is None:
            number = len(self._rules) + 1
        self._check_index(number, len(self._rules) + 1)
        self._rules.insert(number - 1, rule)

    def delete_rule(self, number):
        self._check_index(number, len(self._rules))
        del self._rules[number - 1]

    def set_masquerade(self, name):
        self._interface(name).masquerade = True

    def add_forward(self, name, protocol, port, target):
        forwards = self._interface(name).forwards
        if (protocol, port) in forwards:
            raise CommandError("duplicate forward")
        forwards[protocol, port] = target

    def _check_new_name(self, name):
        if name in self._interfaces or name in self._groups:
            raise CommandError(f"duplicate name {name}")

    @staticmethod
    def _check_index(number, highest):
        if not 1 <= number <= highest:
            raise CommandError("bad index")

    def _interface(self, name):
        if name not in self._interfaces:
            raise CommandError(f"unknown name {name}")
        return self._interfaces[name]

    def _resolve_list(self, items):
        """Replace group names by their networks, without repetitions."""
        networks = {}
        for item in items:
            if isinstance(item, Network):
                networks[item] = None
            elif item in self._groups:
                networks.update(dict.fromkeys(self._groups[item]))
            else:
                raise CommandError(f"unknown name {item}")
        return list(networks)

    def _build_rule(self, action, keys):
        rule = Rule(action, keys)
        for key, value in keys.items():
            if key == "in" or (key == "out" and value != LOCAL):
                self._interface(value)
            elif key in ("src", "dst"):
                items = parse_address_list(value.removeprefix("!"))
                addresses = AddressFilter(self._resolve_list(items),
                                          value.startswith("!"))
                if key == "src":
                    rule.source = addresses
                else:
                    rule.destination = addresses
        return rule

    # Packets

    def handle_packet(self, time, arrival_name, flow, flag):
        """Process a packet and return the line that reports its fate."""
        arrival = self._interface(arrival_name)
        if time < self._time:
            raise CommandError("time goes backwards")
        self._time = time
        self._connections.expire(time)
        if self._route(flow.source.ip) is not arrival:
            return f"{time} drop spoof"
        connection = self._connections.find(flow)
        if connection:
            return self._pass_known(connection, flow, flag)
        if flow.protocol == "tcp" and flag != "syn":
            return f"{time} drop invalid"
        return self._handle_new(arrival, flow)

    def _pass_known(self, connection, flow, flag):
        other = (connection.reply if flow == connection.original
                 else connection.original)
        self._connections.touch(connection, self._time)
        if flag in ("fin", "rst"):
            self._connections.remove(connection)
        return (f"{self._time} accept conn={connection.id}"
                f" {other.destination} -> {other.source}")

    def _handle_new(self, arrival, original):
        time = self._time
        flow = self._translate_destination(arrival, original)
        is_local = any(interface.ip == flow.destination.ip
                       for interface in self._interfaces.values())
        out = None if is_local else self._route(flow.destination.ip)
        if not is_local:
            if out is None:
                return f"{time} drop no-route"
            if out is arrival:
                return f"{time} drop hairpin"
        out_name = LOCAL if is_local else out.name

        action, decider = self._decide(arrival.name, out_name, flow)
        if action != "accept":
            return f"{time} {action} ({decider})"

        reply = Flow(flow.protocol, flow.destination, flow.source)
        if out and out.masquerade:
            translated = flow.source._replace(ip=out.ip)
            reply = self._connections.free_reply(
                reply._replace(destination=translated))
            if reply is None:
                return f"{time} drop no-port"
        connection = self._connections.add(original, reply, time)
        return (f"{time} accept new conn={connection.id} {reply.destination}"
                f" -> {reply.source} via {out_name} ({decider})")

    def _route(self, ip):
        """The interface that leads to an address, or None."""
        candidates = [interface for interface in self._interfaces.values()
                      if ip in interface.network]
        if candidates:
            return max(candidates, key=lambda interface: interface.network.length)
        return next((interface for interface in self._interfaces.values()
                     if interface.is_default), None)

    @staticmethod
    def _translate_destination(arrival, flow):
        if flow.destination.ip != arrival.ip:
            return flow
        target = arrival.forwards.get((flow.protocol, flow.destination.port))
        return flow._replace(destination=target) if target else flow

    def _decide(self, arrival_name, out_name, flow):
        """Count a hit; returns the action and what decided it."""
        for number, rule in enumerate(self._rules, 1):
            if rule.matches(arrival_name, out_name, flow):
                rule.hits += 1
                return rule.action, f"rule {number}"
        self._policy_hits += 1
        return self._policy, "policy"

    # Reports

    def describe_rules(self):
        lines = [f"{number} {rule} hits={rule.hits}"
                 for number, rule in enumerate(self._rules, 1)]
        return lines + [f"policy {self._policy} hits={self._policy_hits}"]

    def describe_connections(self):
        return [f"{connection.id} {connection.original.protocol}"
                f" {connection.original} reply {connection.reply}"
                f" idle={self._time - connection.last_time}"
                for connection in self._connections] or ["none"]


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

class Interpreter:
    """Runs commands; each returns a list of lines to print, or None."""

    def __init__(self):
        self._firewall = Firewall()
        self._commands = {
            "iface": self._iface,
            "group": self._group,
            "policy": self._policy,
            "rule": self._rule,
            "insert": self._insert,
            "delete": self._delete,
            "masquerade": self._masquerade,
            "forward": self._forward,
            "packet": self._packet,
            "show": self._show,
        }

    def run(self, words):
        command = self._commands.get(words[0])
        if command is None:
            raise CommandError("unknown command")
        return command(words[1:]) or []

    def _iface(self, words):
        require_syntax(len(words) == 2 or (len(words) == 3 and words[2] == "default"))
        self._firewall.add_interface(parse_new_name(words[0]),
                                     *parse_ip_and_length(words[1]),
                                     is_default=len(words) == 3)

    def _group(self, words):
        require_syntax(len(words) == 2)
        self._firewall.add_group(parse_new_name(words[0]),
                                 parse_address_list(words[1]))

    def _policy(self, words):
        require_syntax(len(words) == 1)
        self._firewall.set_policy(parse_choice(words[0], ACTIONS))

    def _rule(self, words):
        require_syntax(words)
        self._firewall.add_rule(parse_choice(words[0], ACTIONS),
                                parse_rule_keys(words[1:]))

    def _insert(self, words):
        require_syntax(len(words) >= 2)
        number = parse_number(words[0])
        self._firewall.add_rule(parse_choice(words[1], ACTIONS),
                                parse_rule_keys(words[2:]), number)

    def _delete(self, words):
        require_syntax(len(words) == 1)
        self._firewall.delete_rule(parse_number(words[0]))

    def _masquerade(self, words):
        require_syntax(len(words) == 1)
        self._firewall.set_masquerade(parse_name(words[0]))

    def _forward(self, words):
        require_syntax(len(words) == 4)
        name, protocol, port, target = words
        self._firewall.add_forward(parse_name(name),
                                   parse_choice(protocol, PORT_PROTOCOLS),
                                   parse_port(port),
                                   parse_endpoint(target, protocol))

    def _packet(self, words):
        require_syntax(len(words) in (5, 6))
        time, name, protocol, source, destination, *flags = words
        parse_choice(protocol, IDLE_LIMITS)
        flag = parse_choice(flags[0], FLAGS) if flags else None
        require_syntax(flag is None or protocol == "tcp")
        flow = Flow(protocol, parse_endpoint(source, protocol),
                    parse_endpoint(destination, protocol))
        return [self._firewall.handle_packet(parse_number(time), parse_name(name),
                                             flow, flag)]

    def _show(self, words):
        require_syntax(len(words) == 1)
        if parse_choice(words[0], ("rules", "conns")) == "rules":
            return self._firewall.describe_rules()
        return self._firewall.describe_connections()


def main():
    sys.set_int_max_str_digits(0)
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            output = interpreter.run(words)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
