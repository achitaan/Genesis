"""Simulate a replicated key-value store with quorums and vector clocks.

    cluster NODE NODE ...            create replicas
    config n=3 r=2 w=2               replication factor and quorum sizes
    put COORD KEY VALUE [ctx=TAG]    write; ctx=TAG uses the clock saved by a get
    get COORD KEY [as TAG]           read with read repair
    del COORD KEY [ctx=TAG]          write a tombstone
    crash NODE / restart NODE
    partition A,B | C,D              split the network
    heal
    sync                             anti-entropy between reachable replicas
    show [KEY]
"""

import sys
from hashlib import md5


class Refused(Exception):
    pass


def merge_clocks(*clocks):
    merged = {}
    for clock in clocks:
        for node, count in clock.items():
            merged[node] = max(count, merged.get(node, 0))
    return merged


def descends(a, b):
    """True if clock a has seen everything in clock b."""
    return all(a.get(node, 0) >= count for node, count in b.items())


def fmt_clock(clock):
    return "{" + ",".join(f"{n}:{c}" for n, c in sorted(clock.items())) + "}"


def reconcile(versions):
    """Drop versions that another version has superseded; keep true siblings."""
    survivors = []
    for value, clock in versions:
        if any(descends(other, clock) and other != clock for _, other in versions):
            continue
        if (value, clock) not in survivors:
            survivors.append((value, clock))
    return sorted(survivors, key=lambda v: (v[0] is None, v[0] or "", sorted(v[1].items())))


def fmt_value(value):
    return "<deleted>" if value is None else value


class Replica:
    def __init__(self, name):
        self.name = name
        self.up = True
        self.data = {}    # key -> list of (value, clock)
        self.hints = []   # (intended owner, key, version)

    def absorb(self, key, versions):
        before = self.data.get(key, [])
        after = reconcile(before + list(versions))
        self.data[key] = after
        return after != before


class Store:
    def __init__(self):
        self.nodes = {}
        self.group = {}
        self.n, self.r, self.w = 3, 2, 2
        self.contexts = {}
        self.stats = dict.fromkeys(("writes", "reads", "failed", "repairs", "handoffs", "conflicts"), 0)

    # ----- topology -----

    def node(self, name):
        if name not in self.nodes:
            raise Refused(f"no such node: {name}")
        return self.nodes[name]

    def reachable(self, a, b):
        return self.nodes[b].up and self.group[a] == self.group[b]

    def preference_list(self, key):
        """All nodes in ring order starting at the key's position."""
        def position(text):
            return int(md5(text.encode()).hexdigest()[:8], 16)

        ring = sorted(self.nodes, key=position)
        start = next((i for i, name in enumerate(ring) if position(name) >= position(key)), 0)
        return ring[start:] + ring[:start]

    def contacts(self, coordinator, key):
        """Pick n reachable nodes, substituting fallbacks for unreachable owners."""
        ring = self.preference_list(key)
        owners = ring[: self.n]
        spares = (s for s in ring[self.n:] if self.reachable(coordinator, s))
        chosen = []
        for owner in owners:
            if self.reachable(coordinator, owner):
                chosen.append((owner, None))
            elif (spare := next(spares, None)) is not None:
                chosen.append((spare, owner))
        return chosen

    def coordinator(self, name):
        node = self.node(name)
        if not node.up:
            raise Refused(f"coordinator {name} is down")
        return node

    # ----- operations -----

    def write(self, coord, key, value, context):
        node = self.coordinator(coord)
        targets = self.contacts(coord, key)
        if len(targets) < self.w:
            self.stats["failed"] += 1
            raise Refused(f"write of {key} needs {self.w} nodes, only {len(targets)} reachable")
        if context is None:
            clock = {}
        else:
            if context not in self.contexts:
                raise Refused(f"no saved context '{context}'")
            saved_key, clock = self.contexts[context]
            if saved_key != key:
                raise Refused(f"context '{context}' belongs to key {saved_key}")
        # the coordinator's counter must never repeat, even without a context
        highest = max(
            (c.get(coord, 0) for r in self.nodes.values() for _, c in r.data.get(key, [])),
            default=0,
        )
        clock = dict(clock) | {coord: highest + 1}
        version = (value, clock)
        notes = []
        for name, intended in targets:
            if intended is None:
                self.nodes[name].absorb(key, [version])
                notes.append(name)
            else:
                self.nodes[name].hints.append((intended, key, version))
                notes.append(f"{name}(hint for {intended})")
        self.stats["writes"] += 1
        verb = "del" if value is None else "put"
        print(f"{verb} {key} via {node.name}: {fmt_value(value)} {fmt_clock(clock)} -> {' '.join(notes)}")

    def read(self, coord, key, tag):
        self.coordinator(coord)
        owners = [o for o in self.preference_list(key)[: self.n] if self.reachable(coord, o)]
        if len(owners) < self.r:
            self.stats["failed"] += 1
            raise Refused(f"read of {key} needs {self.r} owners, only {len(owners)} reachable")
        # prefer the coordinator itself, then ring order
        owners.sort(key=lambda o: o != coord)
        asked = owners[: self.r]
        versions = reconcile([v for o in asked for v in self.nodes[o].data.get(key, [])])
        repaired = [o for o in asked if versions and self.nodes[o].absorb(key, versions)]
        self.stats["reads"] += 1
        self.stats["repairs"] += len(repaired)
        live = [fmt_value(v) for v, _ in versions]
        if len(versions) > 1:
            self.stats["conflicts"] += 1
        if not versions or all(v is None for v, _ in versions):
            result = "not found"
        elif len(versions) == 1:
            result = live[0]
        else:
            result = "CONFLICT " + " | ".join(live)
        extra = f" (repaired {', '.join(repaired)})" if repaired else ""
        print(f"get {key} via {coord} from {'+'.join(asked)}: {result}{extra}")
        if tag:
            self.contexts[tag] = (key, merge_clocks(*(c for _, c in versions)))

    def handoff(self):
        for holder in self.nodes.values():
            if not holder.up:
                continue
            kept = []
            for owner, key, version in holder.hints:
                if self.reachable(holder.name, owner):
                    self.nodes[owner].absorb(key, [version])
                    self.stats["handoffs"] += 1
                    print(f"  handoff {key} from {holder.name} to {owner}")
                else:
                    kept.append((owner, key, version))
            holder.hints = kept

    def sync(self):
        self.handoff()
        keys = sorted({k for r in self.nodes.values() for k in r.data})
        changed = 0
        for key in keys:
            owners = self.preference_list(key)[: self.n]
            for source in owners:
                for target in owners:
                    if source != target and self.nodes[source].up and self.reachable(source, target):
                        changed += self.nodes[target].absorb(key, self.nodes[source].data.get(key, []))
        print(f"sync: {changed} replica update(s) across {len(keys)} key(s)")

    def show(self, only):
        keys = [only] if only else sorted({k for r in self.nodes.values() for k in r.data})
        for key in keys:
            print(f"key {key} (owners {' '.join(self.preference_list(key)[:self.n])})")
            for name, replica in sorted(self.nodes.items()):
                if key in replica.data:
                    held = ", ".join(f"{fmt_value(v)}{fmt_clock(c)}" for v, c in replica.data[key])
                    print(f"  {name}{'' if replica.up else ' (down)'}: {held}")
        pending = sum(len(r.hints) for r in self.nodes.values())
        if pending:
            print(f"  {pending} hint(s) waiting")

    # ----- command handling -----

    def configure(self, settings):
        values = {"n": self.n, "r": self.r, "w": self.w}
        for item in settings:
            key, _, number = item.partition("=")
            if key not in values or not number.isdigit():
                raise Refused(f"bad setting {item}")
            values[key] = int(number)
        if not (1 <= values["r"] <= values["n"] and 1 <= values["w"] <= values["n"]):
            raise Refused("need 1 <= r, w <= n")
        if values["n"] > len(self.nodes):
            raise Refused(f"n={values['n']} exceeds cluster size {len(self.nodes)}")
        self.n, self.r, self.w = values["n"], values["r"], values["w"]
        overlap = "strict" if self.r + self.w > self.n else "eventual"
        print(f"config n={self.n} r={self.r} w={self.w} ({overlap})")

    def split(self, text):
        groups = [[n.strip() for n in part.split(",") if n.strip()] for part in text.split("|")]
        named = [n for g in groups for n in g]
        for name in named:
            self.node(name)
        if len(named) != len(set(named)):
            raise Refused("a node is listed twice")
        # anything not mentioned forms one more group
        self.group = dict.fromkeys(self.nodes, len(groups))
        for index, members in enumerate(groups):
            self.group.update(dict.fromkeys(members, index))
        print("partition " + " | ".join(",".join(g) for g in groups))

    def execute(self, words):
        match words:
            case ["cluster", *names] if names and not self.nodes:
                self.nodes = {name: Replica(name) for name in names}
                self.group = dict.fromkeys(self.nodes, 0)
                self.n = min(3, len(self.nodes))
                self.r = self.w = self.n // 2 + 1
            case ["cluster", *_]:
                raise Refused("cluster must be created once, with at least one node")
            case _ if not self.nodes:
                raise Refused("create a cluster first")
            case ["config", *settings]:
                self.configure(settings)
            case ["put", coord, key, value]:
                self.write(coord, key, value, None)
            case ["put", coord, key, value, ctx] if ctx.startswith("ctx="):
                self.write(coord, key, value, ctx[4:])
            case ["del", coord, key]:
                self.write(coord, key, None, None)
            case ["del", coord, key, ctx] if ctx.startswith("ctx="):
                self.write(coord, key, None, ctx[4:])
            case ["get", coord, key]:
                self.read(coord, key, None)
            case ["get", coord, key, "as", tag]:
                self.read(coord, key, tag)
            case ["crash", name]:
                self.node(name).up = False
                print(f"crash {name}")
            case ["restart", name]:
                self.node(name).up = True
                print(f"restart {name}")
                self.handoff()
            case ["partition", *rest] if rest:
                self.split(" ".join(rest))
            case ["heal"]:
                self.group = dict.fromkeys(self.nodes, 0)
                print("heal")
                self.handoff()
            case ["sync"]:
                self.sync()
            case ["show", *key] if len(key) <= 1:
                self.show(key[0] if key else None)
            case _:
                raise Refused("bad command: " + " ".join(words))


def main():
    store = Store()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            store.execute(words)
        except Refused as reason:
            print(f"! line {number}: {reason}")
    print("totals: " + ", ".join(f"{name} {count}" for name, count in store.stats.items()))


if __name__ == "__main__":
    main()
