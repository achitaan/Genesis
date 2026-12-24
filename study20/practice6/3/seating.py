# Seat wedding guests at round tables.
#
#   table NAME SEATS [near=stage|door|bar]
#   party Surname: Ann, Bo, Cy
#   together Name & Name      (must share a table)
#   apart Name & Name         (must not share a table)
#   wants Name near=WHERE
#   likes Name & Name         (nice to have)
#   rsvp Name no

import itertools
import re
import string
import sys
from collections import defaultdict

PAIR = re.compile(r"^(.+?)\s*&\s*(.+)$")


class Groups:
    """Disjoint sets with union by size."""

    def __init__(self):
        self.parent = {}
        self.size = {}

    def add(self, item):
        self.parent.setdefault(item, item)
        self.size.setdefault(item, 1)

    def find(self, item):
        while self.parent[item] != item:
            self.parent[item] = item = self.parent[self.parent[item]]
        return item

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return
        if self.size[a] < self.size[b]:
            a, b = b, a
        self.parent[b] = a
        self.size[a] += self.size[b]

    def members(self):
        clusters = defaultdict(list)
        for item in self.parent:
            clusters[self.find(item)].append(item)
        return list(clusters.values())


class Plan:
    def __init__(self):
        self.tables = {}          # name -> (seats, feature)
        self.party_of = {}        # guest -> surname
        self.declined = set()
        self.together = []
        self.apart = []
        self.likes = []
        self.wants = {}
        self.complaints = []

    def complain(self, line_no, text):
        self.complaints.append(f"line {line_no}: {text}")

    def resolve(self, text):
        """Match a full name, or a first name if only one guest has it."""
        text = " ".join(text.split())
        for guest in self.party_of:
            if guest.lower() == text.lower():
                return guest
        hits = [g for g in self.party_of if g.split()[0].lower() == text.lower()]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ValueError(f"'{text}' is ambiguous: {', '.join(sorted(hits))}")
        raise ValueError(f"no guest called '{text}'")

    def pair(self, rest):
        match = PAIR.match(rest)
        if not match:
            raise ValueError("expected 'Name & Name'")
        a, b = (self.resolve(part) for part in match.groups())
        if a == b:
            raise ValueError(f"{a} is named twice")
        return a, b

    def read(self, text):
        deferred = []
        for line_no, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            verb, _, rest = line.partition(" ")
            verb = verb.lower()
            if verb == "table":
                self.read_table(line_no, rest.split())
            elif verb == "party":
                self.read_party(line_no, rest)
            elif verb in ("together", "apart", "likes", "wants", "rsvp"):
                # resolve names only once the whole guest list is known
                deferred.append((line_no, verb, rest))
            else:
                self.complain(line_no, f"don't understand '{verb}'")
        for line_no, verb, rest in deferred:
            try:
                self.read_wish(verb, rest)
            except ValueError as err:
                self.complain(line_no, str(err))

    def read_table(self, line_no, words):
        if len(words) not in (2, 3) or not words[1].isdigit() or int(words[1]) == 0:
            return self.complain(line_no, "table needs a name and a seat count")
        feature = None
        if len(words) == 3:
            key, _, feature = words[2].partition("=")
            if key != "near" or not feature:
                return self.complain(line_no, f"bad table option '{words[2]}'")
        if words[0] in self.tables:
            return self.complain(line_no, f"table {words[0]} listed twice")
        self.tables[words[0]] = (int(words[1]), feature)

    def read_party(self, line_no, rest):
        surname, colon, firsts = rest.partition(":")
        surname = surname.strip()
        names = [string.capwords(n) for n in firsts.split(",") if n.strip()]
        if not colon or not surname or not names:
            return self.complain(line_no, "party needs 'Surname: first, first'")
        for first in names:
            guest = f"{first} {surname}"
            if guest in self.party_of:
                self.complain(line_no, f"{guest} is already on the list")
            else:
                self.party_of[guest] = surname

    def read_wish(self, verb, rest):
        if verb == "rsvp":
            name, _, answer = rest.rpartition(" ")
            if answer.lower() not in ("yes", "no"):
                raise ValueError("rsvp ends in yes or no")
            guest = self.resolve(name)
            if answer.lower() == "no":
                self.declined.add(guest)
        elif verb == "wants":
            name, _, option = rest.rpartition(" ")
            if not option.startswith("near="):
                raise ValueError("wants needs near=WHERE")
            where = option[5:]
            if where not in {feature for _, feature in self.tables.values()}:
                raise ValueError(f"no table is near the {where}")
            self.wants[self.resolve(name)] = where
        else:
            getattr(self, verb).append(self.pair(rest))

    def blocks(self):
        """Glue parties and 'together' pairs into units that sit as one."""
        groups = Groups()
        coming = [g for g in self.party_of if g not in self.declined]
        for guest in coming:
            groups.add(guest)
        by_party = defaultdict(list)
        for guest in coming:
            by_party[self.party_of[guest]].append(guest)
        biggest = max((seats for seats, _ in self.tables.values()), default=0)
        for members in by_party.values():
            # a party too large for any table is allowed to split
            if len(members) <= biggest:
                for a, b in itertools.pairwise(members):
                    groups.union(a, b)
        for a, b in self.together:
            if a in groups.parent and b in groups.parent:
                groups.union(a, b)
        return sorted(groups.members(), key=lambda m: (-len(m), min(m)))


def conflicts(blocks, apart):
    owner = {guest: i for i, block in enumerate(blocks) for guest in block}
    enemies = defaultdict(set)
    impossible = []
    for a, b in apart:
        if a not in owner or b not in owner:
            continue
        if owner[a] == owner[b]:
            impossible.append((a, b))
        else:
            enemies[owner[a]].add(owner[b])
            enemies[owner[b]].add(owner[a])
    return enemies, impossible


def score(plan, seating):
    """Higher is better: granted wishes and friends at the same table."""
    total = 0
    for guest, where in plan.wants.items():
        if guest in seating and plan.tables[seating[guest]][1] == where:
            total += 3
    total += sum(2 for a, b in plan.likes
                 if a in seating and seating.get(a) == seating.get(b))
    return total


def arrange(plan, blocks, enemies, budget=50_000):
    """Depth-first placement, keeping the best complete seating found."""
    free = {name: seats for name, (seats, _) in plan.tables.items()}
    at = {}
    best = [None, -1]
    steps = 0

    def place(i):
        nonlocal steps
        if i == len(blocks):
            seating = {g: at[j] for j, block in enumerate(blocks) for g in block}
            value = score(plan, seating)
            if value > best[1]:
                best[:] = seating, value
            return
        block = blocks[i]
        seen = set()
        for table in sorted(free, key=lambda t: (free[t] - len(block), t)):
            if steps >= budget:
                return
            if free[table] < len(block):
                continue
            if any(at.get(j) == table for j in enemies[i]):
                continue
            # two untouched tables with identical properties are interchangeable
            if free[table] == plan.tables[table][0]:
                kind = plan.tables[table]
                if kind in seen:
                    continue
                seen.add(kind)
            steps += 1
            at[i] = table
            free[table] -= len(block)
            place(i + 1)
            free[table] += len(block)
            del at[i]

    place(0)
    return best[0], best[1], steps


def render(plan, seating):
    by_table = defaultdict(list)
    for guest, table in seating.items():
        by_table[table].append(guest)
    for name, (seats, feature) in plan.tables.items():
        guests = sorted(by_table.get(name, []), key=lambda g: (plan.party_of[g], g))
        where = f", by the {feature}" if feature else ""
        yield f"{name} ({len(guests)}/{seats}{where})"
        for surname, group in itertools.groupby(guests, key=plan.party_of.get):
            firsts = [g.removesuffix(" " + surname) for g in group]
            yield f"    {surname}: {', '.join(firsts)}"
    missed = [f"{g} (wanted {w})" for g, w in sorted(plan.wants.items())
              if g in seating and plan.tables[seating[g]][1] != w]
    if missed:
        yield "Unmet wishes: " + "; ".join(missed)
    lonely = [f"{a} and {b}" for a, b in plan.likes
              if a in seating and b in seating and seating[a] != seating[b]]
    if lonely:
        yield "Separated friends: " + "; ".join(lonely)


def main():
    plan = Plan()
    plan.read(sys.stdin.read())
    print(*plan.complaints, sep="\n", end="\n" if plan.complaints else "")
    blocks = plan.blocks()
    guests = sum(map(len, blocks))
    seats = sum(s for s, _ in plan.tables.values())
    print(f"{guests} attending, {len(plan.declined)} declined, {seats} seats")
    if not guests:
        return
    if guests > seats:
        print(f"Not enough seats: {guests - seats} short.")
        return
    enemies, impossible = conflicts(blocks, plan.apart)
    if impossible:
        for a, b in impossible:
            print(f"Contradiction: {a} and {b} must be both together and apart.")
        return
    seating, value, steps = arrange(plan, blocks, enemies)
    if seating is None:
        print(f"No seating satisfies the rules ({steps} placements tried).")
        return
    print(f"Best seating scores {value}")
    for line in render(plan, seating):
        print(line)


if __name__ == "__main__":
    main()
