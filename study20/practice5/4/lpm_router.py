#!/usr/bin/env python3
"""IPv4 longest-prefix-match router simulator.

    add PREFIX via GATEWAY dev IFACE [metric N]
    del PREFIX [via GATEWAY]
    iface NAME ADDRESS/LEN        bring up an interface (adds a connected route)
    down NAME / up NAME
    lookup ADDRESS
    send ADDRESS TTL              forward a packet and count it
    table
    aggregate                     merge sibling prefixes that share a next hop
    subnet PREFIX NEWLEN
    counters
"""

import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Iterator, Optional, Self


class RouteError(Exception):
    pass


def parse_address(text: str) -> int:
    parts = text.split(".")
    if len(parts) != 4 or not all(p.isdigit() and int(p) <= 255 for p in parts):
        raise RouteError(f"bad address '{text}'")
    return int.from_bytes(bytes(int(p) for p in parts))


def dotted(value: int) -> str:
    return ".".join(map(str, value.to_bytes(4)))


@dataclass(frozen=True, order=True)
class Prefix:
    network: int
    length: int

    @staticmethod
    def mask_of(length: int) -> int:
        return (0xFFFFFFFF << (32 - length)) & 0xFFFFFFFF

    @classmethod
    def parse(cls, text: str, strict: bool = True) -> Self:
        address_text, slash, length_text = text.partition("/")
        if not slash or not length_text.isdigit() or int(length_text) > 32:
            raise RouteError(f"bad prefix '{text}'")
        address, length = parse_address(address_text), int(length_text)
        network = address & cls.mask_of(length)
        if strict and network != address:
            raise RouteError(f"{text} has host bits set (did you mean {dotted(network)}/{length}?)")
        return cls(network, length)

    @property
    def size(self) -> int:
        return 1 << (32 - self.length)

    def contains(self, address: int) -> bool:
        return address & self.mask_of(self.length) == self.network

    def bits(self) -> Iterator[int]:
        for position in range(self.length):
            yield (self.network >> (31 - position)) & 1

    def parent(self) -> Self:
        length = self.length - 1
        return type(self)(self.network & self.mask_of(length), length)

    def sibling(self) -> Self:
        return type(self)(self.network ^ self.size, self.length)

    def __str__(self) -> str:
        return f"{dotted(self.network)}/{self.length}"


@dataclass(frozen=True)
class Route:
    prefix: Prefix
    gateway: Optional[int]      # None means directly connected
    device: str
    metric: int = 0

    def next_hop(self) -> str:
        return "connected" if self.gateway is None else f"via {dotted(self.gateway)}"


@dataclass
class Node:
    children: list[Optional["Node"]] = field(default_factory=lambda: [None, None])
    routes: list[Route] = field(default_factory=list)


class Trie:
    def __init__(self) -> None:
        self.root = Node()

    def node_for(self, prefix: Prefix, create: bool = False) -> Optional[Node]:
        node = self.root
        for bit in prefix.bits():
            if node.children[bit] is None:
                if not create:
                    return None
                node.children[bit] = Node()
            node = node.children[bit]
        return node

    def path(self, address: int) -> Iterator[Node]:
        """Nodes matching the address, from the shortest prefix down."""
        node: Optional[Node] = self.root
        for position in range(33):
            if node is None:
                return
            yield node
            if position < 32:
                node = node.children[(address >> (31 - position)) & 1]

    def __iter__(self) -> Iterator[Route]:
        stack = [self.root]
        while stack:
            node = stack.pop()
            yield from node.routes
            stack.extend(child for child in reversed(node.children) if child)


class Router:
    def __init__(self) -> None:
        self.trie = Trie()
        self.interfaces: dict[str, Prefix] = {}
        self.disabled: set[str] = set()
        self.stats: Counter[str] = Counter()

    def insert(self, route: Route) -> None:
        node = self.trie.node_for(route.prefix, create=True)
        if any((r.gateway, r.device) == (route.gateway, route.device) for r in node.routes):
            raise RouteError(f"route to {route.prefix} already exists")
        node.routes.append(route)
        node.routes.sort(key=lambda r: r.metric)

    def lookup(self, address: int) -> Optional[Route]:
        best = None
        for node in self.trie.path(address):
            usable = [r for r in node.routes if r.device not in self.disabled]
            if usable:
                best = usable[0]
        return best

    def require_interface(self, name: str) -> None:
        if name not in self.interfaces:
            raise RouteError(f"no interface {name}")

    def add(self, args: list[str]) -> str:
        match args:
            case [prefix, "via", gateway, "dev", device, *extra]:
                pass
            case _:
                raise RouteError("usage: add PREFIX via GATEWAY dev IFACE [metric N]")
        match extra:
            case []:
                metric = 0
            case ["metric", value] if value.isdigit():
                metric = int(value)
            case _:
                raise RouteError(f"bad option: {' '.join(extra)}")
        self.require_interface(device)
        hop = parse_address(gateway)
        if not self.interfaces[device].contains(hop):
            raise RouteError(f"gateway {gateway} is not on the {device} network")
        route = Route(Prefix.parse(prefix), hop, device, metric)
        self.insert(route)
        return f"added {route.prefix} {route.next_hop()}"

    def delete(self, args: list[str]) -> str:
        match args:
            case [text]:
                gateway = None
            case [text, "via", hop]:
                gateway = parse_address(hop)
            case _:
                raise RouteError("usage: del PREFIX [via GATEWAY]")
        prefix = Prefix.parse(text)
        node = self.trie.node_for(prefix)
        kept = [r for r in node.routes if gateway is not None and r.gateway != gateway] if node else []
        if node is None or len(kept) == len(node.routes):
            raise RouteError(f"no such route: {' '.join(args)}")
        removed = len(node.routes) - len(kept)
        node.routes = kept
        return f"removed {removed} route(s) to {prefix}"

    def iface(self, args: list[str]) -> str:
        if len(args) != 2:
            raise RouteError("usage: iface NAME ADDRESS/LEN")
        name, text = args
        if name in self.interfaces:
            raise RouteError(f"interface {name} already configured")
        prefix = Prefix.parse(text, strict=False)
        self.insert(Route(prefix, None, name))
        self.interfaces[name] = prefix
        return f"{name} is up on {prefix}"

    def set_state(self, args: list[str], up: bool) -> str:
        if len(args) != 1:
            raise RouteError("expected one interface name")
        name = args[0]
        self.require_interface(name)
        if up:
            self.disabled.discard(name)
        else:
            self.disabled.add(name)
        return f"{name} {'up' if up else 'down'}"

    def describe(self, address: int) -> str:
        route = self.lookup(address)
        if route is None:
            return f"{dotted(address)}: unreachable"
        return f"{dotted(address)}: {route.prefix} {route.next_hop()} dev {route.device}"

    def send(self, args: list[str]) -> str:
        if len(args) != 2 or not args[1].isdigit() or int(args[1]) > 255:
            raise RouteError("usage: send ADDRESS TTL (0-255)")
        address, ttl = parse_address(args[0]), int(args[1])
        if ttl <= 1:
            self.stats["expired"] += 1
            return f"{args[0]}: ttl expired"
        route = self.lookup(address)
        if route is None:
            self.stats["dropped"] += 1
            return f"{args[0]}: dropped, no route"
        self.stats[f"out:{route.device}"] += 1
        return f"{args[0]}: out {route.device} ttl={ttl - 1}"

    def table(self) -> str:
        lines = []
        for r in self.trie:
            flag = " (down)" if r.device in self.disabled else ""
            lines.append(f"{str(r.prefix):18} {r.next_hop():22} {r.device:6} {r.metric}{flag}")
        return "\n".join(lines) or "(no routes)"

    def aggregate(self) -> str:
        merged = 0
        # Longest prefixes first so that merged blocks can merge again.
        for length in range(32, 0, -1):
            for route in sorted((r for r in self.trie if r.prefix.length == length),
                                key=lambda r: r.prefix):
                if route.gateway is None:
                    continue
                node = self.trie.node_for(route.prefix)
                other = self.trie.node_for(route.prefix.sibling())
                if other is None or len(node.routes) != 1 or len(other.routes) != 1:
                    continue
                twin = other.routes[0]
                if replace(twin, prefix=route.prefix) != route:
                    continue
                parent = self.trie.node_for(route.prefix.parent())
                if parent.routes:
                    continue
                parent.routes = [replace(route, prefix=route.prefix.parent())]
                node.routes, other.routes = [], []
                merged += 1
        return f"aggregated {merged} pair(s)"

    def subnet(self, args: list[str]) -> str:
        if len(args) != 2 or not args[1].isdigit():
            raise RouteError("usage: subnet PREFIX NEWLEN")
        prefix, length = Prefix.parse(args[0]), int(args[1])
        if not prefix.length <= length <= min(32, prefix.length + 4):
            raise RouteError("new length must add between 0 and 4 bits")
        step = 1 << (32 - length)
        blocks = range(prefix.network, prefix.network + prefix.size, step)
        return "\n".join(
            f"  {dotted(start)}/{length}  .. {dotted(start + step - 1)}" for start in blocks
        )

    def counters(self) -> str:
        return ", ".join(f"{k}={v}" for k, v in sorted(self.stats.items())) or "no traffic"

    def run(self, command: str, args: list[str]) -> str:
        match command:
            case "add":
                return self.add(args)
            case "del":
                return self.delete(args)
            case "iface":
                return self.iface(args)
            case "up" | "down":
                return self.set_state(args, up=command == "up")
            case "lookup" if len(args) == 1:
                return self.describe(parse_address(args[0]))
            case "send":
                return self.send(args)
            case "subnet":
                return self.subnet(args)
            case "table" if not args:
                return self.table()
            case "aggregate" if not args:
                return self.aggregate()
            case "counters" if not args:
                return self.counters()
            case "lookup" | "table" | "aggregate" | "counters":
                raise RouteError(f"wrong number of arguments for {command}")
        raise RouteError(f"unknown command '{command}'")


def main() -> None:
    router = Router()
    for number, line in enumerate(sys.stdin, 1):
        match line.partition("#")[0].split():
            case [command, *args]:
                try:
                    print(router.run(command, args))
                except RouteError as error:
                    print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
