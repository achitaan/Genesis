"""Plan incremental builds over an in-memory source tree.

Commands:
    source NAME TEXT...             create a source file
    rule OUT [OUT...] : DEP... [| COST] declare how outputs are produced
    default TARGET...
    edit NAME TEXT...               change a source
    remove NAME                     delete a source
    build [-jN] [TARGET...]         bring targets up to date
    why TARGET                      explain what the next build would redo
    deps TARGET                     print the dependency tree
    clean

A rule reruns when the digest of its inputs changes. Its output digest ignores
comments ('//...') and extra spaces, so cosmetic edits stop propagating early.
"""

import hashlib
import heapq
import re
import sys
from graphlib import CycleError, TopologicalSorter


class BuildError(Exception):
    pass


def digest(*parts):
    h = hashlib.sha256()
    for part in parts:
        h.update(part.encode())
        h.update(b"\0")
    return h.hexdigest()[:10]


def normalise(text):
    return " ".join(re.sub(r"//.*", "", text).split())


class Rule:
    def __init__(self, outputs, deps, cost):
        self.outputs = outputs
        self.deps = deps
        self.cost = cost

    @property
    def label(self):
        return self.outputs[0]

    def signature(self, hashes):
        return digest(*self.outputs, *(f"{d}={hashes[d]}" for d in self.deps))


class Workspace:
    def __init__(self):
        self.sources = {}
        self.producers = {}
        self.defaults = []
        self.records = {}   # rule label -> (input signature, {output: digest})

    # ----- definitions -----

    def add_source(self, name, text):
        if name in self.producers:
            raise BuildError(f"{name} is already a rule output")
        if name in self.sources:
            raise BuildError(f"source {name} already exists")
        self.sources[name] = text

    def add_rule(self, spec):
        body, bar, cost_text = spec.partition("|")
        outputs, colon, deps = body.partition(":")
        outputs, deps = outputs.split(), deps.split()
        if not colon or not outputs:
            raise BuildError("rule needs 'OUT : DEP...'")
        cost = 1
        if bar:
            if not cost_text.strip().isdigit():
                raise BuildError("cost must be a whole number")
            cost = int(cost_text)
        for out in outputs:
            if out in self.producers or out in self.sources:
                raise BuildError(f"{out} is already defined")
        rule = Rule(tuple(outputs), tuple(dict.fromkeys(deps)), cost)
        for out in outputs:
            self.producers[out] = rule

    # ----- graph -----

    def graph(self, targets):
        """Map each needed rule to the set of rules it waits for."""
        graph = {}
        stack = [(t, None) for t in targets]
        while stack:
            name, wanted_by = stack.pop()
            rule = self.producers.get(name)
            if rule is None:
                if name not in self.sources:
                    context = f" needed by {wanted_by}" if wanted_by else ""
                    raise BuildError(f"no rule or source for '{name}'{context}")
                continue
            if rule in graph:
                continue
            graph[rule] = {self.producers[d] for d in rule.deps if d in self.producers}
            stack.extend((d, rule.label) for d in reversed(rule.deps))
        return graph

    def order(self, graph):
        sorter = TopologicalSorter()
        for rule in sorted(graph, key=lambda r: r.label):
            sorter.add(rule, *sorted(graph[rule], key=lambda r: r.label))
        try:
            return list(sorter.static_order())
        except CycleError as exc:
            names = " <- ".join(r.label for r in exc.args[1])
            raise BuildError(f"dependency cycle: {names}") from None

    def stale(self, targets):
        """Walk rules in order; yield (rule, reason, signature, outputs)."""
        hashes = {name: digest(text) for name, text in self.sources.items()}
        for rule in self.order(self.graph(targets)):
            signature = rule.signature(hashes)
            record = self.records.get(rule.label)
            if record and record[0] == signature:
                hashes.update(record[1])
                continue
            content = " ".join(
                normalise(self.sources[d]) if d in self.sources else hashes[d] for d in rule.deps
            )
            produced = {out: digest(out, content) for out in rule.outputs}
            if record is None:
                reason = "never built"
            elif produced == record[1]:
                reason = "inputs changed, output identical"
            else:
                reason = "inputs changed"
            hashes.update(produced)
            yield rule, reason, signature, produced

    # ----- execution -----

    def schedule(self, rules, jobs):
        """List scheduling by critical path; returns timeline and total time."""
        chosen = set(rules)
        waiting = {r: {self.producers[d] for d in r.deps if d in self.producers} & chosen for r in rules}
        users = {r: [u for u in rules if r in waiting[u]] for r in rules}
        height = {}
        for rule in reversed(rules):
            height[rule] = rule.cost + max((height[u] for u in users[rule]), default=0)
        ready = [(-height[r], r.label, r) for r in rules if not waiting[r]]
        heapq.heapify(ready)
        running, timeline, clock = [], [], 0
        free = list(range(jobs))
        while ready or running:
            while ready and free:
                _, label, rule = heapq.heappop(ready)
                worker = heapq.heappop(free)
                timeline.append((clock, worker, rule))
                heapq.heappush(running, (clock + rule.cost, label, worker, rule))
            clock, _, worker, done = heapq.heappop(running)
            heapq.heappush(free, worker)
            for user in users[done]:
                waiting[user].discard(done)
                if not waiting[user]:
                    heapq.heappush(ready, (-height[user], user.label, user))
        return timeline, clock, max(height.values(), default=0)

    def build(self, targets, jobs):
        pending = list(self.stale(targets))
        if not pending:
            print("  nothing to do")
            return
        reasons = {rule: reason for rule, reason, _, _ in pending}
        timeline, total, critical = self.schedule([p[0] for p in pending], jobs)
        for start, worker, rule in timeline:
            print(f"  [{start:>3}] w{worker} {' '.join(rule.outputs)}  ({reasons[rule]}, cost {rule.cost})")
        for rule, _, signature, produced in pending:
            self.records[rule.label] = (signature, produced)
        work = sum(p[0].cost for p in pending)
        print(f"  ran {len(pending)} rule(s): work {work}, time {total}, critical path {critical}")

    def tree(self, name, prefix="", seen=None):
        seen = set() if seen is None else seen
        rule = self.producers.get(name)
        if rule is None:
            return
        for index, dep in enumerate(rule.deps):
            last = index == len(rule.deps) - 1
            repeat = dep in seen and dep in self.producers
            mark = " (see above)" if repeat else ""
            missing = "" if dep in self.producers or dep in self.sources else " (missing)"
            print(f"  {prefix}{'`-' if last else '|-'} {dep}{mark}{missing}")
            if not repeat:
                seen.add(dep)
                self.tree(dep, prefix + ("   " if last else "|  "), seen)

    # ----- commands -----

    def execute(self, line):
        verb, _, rest = line.partition(" ")
        words = rest.split()
        if verb == "source" and words:
            self.add_source(words[0], rest.partition(" ")[2])
        elif verb == "rule":
            self.add_rule(rest)
        elif verb == "default" and words:
            self.defaults = words
        elif verb == "edit" and words:
            if words[0] not in self.sources:
                raise BuildError(f"{words[0]} is not a source")
            self.sources[words[0]] = rest.partition(" ")[2]
        elif verb == "remove" and len(words) == 1:
            if self.sources.pop(words[0], None) is None:
                raise BuildError(f"{words[0]} is not a source")
        elif verb == "build":
            jobs = 1
            if words and words[0].startswith("-j"):
                flag = words.pop(0)[2:]
                if not flag.isdigit() or not 1 <= int(flag) <= 64:
                    raise BuildError("-j needs a number from 1 to 64")
                jobs = int(flag)
            targets = words or self.defaults
            if not targets:
                raise BuildError("no target and no default")
            print(f"> build {' '.join(targets)} (-j{jobs})")
            self.build(targets, jobs)
        elif verb == "why" and len(words) == 1:
            print(f"> why {words[0]}")
            found = False
            for rule, reason, _, _ in self.stale(words):
                record = self.records.get(rule.label)
                print(f"  {rule.label}: {reason}")
                if record:
                    print(f"      signature was {record[0]}")
                found = True
            if not found:
                print("  up to date")
        elif verb == "deps" and len(words) == 1:
            self.graph(words)
            print(f"> deps {words[0]}")
            self.tree(words[0])
        elif verb == "clean" and not words:
            print(f"> clean: forgot {len(self.records)} result(s)")
            self.records.clear()
        else:
            raise BuildError(f"bad command: {line}")


def main():
    workspace = Workspace()
    for number, line in enumerate(sys.stdin, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            workspace.execute(line)
        except BuildError as exc:
            print(f"line {number}: {exc}")


if __name__ == "__main__":
    main()
