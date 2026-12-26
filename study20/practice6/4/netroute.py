"""Link-state routing on a small IPv4 network.

The input has a topology section followed by queries:

    router NAME INTERFACE/PREFIX...      a router and its interfaces
    link A B COST                        a two-way link between routers
    static NAME PREFIX via OTHER         a hand-written route at one router
    static NAME PREFIX drop              a black hole

    table NAME                           the forwarding table
    trace NAME ADDRESS [TTL]             follow a packet hop by hop
    fail A B  /  restore A B             change a link and recompute
    critical                             links and routers whose loss splits the network
    backbone                             cheapest set of links that connects everything
    summary NAME                         aggregate the connected networks of a router
"""
from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from heapq import heappop, heappush
from ipaddress import (
    AddressValueError,
    IPv4Address,
    IPv4Interface,
    IPv4Network,
    NetmaskValueError,
    collapse_addresses,
)
from typing import Iterable, Iterator, NamedTuple, Optional


class ConfigError(Exception):
    """A line that cannot be carried out."""


class Route(NamedTuple):
    network: IPv4Network
    origin: str             # C connected, S static, O computed
    cost: int
    next_hop: Optional[str]  # None means "delivered here" or "dropped"

    def describe(self) -> str:
        if self.origin == "C":
            action = "directly connected"
        elif self.next_hop is None:
            action = "drop"
        else:
            action = f"via {self.next_hop}"
        return f"{self.origin} {str(self.network):<18} [{self.cost:>3}] {action}"


# Lower wins when two sources offer the same prefix.
PREFERENCE = {"C": 0, "S": 1, "O": 2}


class ForwardingTable:
    """Longest-prefix match over a binary trie."""

    class _Node:
        __slots__ = ("children", "route")

        def __init__(self) -> None:
            self.children: list[Optional[ForwardingTable._Node]] = [None, None]
            self.route: Optional[Route] = None

    def __init__(self) -> None:
        self._root = self._Node()

    def add(self, route: Route) -> None:
        bits = int(route.network.network_address)
        node = self._root
        for depth in range(route.network.prefixlen):
            bit = bits >> (31 - depth) & 1
            child = node.children[bit]
            if child is None:
                child = node.children[bit] = self._Node()
            node = child
        if node.route is None or self._rank(route) < self._rank(node.route):
            node.route = route

    @staticmethod
    def _rank(route: Route) -> tuple[int, int]:
        return PREFERENCE[route.origin], route.cost

    def lookup(self, address: IPv4Address) -> Optional[Route]:
        node = self._root
        best = node.route
        for shift in range(31, -1, -1):
            child = node.children[int(address) >> shift & 1]
            if child is None:
                break
            node = child
            best = node.route or best
        return best

    def __iter__(self) -> Iterator[Route]:
        stack = [self._root]
        while stack:
            node = stack.pop()
            if node.route:
                yield node.route
            stack.extend(child for child in reversed(node.children) if child)


@dataclass
class Router:
    name: str
    interfaces: list[IPv4Interface]
    statics: list[Route] = field(default_factory=list)
    table: ForwardingTable = field(default_factory=ForwardingTable)

    @property
    def networks(self) -> list[IPv4Network]:
        return [interface.network for interface in self.interfaces]

    def owns(self, address: IPv4Address) -> bool:
        return any(address == interface.ip for interface in self.interfaces)


@dataclass
class Link:
    a: str
    b: str
    cost: int
    up: bool = True

    def __str__(self) -> str:
        return f"{self.a}-{self.b}"


class Network:
    def __init__(self) -> None:
        self.routers: dict[str, Router] = {}
        self.links: dict[frozenset[str], Link] = {}
        self._stale = True

    # Topology

    def router(self, name: str) -> Router:
        if name not in self.routers:
            raise ConfigError(f"unknown router {name}")
        return self.routers[name]

    def add_router(self, name: str, interfaces: Iterable[IPv4Interface]) -> None:
        if name in self.routers:
            raise ConfigError(f"router {name} already exists")
        accepted = list(interfaces)
        for interface in accepted:
            for other in self.routers.values():
                if other.owns(interface.ip):
                    raise ConfigError(f"{interface.ip} already belongs to {other.name}")
        self.routers[name] = Router(name, accepted)
        self._stale = True

    def add_link(self, a: str, b: str, cost: int) -> None:
        self.router(a), self.router(b)
        if a == b:
            raise ConfigError("a link needs two different routers")
        if cost < 1:
            raise ConfigError("cost must be positive")
        self.links[frozenset((a, b))] = Link(a, b, cost)
        self._stale = True

    def add_static(self, name: str, network: IPv4Network, via: Optional[str]) -> None:
        router = self.router(name)
        if via is not None and frozenset((name, via)) not in self.links:
            raise ConfigError(f"{via} is not a neighbour of {name}")
        router.statics.append(Route(network, "S", 1, via))
        self._stale = True

    def set_state(self, a: str, b: str, up: bool) -> None:
        link = self.links.get(frozenset((a, b)))
        if link is None:
            raise ConfigError(f"no link between {a} and {b}")
        if link.up == up:
            raise ConfigError(f"link {link} is already {'up' if up else 'down'}")
        link.up = up
        self._stale = True

    def neighbours(self) -> dict[str, dict[str, int]]:
        graph: dict[str, dict[str, int]] = {name: {} for name in self.routers}
        for link in self.links.values():
            if link.up:
                graph[link.a][link.b] = graph[link.b][link.a] = link.cost
        return graph

    # Routing

    def shortest_paths(self, source: str) -> dict[str, tuple[int, str]]:
        """Dijkstra: router -> (cost, first hop); ties go to the smaller name."""
        graph = self.neighbours()
        done: dict[str, tuple[int, str]] = {}
        heap: list[tuple[int, str, str]] = [(0, "", source)]
        while heap:
            cost, hop, name = heappop(heap)
            if name in done:
                continue
            done[name] = cost, hop
            for other, weight in graph[name].items():
                if other not in done:
                    heappush(heap, (cost + weight, hop or other, other))
        return done

    def converge(self) -> None:
        if not self._stale:
            return
        for router in self.routers.values():
            table = ForwardingTable()
            for name, (cost, hop) in self.shortest_paths(router.name).items():
                for network in self.routers[name].networks:
                    if name == router.name:
                        table.add(Route(network, "C", 0, None))
                    else:
                        table.add(Route(network, "O", cost, hop))
            for route in router.statics:
                if route.next_hop is None or self.links[
                        frozenset((router.name, route.next_hop))].up:
                    table.add(route)
            router.table = table
        self._stale = False

    def trace(self, start: str, address: IPv4Address, ttl: int) -> Iterator[str]:
        self.converge()
        router = self.router(start)
        while True:
            if router.owns(address):
                yield f"{router.name}: reached its own interface"
                return
            route = router.table.lookup(address)
            if route is None:
                yield f"{router.name}: no route to host"
                return
            if route.origin == "C":
                yield f"{router.name}: delivered on {route.network}"
                return
            if route.next_hop is None:
                yield f"{router.name}: dropped by {route.network}"
                return
            ttl -= 1
            if ttl <= 0:
                yield f"{router.name}: time to live exceeded"
                return
            yield f"{router.name}: {route.network} -> {route.next_hop}"
            router = self.routers[route.next_hop]

    # Analysis

    def critical(self) -> tuple[list[str], list[str]]:
        """Bridges and articulation points, from one depth-first search."""
        graph = self.neighbours()
        order: dict[str, int] = {}
        low: dict[str, int] = {}
        bridges: list[str] = []
        cuts: set[str] = set()

        def visit(node: str, parent: Optional[str]) -> None:
            order[node] = low[node] = len(order)
            children = 0
            for other in sorted(graph[node]):
                if other == parent:
                    continue
                if other in order:
                    low[node] = min(low[node], order[other])
                    continue
                children += 1
                visit(other, node)
                low[node] = min(low[node], low[other])
                if low[other] > order[node]:
                    bridges.append("-".join(sorted((node, other))))
                if parent is not None and low[other] >= order[node]:
                    cuts.add(node)
            if parent is None and children > 1:
                cuts.add(node)

        for name in sorted(graph):
            if name not in order:
                visit(name, None)
        return sorted(bridges), sorted(cuts)

    def backbone(self) -> tuple[list[Link], int]:
        """Kruskal's algorithm; also returns the number of separate parts."""
        leader = {name: name for name in self.routers}

        def find(name: str) -> str:
            while leader[name] != name:
                leader[name] = leader[leader[name]]
                name = leader[name]
            return name

        chosen = []
        live = (link for link in self.links.values() if link.up)
        for link in sorted(live, key=lambda link: (link.cost, str(link))):
            a, b = find(link.a), find(link.b)
            if a != b:
                leader[a] = b
                chosen.append(link)
        return chosen, len(self.routers) - len(chosen)


def parse_network(text: str) -> IPv4Network:
    try:
        return IPv4Network("0.0.0.0/0" if text == "default" else text)
    except ValueError as error:
        raise ConfigError(str(error)) from None


def parse_count(text: str) -> int:
    if not text.isdecimal():
        raise ConfigError(f"{text!r} is not a number")
    return int(text)


def execute(net: Network, words: list[str]) -> Iterator[str]:
    match words:
        case ["router", name, _, *_]:
            try:
                net.add_router(name, [IPv4Interface(text) for text in words[2:]])
            except (AddressValueError, NetmaskValueError) as error:
                raise ConfigError(str(error)) from None
        case ["link", a, b, cost]:
            net.add_link(a, b, parse_count(cost))
        case ["static", name, prefix, "via", other]:
            net.add_static(name, parse_network(prefix), other)
        case ["static", name, prefix, "drop"]:
            net.add_static(name, parse_network(prefix), None)
        case ["fail" | "restore" as action, a, b]:
            net.set_state(a, b, action == "restore")
        case ["table", name]:
            net.converge()
            for route in net.router(name).table:
                yield route.describe()
        case ["trace", name, target, *rest] if len(rest) < 2:
            try:
                address = IPv4Address(target)
            except AddressValueError as error:
                raise ConfigError(str(error)) from None
            yield from net.trace(name, address, parse_count(rest[0]) if rest else 16)
        case ["critical"]:
            bridges, cuts = net.critical()
            yield f"links: {', '.join(bridges) or 'none'}"
            yield f"routers: {', '.join(cuts) or 'none'}"
        case ["backbone"]:
            links, parts = net.backbone()
            yield ", ".join(f"{link} ({link.cost})" for link in links) or "no links"
            yield f"total {sum(link.cost for link in links)}, {parts} part(s)"
        case ["summary", name]:
            merged = collapse_addresses(net.router(name).networks)
            by_size: dict[int, list[str]] = defaultdict(list)
            for network in merged:
                by_size[network.num_addresses].append(str(network))
            for size in sorted(by_size, reverse=True):
                yield f"{size:>6} addresses: {' '.join(by_size[size])}"
        case _:
            raise ConfigError("cannot understand this line")


def main() -> None:
    net = Network()
    silent = {"router", "link", "static"}
    for number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        if words[0] not in silent:
            print("*", *words)
        try:
            for text in execute(net, words):
                print("   ", text)
        except ConfigError as error:
            print(f"    line {number}: {error}")


if __name__ == "__main__":
    main()
