"""Interactive-style shell for studying flow in pipe networks.

Type 'help' in the input for the list of commands.
"""

import cmd
import sys
from collections import deque


class NetworkError(Exception):
    pass


class FlowNetwork:
    """Directed graph with integer capacities; parallel pipes are merged."""

    def __init__(self):
        self.capacity = {}

    @property
    def nodes(self):
        return sorted({node for pipe in self.capacity for node in pipe})

    def add(self, start, end, capacity):
        if start == end:
            raise NetworkError("a pipe must join two different nodes")
        self.capacity[start, end] = self.capacity.get((start, end), 0) + capacity

    def remove(self, start, end):
        if (start, end) not in self.capacity:
            raise NetworkError(f"there is no pipe from {start} to {end}")
        del self.capacity[start, end]

    def solve(self, source, sink):
        for node in (source, sink):
            if node not in self.nodes:
                raise NetworkError(f"unknown node {node}")
        if source == sink:
            raise NetworkError("source and sink must differ")
        return Flow(self.capacity, source, sink)


class Flow:
    """A maximum flow, found with the Edmonds-Karp algorithm."""

    def __init__(self, capacity, source, sink):
        self.capacity = dict(capacity)
        self.source = source
        self.sink = sink
        self.residual = {}
        for (start, end), size in sorted(capacity.items()):
            self.residual.setdefault(start, {})[end] = size
        for start, end in sorted(capacity):
            self.residual.setdefault(end, {}).setdefault(start, 0)
        self.value = 0
        while path := self._augmenting_path():
            self._push(path)

    def _search(self):
        """Breadth-first search; return the parent of every reachable node."""
        parents = {self.source: None}
        queue = deque([self.source])
        while queue:
            node = queue.popleft()
            for neighbour, spare in self.residual[node].items():
                if spare > 0 and neighbour not in parents:
                    parents[neighbour] = node
                    queue.append(neighbour)
        return parents

    def _augmenting_path(self):
        parents = self._search()
        if self.sink not in parents:
            return None
        path = [self.sink]
        while path[-1] != self.source:
            path.append(parents[path[-1]])
        path.reverse()
        return list(zip(path, path[1:]))

    def _push(self, path):
        amount = min(self.residual[a][b] for a, b in path)
        for a, b in path:
            self.residual[a][b] -= amount
            self.residual[b][a] += amount
        self.value += amount

    def through(self, start, end):
        """Net flow along a pipe, never negative."""
        size = self.capacity[start, end]
        return max(0, size - self.residual[start][end])

    def used(self):
        flows = {pipe: self.through(*pipe) for pipe in sorted(self.capacity)}
        return {pipe: amount for pipe, amount in flows.items() if amount}

    def cut(self):
        """The source side of a minimum cut and the pipes that cross it."""
        side = set(self._search())
        crossing = [(a, b) for a, b in sorted(self.capacity) if a in side and b not in side]
        return sorted(side), crossing

    def routes(self):
        """Split the flow into paths, each with the amount it carries."""
        remaining = self.used()
        while True:
            path = self._follow(remaining)
            if path is None:
                return
            amount = min(remaining[pipe] for pipe in path)
            for pipe in path:
                remaining[pipe] -= amount
            yield [self.source, *(end for _, end in path)], amount

    def _follow(self, remaining):
        outgoing = {}
        for (start, end), amount in remaining.items():
            if amount:
                outgoing.setdefault(start, []).append(end)
        parents = {self.source: None}
        queue = deque([self.source])
        while queue:
            node = queue.popleft()
            for following in outgoing.get(node, ()):
                if following not in parents:
                    parents[following] = node
                    queue.append(following)
        if self.sink not in parents:
            return None
        path, node = [], self.sink
        while node != self.source:
            path.append((parents[node], node))
            node = parents[node]
        return path[::-1]


class FlowShell(cmd.Cmd):
    prompt = ""
    use_rawinput = False
    doc_header = "Commands (help COMMAND explains one):"

    def __init__(self):
        super().__init__(stdin=sys.stdin, stdout=sys.stdout)
        self.network = FlowNetwork()
        self.line_number = 0

    # --- shell plumbing ---

    def precmd(self, line):
        self.line_number += 1
        return line.partition("#")[0].strip()

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except NetworkError as error:
            self.complain(error)
            return False

    def emptyline(self):
        """Do nothing (the default would repeat the last command)."""

    def default(self, line):
        if line == "EOF":
            return True
        self.complain(f"unknown command '{line.split()[0]}'")
        return False

    def complain(self, problem):
        print(f"line {self.line_number}: {problem}")

    @staticmethod
    def words(arg, count, usage):
        words = arg.split()
        if len(words) != count:
            raise NetworkError(f"usage: {usage}")
        return words

    @staticmethod
    def amount(text):
        if not text.isdecimal() or int(text) == 0:
            raise NetworkError(f"capacity must be a positive whole number, not '{text}'")
        return int(text)

    def solve(self, arg, command):
        source, sink = self.words(arg, 2, f"{command} SOURCE SINK")
        return self.network.solve(source, sink)

    # --- commands ---

    def do_pipe(self, arg):
        """pipe FROM TO CAPACITY: add a one-way pipe (or widen an existing one)"""
        start, end, size = self.words(arg, 3, "pipe FROM TO CAPACITY")
        self.network.add(start, end, self.amount(size))

    def do_main(self, arg):
        """main CAPACITY NODE NODE...: lay a chain of two-way pipes"""
        size, *nodes = arg.split() or [""]
        if len(nodes) < 2:
            raise NetworkError("usage: main CAPACITY NODE NODE...")
        capacity = self.amount(size)
        if any(a == b for a, b in zip(nodes, nodes[1:])):
            raise NetworkError("a main cannot visit the same node twice in a row")
        for a, b in zip(nodes, nodes[1:]):
            self.network.add(a, b, capacity)
            self.network.add(b, a, capacity)

    def do_remove(self, arg):
        """remove FROM TO: take a pipe out"""
        start, end = self.words(arg, 2, "remove FROM TO")
        self.network.remove(start, end)
        print(f"removed {start} -> {end}")

    def do_show(self, arg):
        """show: list all pipes"""
        self.words(arg, 0, "show")
        pipes = self.network.capacity
        print(f"{len(self.network.nodes)} nodes, {len(pipes)} pipes")
        for (start, end), size in sorted(pipes.items()):
            print(f"  {start} -> {end}  {size}")

    def do_maxflow(self, arg):
        """maxflow SOURCE SINK: greatest flow and how each pipe is used"""
        flow = self.solve(arg, "maxflow")
        print(f"maximum flow {flow.source} to {flow.sink}: {flow.value}")
        for (start, end), amount in flow.used().items():
            size = flow.capacity[start, end]
            print(f"  {start} -> {end}  {amount}/{size}{'  full' if amount == size else ''}")

    def do_mincut(self, arg):
        """mincut SOURCE SINK: the bottleneck that limits the flow"""
        flow = self.solve(arg, "mincut")
        side, crossing = flow.cut()
        print(f"minimum cut {flow.value}, on the source side: {', '.join(side)}")
        for start, end in crossing:
            print(f"  {start} -> {end}  {flow.capacity[start, end]}")

    def do_routes(self, arg):
        """routes SOURCE SINK: split the maximum flow into separate paths"""
        flow = self.solve(arg, "routes")
        if not flow.value:
            print(f"nothing can flow from {flow.source} to {flow.sink}")
        for path, amount in flow.routes():
            print(f"  {amount:>3} along {' > '.join(path)}")

    def do_critical(self, arg):
        """critical SOURCE SINK: how much flow is lost if a pipe breaks"""
        flow = self.solve(arg, "critical")
        losses = []
        for pipe in flow.used():
            others = {p: size for p, size in flow.capacity.items() if p != pipe}
            # Zero capacity keeps both ends known to the solver.
            loss = flow.value - Flow(others | {pipe: 0}, flow.source, flow.sink).value
            if loss:
                losses.append((-loss, pipe))
        print(f"{len(losses)} critical pipes from {flow.source} to {flow.sink}")
        for loss, (start, end) in sorted(losses):
            print(f"  {start} -> {end}  loses {-loss} of {flow.value}")

    def do_clear(self, arg):
        """clear: start again with an empty network"""
        self.words(arg, 0, "clear")
        self.network = FlowNetwork()
        print("network cleared")


if __name__ == "__main__":
    FlowShell().cmdloop()
