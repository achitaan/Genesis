"""A stateful firewall simulator driven by commands on standard input.

Layers, from the bottom up:
  * syntax of addresses, ports, names and lists
  * NetworkSet, Interface, Rule: the configuration
  * ConnectionTable: live connections, their expiry and free ports
  * Firewall: configuration plus the handling of packets
  * Console: command parsing and reports

IP addresses are integers. An endpoint is a pair (ip, port), where port is
None for icmp.
"""

import re
import sys
from collections import OrderedDict, namedtuple

LOCAL = "local"
ACTIONS = ("accept", "drop", "reject")
PORT_PROTOCOLS = ("tcp", "udp")
FLAGS = ("syn", "fin", "rst")
# Protocol -> idle time after which a connection is removed
TIMEOUTS = {"tcp": 300, "udp": 30, "icmp": 10}
TRANSLATED_PORTS = range(40000, 65536)


class CommandError(Exception):
    """A command was rejected; the message is shown to the user."""


def bad_syntax():
    return CommandError("bad syntax")


def unknown_name(name):
    return CommandError("unknown name %s" % name)


# --------------------------------------------------------------------------
# Basic syntax

def parse_number(text, lowest=0, highest=None):
    if not re.fullmatch("0|[1-9][0-9]*", text):
        raise bad_syntax()
    number = int(text)
    if number < lowest or highest is not None and number > highest:
        raise bad_syntax()
    return number


def parse_port(text):
    return parse_number(text, 1, 65535)


def parse_ip(text):
    parts = text.split(".")
    if len(parts) != 4:
        raise bad_syntax()
    ip = 0
    for part in parts:
        ip = ip * 256 + parse_number(part, 0, 255)
    return ip


def parse_name(text):
    if not re.fullmatch("[a-z][a-z0-9_-]*", text):
        raise bad_syntax()
    return text


def parse_choice(text, choices):
    if text not in choices:
        raise bad_syntax()
    return text


def parse_endpoint(text, protocol):
    """Parse IP:PORT, or plain IP for icmp."""
    if protocol not in PORT_PROTOCOLS:
        return parse_ip(text), None
    ip, colon, port = text.partition(":")
    if not colon:
        raise bad_syntax()
    return parse_ip(ip), parse_port(port)


def format_endpoint(endpoint):
    ip, port = endpoint
    text = ".".join(str(ip >> shift & 255) for shift in (24, 16, 8, 0))
    return text if port is None else "%s:%d" % (text, port)


def format_flow(source, destination):
    return "%s -> %s" % (format_endpoint(source), format_endpoint(destination))


# --------------------------------------------------------------------------
# Networks

class Network(namedtuple("Network", "address length")):
    """A network; address has all host bits zero."""

    __slots__ = ()

    @classmethod
    def around(cls, ip, length):
        """Return the network of the given length that contains ip."""
        return cls(ip >> (32 - length) << (32 - length), length)

    def __contains__(self, ip):
        return (ip ^ self.address) >> (32 - self.length) == 0


def parse_ip_and_length(text):
    ip, _, length = text.partition("/")
    return parse_ip(ip), parse_number(length, 0, 32)


def parse_network(text):
    """Parse a NET."""
    if "/" not in text:
        return Network(parse_ip(text), 32)
    ip, length = parse_ip_and_length(text)
    network = Network.around(ip, length)
    if network.address != ip:
        raise bad_syntax()
    return network


def parse_list(text):
    """Parse a LIST into Networks and group names (str)."""
    return [parse_name(item) if item[:1].isalpha() else parse_network(item)
            for item in text.split(",")]


class NetworkSet:
    """A union of networks with quick lookup."""

    def __init__(self, networks):
        self.networks = frozenset(networks)
        self.lengths = sorted({network.length for network in self.networks})

    def __contains__(self, ip):
        return any(Network.around(ip, length) in self.networks
                   for length in self.lengths)


# --------------------------------------------------------------------------
# Rules

class Interface:
    def __init__(self, name, ip, length):
        self.name = name
        self.ip = ip
        self.network = Network.around(ip, length)
        self.masquerade = False
        self.forwards = {}  # (protocol, port) -> endpoint


Packet = namedtuple("Packet", "time interface protocol source destination flag")


class Rule:
    """A rule; conditions maps keys to functions of (packet, out) which all
    must hold. texts maps the same keys to their values as typed."""

    KEY_ORDER = ("in", "out", "src", "dst", "proto", "dport")

    def __init__(self, action, texts, conditions):
        self.action = action
        self.texts = texts
        self.conditions = conditions
        self.hits = 0

    def matches(self, packet, out):
        return all(holds(packet, out) for holds in self.conditions.values())

    def __str__(self):
        words = [self.action]
        words += ["%s=%s" % (key, self.texts[key])
                  for key in self.KEY_ORDER if key in self.texts]
        return "%s hits=%d" % (" ".join(words), self.hits)


# --------------------------------------------------------------------------
# Connections

FlowTuple = namedtuple("FlowTuple", "protocol source destination")


class Connection:
    def __init__(self, number, original, reply, time):
        self.number = number
        self.original = original
        self.reply = reply
        self.last_time = time

    @property
    def protocol(self):
        return self.original.protocol


class ConnectionTable:
    """All live connections.

    No two connections share a tuple: a packet whose tuple is known never
    creates a connection, and a new reply tuple is chosen to be unused.
    """

    def __init__(self):
        self.by_tuple = {}
        # Protocol -> number -> Connection, longest idle first
        self.by_idleness = {protocol: OrderedDict() for protocol in TIMEOUTS}
        self.created = 0
        # (protocol, destination, source ip) -> port below which every
        # translated port is in use
        self.first_free = {}

    def __iter__(self):
        """Iterate over the connections by number."""
        connections = [connection for group in self.by_idleness.values()
                       for connection in group.values()]
        return iter(sorted(connections, key=lambda c: c.number))

    def __contains__(self, flow):
        return flow in self.by_tuple

    def find(self, flow):
        return self.by_tuple.get(flow)

    def create(self, original, reply, time):
        self.created += 1
        connection = Connection(self.created, original, reply, time)
        self.by_tuple[original] = self.by_tuple[reply] = connection
        self.by_idleness[connection.protocol][connection.number] = connection
        return connection

    def touch(self, connection, time):
        """Note a packet of the connection."""
        connection.last_time = time
        self.by_idleness[connection.protocol].move_to_end(connection.number)

    def remove(self, connection):
        del self.by_idleness[connection.protocol][connection.number]
        for flow in {connection.original, connection.reply}:
            del self.by_tuple[flow]
            ip, port = flow.destination
            key = flow.protocol, flow.source, ip
            if key in self.first_free and port in TRANSLATED_PORTS:
                self.first_free[key] = min(self.first_free[key], port)

    def expire(self, time):
        """Remove the connections that have been idle for too long."""
        for protocol, timeout in TIMEOUTS.items():
            group = self.by_idleness[protocol]
            while group:
                oldest = next(iter(group.values()))
                if time - oldest.last_time < timeout:
                    break
                self.remove(oldest)

    def free_port(self, protocol, destination, source_ip):
        """Return the lowest translated source port whose reply tuple is
        unused, or None."""
        key = protocol, destination, source_ip
        port = self.first_free.get(key, TRANSLATED_PORTS.start)
        while (port in TRANSLATED_PORTS and
               FlowTuple(protocol, destination, (source_ip, port)) in self):
            port += 1
        self.first_free[key] = port
        return port if port in TRANSLATED_PORTS else None


# --------------------------------------------------------------------------
# Firewall

class Firewall:
    """The configuration, the connections and the handling of packets."""

    def __init__(self):
        self.interfaces = {}
        self.default_interface = None
        self.groups = {}  # name -> NetworkSet
        self.rules = []
        self.policy = "drop"
        self.policy_hits = 0
        self.connections = ConnectionTable()
        self.time = 0  # of the latest valid packet

    def route(self, ip):
        """Return the interface an address is reached through, or None."""
        candidates = [interface for interface in self.interfaces.values()
                      if ip in interface.network]
        return max(candidates, key=lambda i: i.network.length,
                   default=self.default_interface)

    def handle(self, packet):
        """Process a packet and return what happened to it."""
        self.time = packet.time
        self.connections.expire(packet.time)
        if self.route(packet.source[0]) is not packet.interface:
            return "drop spoof"
        flow = FlowTuple(packet.protocol, packet.source, packet.destination)
        connection = self.connections.find(flow)
        if connection:
            return self._continue_connection(connection, flow, packet)
        if packet.protocol == "tcp" and packet.flag != "syn":
            return "drop invalid"
        return self._handle_new(packet, flow)

    def _continue_connection(self, connection, flow, packet):
        if flow == connection.original:
            other = connection.reply
        else:
            other = connection.original
        self.connections.touch(connection, packet.time)
        if packet.flag in ("fin", "rst"):
            self.connections.remove(connection)
        return "accept conn=%d %s" % (
            connection.number, format_flow(other.destination, other.source))

    def _handle_new(self, packet, original):
        packet = self._translate_destination(packet)
        out = self._output(packet.destination[0])
        if out is None:
            return "drop no-route"
        if out is packet.interface:
            return "drop hairpin"
        action, decider = self._decide(packet, out)
        if action != "accept":
            return "%s (%s)" % (action, decider)
        source = self._translate_source(packet, out)
        if source is None:
            return "drop no-port"
        reply = FlowTuple(packet.protocol, packet.destination, source)
        connection = self.connections.create(original, reply, packet.time)
        return "accept new conn=%d %s via %s (%s)" % (
            connection.number, format_flow(source, packet.destination),
            LOCAL if out is LOCAL else out.name, decider)

    @staticmethod
    def _translate_destination(packet):
        ip, port = packet.destination
        if ip != packet.interface.ip:
            return packet
        target = packet.interface.forwards.get((packet.protocol, port))
        return packet._replace(destination=target) if target else packet

    def _output(self, ip):
        """Return LOCAL, the Interface the address is routed to, or None."""
        if any(ip == interface.ip for interface in self.interfaces.values()):
            return LOCAL
        return self.route(ip)

    def _decide(self, packet, out):
        """Return the action and a description of what decided it."""
        for number, rule in enumerate(self.rules, 1):
            if rule.matches(packet, out):
                rule.hits += 1
                return rule.action, "rule %d" % number
        self.policy_hits += 1
        return self.policy, "policy"

    def _translate_source(self, packet, out):
        """Return the source to use outside, or None if no port is free."""
        ip, port = packet.source
        if out is not LOCAL and out.masquerade:
            ip = out.ip
        reply = FlowTuple(packet.protocol, packet.destination, (ip, port))
        if reply in self.connections:
            if packet.protocol not in PORT_PROTOCOLS:
                return None
            port = self.connections.free_port(
                packet.protocol, packet.destination, ip)
            if port is None:
                return None
        return ip, port


# --------------------------------------------------------------------------
# Commands

class Console:
    """Parses commands and applies them to a firewall.

    Each handler takes the operands and returns the lines to print, if any.
    Handlers parse everything first, then look up names, then check the
    remaining conditions, which gives errors their required precedence.
    """

    def __init__(self):
        self.firewall = Firewall()
        # name -> (handler, fewest operands, most operands or None)
        self.commands = {
            "iface": (self.iface, 2, 3),
            "group": (self.group, 2, 2),
            "policy": (self.policy, 1, 1),
            "rule": (self.rule, 1, None),
            "insert": (self.insert, 2, None),
            "delete": (self.delete, 1, 1),
            "masquerade": (self.masquerade, 1, 1),
            "forward": (self.forward, 4, 4),
            "packet": (self.packet, 5, 6),
            "show": (self.show, 1, 1),
        }

    def execute(self, words):
        name, operands = words[0], words[1:]
        if name not in self.commands:
            raise CommandError("unknown command")
        handler, fewest, most = self.commands[name]
        if len(operands) < fewest or most is not None and len(operands) > most:
            raise bad_syntax()
        return handler(*operands) or []

    # Names

    def _interface(self, name):
        if name not in self.firewall.interfaces:
            raise unknown_name(name)
        return self.firewall.interfaces[name]

    def _network_set(self, items):
        """Resolve the result of parse_list."""
        networks = set()
        for item in items:
            if isinstance(item, Network):
                networks.add(item)
            elif item in self.firewall.groups:
                networks |= self.firewall.groups[item].networks
            else:
                raise unknown_name(item)
        return NetworkSet(networks)

    @staticmethod
    def _parse_new_name(text):
        if text == LOCAL:
            raise bad_syntax()
        return parse_name(text)

    def _check_unused(self, name):
        if name in self.firewall.interfaces or name in self.firewall.groups:
            raise CommandError("duplicate name %s" % name)

    # Configuration

    def iface(self, name, address, default=None):
        self._parse_new_name(name)
        ip, length = parse_ip_and_length(address)
        if default not in (None, "default"):
            raise bad_syntax()
        self._check_unused(name)
        firewall = self.firewall
        interface = Interface(name, ip, length)
        if any(interface.network == other.network
               for other in firewall.interfaces.values()):
            raise CommandError("duplicate network")
        if default:
            if firewall.default_interface:
                raise CommandError("duplicate default")
            firewall.default_interface = interface
        firewall.interfaces[name] = interface

    def group(self, name, members):
        self._parse_new_name(name)
        networks = self._network_set(parse_list(members))
        self._check_unused(name)
        self.firewall.groups[name] = networks

    def policy(self, action):
        self.firewall.policy = parse_choice(action, ACTIONS)

    def masquerade(self, name):
        self._interface(parse_name(name)).masquerade = True

    def forward(self, name, protocol, port, target):
        parse_name(name)
        parse_choice(protocol, PORT_PROTOCOLS)
        key = protocol, parse_port(port)
        endpoint = parse_endpoint(target, protocol)
        interface = self._interface(name)
        if key in interface.forwards:
            raise CommandError("duplicate forward")
        interface.forwards[key] = endpoint

    # Rules

    def rule(self, action, *settings):
        self.firewall.rules.append(self._make_rule(action, settings))

    def insert(self, index, action, *settings):
        number = parse_number(index)
        rule = self._make_rule(action, settings)
        self._check_index(number, len(self.firewall.rules) + 1)
        self.firewall.rules.insert(number - 1, rule)

    def delete(self, index):
        number = parse_number(index)
        self._check_index(number, len(self.firewall.rules))
        del self.firewall.rules[number - 1]

    @staticmethod
    def _check_index(number, highest):
        if not 1 <= number <= highest:
            raise CommandError("bad index")

    def _make_rule(self, action, settings):
        parse_choice(action, ACTIONS)
        texts = {}
        for setting in settings:
            key, equals, value = setting.partition("=")
            if not equals or key not in Rule.KEY_ORDER or key in texts:
                raise bad_syntax()
            texts[key] = value
        if "dport" in texts and texts.get("proto") not in PORT_PROTOCOLS:
            raise bad_syntax()
        parsers = {
            "in": parse_name,
            "out": parse_name,
            "src": self._parse_address_condition,
            "dst": self._parse_address_condition,
            "proto": lambda text: parse_choice(text, TIMEOUTS),
            "dport": self._parse_port_range,
        }
        parsed = {key: parsers[key](text) for key, text in texts.items()}
        # Names are looked up only now that the whole syntax is known good.
        conditions = {key: self._make_condition(key, value)
                      for key, value in parsed.items()}
        return Rule(action, texts, conditions)

    @staticmethod
    def _parse_address_condition(text):
        """Parse LIST or !LIST into (negated, items)."""
        negated = text.startswith("!")
        return negated, parse_list(text[1:] if negated else text)

    @staticmethod
    def _parse_port_range(text):
        low, dash, high = text.partition("-")
        first = parse_port(low)
        last = parse_port(high) if dash else first
        if first > last:
            raise bad_syntax()
        return range(first, last + 1)

    def _make_condition(self, key, value):
        """Turn a parsed setting into a function of (packet, out)."""
        if key == "in":
            interface = self._interface(value)
            return lambda packet, out: packet.interface is interface
        if key == "out":
            wanted = LOCAL if value == LOCAL else self._interface(value)
            return lambda packet, out: out is wanted
        if key == "proto":
            return lambda packet, out: packet.protocol == value
        if key == "dport":
            return lambda packet, out: packet.destination[1] in value
        negated, items = value
        networks = self._network_set(items)
        if key == "src":
            return lambda packet, out: (packet.source[0] in networks) != negated
        return lambda packet, out: (packet.destination[0] in networks) != negated

    # Traffic and reports

    def packet(self, time, name, protocol, source, destination, flag=None):
        time = parse_number(time)
        parse_name(name)
        parse_choice(protocol, TIMEOUTS)
        source = parse_endpoint(source, protocol)
        destination = parse_endpoint(destination, protocol)
        if flag is not None and (protocol != "tcp" or flag not in FLAGS):
            raise bad_syntax()
        interface = self._interface(name)
        if time < self.firewall.time:
            raise CommandError("time goes backwards")
        outcome = self.firewall.handle(
            Packet(time, interface, protocol, source, destination, flag))
        return ["%d %s" % (time, outcome)]

    def show(self, what):
        if what == "rules":
            return self._show_rules()
        if what == "conns":
            return self._show_connections()
        raise bad_syntax()

    def _show_rules(self):
        lines = ["%d %s" % (number, rule)
                 for number, rule in enumerate(self.firewall.rules, 1)]
        lines.append("policy %s hits=%d" % (
            self.firewall.policy, self.firewall.policy_hits))
        return lines

    def _show_connections(self):
        return ["%d %s %s reply %s idle=%d" % (
                    connection.number, connection.protocol,
                    format_flow(*connection.original[1:]),
                    format_flow(*connection.reply[1:]),
                    self.firewall.time - connection.last_time)
                for connection in self.firewall.connections] or ["none"]


def run(text):
    """Execute all commands in text and return the output lines."""
    console = Console()
    output = []
    for number, line in enumerate(text.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            output += console.execute(words)
        except CommandError as error:
            output.append("line %d: %s" % (number, error))
    return output


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.writelines(line + "\n" for line in run(sys.stdin.read()))


if __name__ == "__main__":
    main()
