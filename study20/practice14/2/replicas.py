"""Simulation of replicated data types on nodes that sync when they can.

Every node keeps its own copy of a set of named objects. Edits are local; a
sync ships the operations the other side has not seen. Whatever the order of
syncs, nodes that have seen the same operations hold the same values.

Commands:

    node NAME [NAME ...]             create nodes
    object NAME counter|register|set|text
    at NODE OBJECT ACTION [ARGS]     edit locally; the actions are
                                       counter:  add N
                                       register: write VALUE
                                       set:      add ITEM, remove ITEM
                                       text:     insert POS STRING, delete POS COUNT
    sync A -> B | sync A <-> B       deliver missing operations
    cut A B | heal A B               break or repair a link
    gossip                           sync over all working links until nothing changes
    show [OBJECT]                    print the values held by each node
    log NODE                         print the operations a node has seen
    status                           version vectors and convergence
"""

import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from itertools import combinations


class SimulationError(Exception):
    pass


@dataclass(frozen=True, order=True)
class Stamp:
    """A Lamport timestamp; the node name breaks ties."""

    time: int
    node: str

    def __str__(self) -> str:
        return f"{self.time}@{self.node}"


@dataclass(frozen=True)
class Operation:
    stamp: Stamp
    sequence: int  # position among the operations made by the same node
    target: str
    action: str
    payload: tuple[Hashable, ...]

    def __str__(self) -> str:
        shown = " ".join(_show(item) for item in self.payload)
        return f"[{self.stamp}] {self.target}.{self.action} {shown}".rstrip()


def _show(item: object) -> str:
    if isinstance(item, tuple):
        return "{" + ",".join(map(str, item)) + "}"
    return "start" if item is None else str(item)


# --- replicated types ------------------------------------------------------


class Replicated(ABC):
    """One node's copy of an object.

    `prepare` turns a user's edit into operation payloads using the local
    state; `apply` integrates an operation, local or remote.
    """

    @abstractmethod
    def prepare(self, action: str, args: list[str]) -> list[tuple[str, tuple]]: ...

    @abstractmethod
    def apply(self, operation: Operation) -> None: ...

    @abstractmethod
    def value(self) -> str: ...


class Counter(Replicated):
    def __init__(self) -> None:
        self.total = 0

    def prepare(self, action: str, args: list[str]) -> list[tuple[str, tuple]]:
        match action, args:
            case "add", [amount]:
                return [("add", (parse_int(amount),))]
        raise SimulationError("a counter supports: add N")

    def apply(self, operation: Operation) -> None:
        [amount] = operation.payload
        self.total += amount

    def value(self) -> str:
        return str(self.total)


class Register(Replicated):
    """Last writer wins."""

    def __init__(self) -> None:
        self.current: str | None = None
        self.written = Stamp(0, "")

    def prepare(self, action: str, args: list[str]) -> list[tuple[str, tuple]]:
        if action != "write" or not args:
            raise SimulationError("a register supports: write VALUE")
        return [("write", (" ".join(args),))]

    def apply(self, operation: Operation) -> None:
        if operation.stamp > self.written:
            [self.current] = operation.payload
            self.written = operation.stamp

    def value(self) -> str:
        return "(unset)" if self.current is None else f"'{self.current}'"


class ObservedRemoveSet(Replicated):
    """A remove only cancels the adds its node had seen, so a concurrent add wins."""

    def __init__(self) -> None:
        self.tags: dict[str, set[Stamp]] = {}

    def prepare(self, action: str, args: list[str]) -> list[tuple[str, tuple]]:
        match action, args:
            case "add", [item]:
                return [("add", (item,))]
            case "remove", [item]:
                if item not in self.tags:
                    raise SimulationError(f"'{item}' is not in the set here")
                return [("remove", (item, tuple(sorted(self.tags[item]))))]
        raise SimulationError("a set supports: add ITEM, remove ITEM")

    def apply(self, operation: Operation) -> None:
        if operation.action == "add":
            [item] = operation.payload
            self.tags.setdefault(item, set()).add(operation.stamp)
        else:
            item, cancelled = operation.payload
            remaining = self.tags.pop(item, set()) - set(cancelled)
            if remaining:
                self.tags[item] = remaining

    def value(self) -> str:
        return "{" + ", ".join(sorted(self.tags)) + "}"


@dataclass
class Character:
    id: Stamp
    symbol: str
    deleted: bool = False


class Text(Replicated):
    """A replicated growable array: characters linked to their left neighbour."""

    def __init__(self) -> None:
        self.characters: list[Character] = []

    def prepare(self, action: str, args: list[str]) -> list[tuple[str, tuple]]:
        visible = [char for char in self.characters if not char.deleted]
        match action, args:
            case "insert", [position, *words] if words:
                at = self._position(position, len(visible))
                left = visible[at - 1].id if at else None
                return [("insert", (left, " ".join(words)))]
            case "delete", [position, count]:
                at = self._position(position, len(visible))
                doomed = visible[at:at + max(0, parse_int(count))]
                if not doomed:
                    raise SimulationError("nothing to delete there")
                return [("delete", tuple(char.id for char in doomed))]
        raise SimulationError("a text supports: insert POS STRING, delete POS COUNT")

    def apply(self, operation: Operation) -> None:
        if operation.action == "delete":
            for char in self.characters:
                if char.id in operation.payload:
                    char.deleted = True
            return
        left, string = operation.payload
        index = 0 if left is None else self._index_of(left) + 1
        for offset, symbol in enumerate(string):
            char = Character(Stamp(operation.stamp.time + offset, operation.stamp.node), symbol)
            # Skip concurrent insertions at the same spot that are newer.
            while index < len(self.characters) and self.characters[index].id > char.id:
                index += 1
            self.characters.insert(index, char)
            index += 1

    def value(self) -> str:
        return '"' + "".join(c.symbol for c in self.characters if not c.deleted) + '"'

    def _index_of(self, id_: Stamp) -> int:
        return next(i for i, char in enumerate(self.characters) if char.id == id_)

    @staticmethod
    def _position(text: str, length: int) -> int:
        position = parse_int(text)
        if not 0 <= position <= length:
            raise SimulationError(f"position {position} is outside 0..{length}")
        return position


TYPES: dict[str, type[Replicated]] = {
    "counter": Counter,
    "register": Register,
    "set": ObservedRemoveSet,
    "text": Text,
}


# --- nodes and network -----------------------------------------------------


@dataclass
class Node:
    name: str
    objects: dict[str, Replicated] = field(default_factory=dict)
    history: list[Operation] = field(default_factory=list)
    seen: dict[str, int] = field(default_factory=dict)  # version vector
    clock: int = 0

    def edit(self, target: str, action: str, args: list[str]) -> None:
        for kind, payload in self.objects[target].prepare(action, args):
            stamp = Stamp(self.clock + 1, self.name)
            sequence = self.seen.get(self.name, 0) + 1
            self.receive(Operation(stamp, sequence, target, kind, payload))

    def receive(self, operation: Operation) -> None:
        self.objects[operation.target].apply(operation)
        self.history.append(operation)
        self.seen[operation.stamp.node] = operation.sequence
        self.clock = max(self.clock, operation.stamp.time + self._ticks(operation) - 1)

    def missing_from(self, other: "Node") -> list[Operation]:
        """Operations this node has and the other lacks, in causal order."""
        return [op for op in self.history if op.sequence > other.seen.get(op.stamp.node, 0)]

    @staticmethod
    def _ticks(operation: Operation) -> int:
        """Inserted strings use up one timestamp per character."""
        return len(operation.payload[1]) if operation.action == "insert" else 1


class Network:
    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.object_types: dict[str, type[Replicated]] = {}
        self.broken: set[frozenset[str]] = set()

    def add_node(self, name: str) -> None:
        if name in self.nodes:
            raise SimulationError(f"node {name} already exists")
        node = Node(name)
        for object_name, kind in self.object_types.items():
            node.objects[object_name] = kind()
        self.nodes[name] = node

    def add_object(self, name: str, kind: str) -> None:
        if name in self.object_types:
            raise SimulationError(f"object {name} already exists")
        if kind not in TYPES:
            raise SimulationError(f"unknown type {kind}, expected one of {', '.join(TYPES)}")
        self.object_types[name] = TYPES[kind]
        for node in self.nodes.values():
            node.objects[name] = TYPES[kind]()

    def node(self, name: str) -> Node:
        if name not in self.nodes:
            raise SimulationError(f"unknown node {name}")
        return self.nodes[name]

    def link(self, first: str, second: str) -> frozenset[str]:
        ends = frozenset((self.node(first).name, self.node(second).name))
        if len(ends) == 1:
            raise SimulationError("a link needs two different nodes")
        return ends

    def deliver(self, source: str, target: str) -> int:
        if self.link(source, target) in self.broken:
            raise SimulationError(f"link between {source} and {target} is down")
        sender, receiver = self.nodes[source], self.nodes[target]
        operations = sender.missing_from(receiver)
        for operation in operations:
            receiver.receive(operation)
        return len(operations)

    def gossip(self) -> tuple[int, int]:
        """Sync all working links repeatedly; return (rounds, deliveries)."""
        rounds = total = 0
        while True:
            delivered = sum(
                self.deliver(a, b) + self.deliver(b, a)
                for a, b in combinations(self.nodes, 2)
                if frozenset((a, b)) not in self.broken
            )
            if not delivered:
                return rounds, total
            rounds += 1
            total += delivered

    def groups(self) -> list[list[str]]:
        """Nodes grouped by identical knowledge."""
        by_version: dict[frozenset, list[str]] = {}
        for node in self.nodes.values():
            by_version.setdefault(frozenset(node.seen.items()), []).append(node.name)
        return list(by_version.values())


# --- commands --------------------------------------------------------------


class Session:
    def __init__(self) -> None:
        self.network = Network()
        self.commands: dict[str, Callable[[list[str]], None]] = {
            "node": self.add_nodes,
            "object": self.add_object,
            "at": self.edit,
            "sync": self.sync,
            "cut": self.cut,
            "heal": self.heal,
            "gossip": self.gossip,
            "show": self.show,
            "log": self.log,
            "status": self.status,
        }

    def execute(self, line: str) -> None:
        name, *args = line.split()
        if name not in self.commands:
            raise SimulationError(f"unknown command {name}")
        self.commands[name](args)

    def add_nodes(self, args: list[str]) -> None:
        for name in args:
            self.network.add_node(name)

    def add_object(self, args: list[str]) -> None:
        name, kind = expect(args, 2, "object NAME TYPE")
        self.network.add_object(name, kind)

    def edit(self, args: list[str]) -> None:
        if len(args) < 3:
            raise SimulationError("usage: at NODE OBJECT ACTION [ARGS]")
        node_name, target, action, *rest = args
        node = self.network.node(node_name)
        if target not in node.objects:
            raise SimulationError(f"unknown object {target}")
        node.edit(target, action, rest)
        print(f"{node_name}: {target} = {node.objects[target].value()}")

    def sync(self, args: list[str]) -> None:
        first, arrow, second = expect(args, 3, "sync A -> B or sync A <-> B")
        if arrow not in ("->", "<->"):
            raise SimulationError(f"bad arrow {arrow}")
        sent = self.network.deliver(first, second)
        print(f"{first} -> {second}: {sent} operation(s)")
        if arrow == "<->":
            sent = self.network.deliver(second, first)
            print(f"{second} -> {first}: {sent} operation(s)")

    def cut(self, args: list[str]) -> None:
        link = self.network.link(*expect(args, 2, "cut A B"))
        self.network.broken.add(link)

    def heal(self, args: list[str]) -> None:
        link = self.network.link(*expect(args, 2, "heal A B"))
        if link not in self.network.broken:
            raise SimulationError("that link is not broken")
        self.network.broken.remove(link)

    def gossip(self, args: list[str]) -> None:
        rounds, delivered = self.network.gossip()
        print(f"gossip: {delivered} deliveries in {rounds} round(s)")

    def show(self, args: list[str]) -> None:
        names = args or list(self.network.object_types)
        for name in names:
            if name not in self.network.object_types:
                raise SimulationError(f"unknown object {name}")
            holders: dict[str, list[str]] = {}
            for node in self.network.nodes.values():
                holders.setdefault(node.objects[name].value(), []).append(node.name)
            if len(holders) == 1:
                print(f"{name}: {next(iter(holders))}")
                continue
            print(f"{name}: differs")
            for value, nodes in holders.items():
                print(f"  {','.join(nodes)}: {value}")

    def log(self, args: list[str]) -> None:
        [name] = expect(args, 1, "log NODE")
        print(f"log of {name}:")
        for operation in self.network.node(name).history:
            print(f"  {operation}")

    def status(self, args: list[str]) -> None:
        for node in self.network.nodes.values():
            vector = " ".join(f"{name}:{count}" for name, count in sorted(node.seen.items()))
            print(f"{node.name}: clock {node.clock}, seen {vector or 'nothing'}")
        for link in sorted(sorted(link) for link in self.network.broken):
            print(f"down: {' - '.join(link)}")
        groups = self.network.groups()
        if len(groups) <= 1:
            print("all nodes agree")
        else:
            print("diverged: " + " | ".join(",".join(group) for group in groups))


def expect(args: list[str], count: int, usage: str) -> list[str]:
    if len(args) != count:
        raise SimulationError(f"usage: {usage}")
    return args


def parse_int(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise SimulationError(f"'{text}' is not a whole number") from None


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            session.execute(line)
        except SimulationError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
