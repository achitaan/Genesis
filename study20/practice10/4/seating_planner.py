"""Seating planner: place guests at tables subject to hard and soft wishes.

Input has one statement per line; "#" starts a comment line.

    table NAME SEATS [TAG ...]
    guest NAME [party=LABEL] [needs=TAG,TAG]
    together NAME NAME [NAME ...]     must share a table
    apart NAME NAME [NAME ...]        no two may share a table
    likes NAME NAME [WEIGHT]          bonus when seated together (default 1)
    avoids NAME NAME [WEIGHT]         penalty when seated together (default 1)
    fix NAME TABLE                    must sit at that table

Guests of the same party get a bonus of 2 for each pair at one table.
Names are single words. Guests may be mentioned only after they are declared.

Hard rules are met by a backtracking search over groups of guests who must
stay together; the soft score of the first solution is then improved by
moving and swapping groups until nothing helps.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import combinations

PARTY_BONUS = 2
SEARCH_LIMIT = 200_000


class PlanError(Exception):
    """Invalid statement, or a plan that cannot be built."""


@dataclass(frozen=True)
class Table:
    name: str
    seats: int
    tags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Guest:
    name: str
    party: str | None = None
    needs: frozenset[str] = frozenset()


@dataclass
class Venue:
    tables: dict[str, Table] = field(default_factory=dict)
    guests: dict[str, Guest] = field(default_factory=dict)
    together: list[tuple[str, ...]] = field(default_factory=list)
    apart: set[frozenset[str]] = field(default_factory=set)
    wishes: Counter[frozenset[str]] = field(default_factory=Counter)
    fixed: dict[str, str] = field(default_factory=dict)

    # -- statements ---------------------------------------------------------

    def add_table(self, args: list[str]) -> None:
        if len(args) < 2:
            raise PlanError("table needs a name and a seat count")
        name, seats, *tags = args
        if name in self.tables:
            raise PlanError(f"table {name} already exists")
        self.tables[name] = Table(name, positive(seats), frozenset(tags))

    def add_guest(self, args: list[str]) -> None:
        if not args:
            raise PlanError("guest needs a name")
        name, *options = args
        if name in self.guests:
            raise PlanError(f"guest {name} already listed")
        party: str | None = None
        needs: frozenset[str] = frozenset()
        for option in options:
            key, _, value = option.partition("=")
            if not value:
                raise PlanError(f"expected key=value, not {option!r}")
            if key == "party":
                party = value
            elif key == "needs":
                needs = frozenset(filter(None, value.split(",")))
            else:
                raise PlanError(f"unknown guest option {key!r}")
        self.guests[name] = Guest(name, party, needs)

    def add_together(self, args: list[str]) -> None:
        self.together.append(tuple(self.known(args)))
        # Check merged groups, not just these names: rules chain together.
        for group in self.groups():
            for first, second in combinations(group, 2):
                if frozenset((first, second)) in self.apart:
                    self.together.pop()
                    raise PlanError(f"{first} and {second} must be apart")

    def add_apart(self, args: list[str]) -> None:
        names = self.known(args)
        groups = self.groups()
        for first, second in combinations(names, 2):
            if any(first in group and second in group for group in groups):
                raise PlanError(f"{first} and {second} must sit together")
        self.apart.update(map(frozenset, combinations(names, 2)))

    def add_wish(self, args: list[str], sign: int) -> None:
        weight = 1
        if len(args) == 3:
            weight = positive(args[2])
            args = args[:2]
        if len(args) != 2:
            raise PlanError("expected two names and an optional weight")
        self.wishes[frozenset(self.known(args))] += sign * weight

    def add_fix(self, args: list[str]) -> None:
        if len(args) != 2:
            raise PlanError("expected: fix NAME TABLE")
        name, table = args
        if name not in self.guests:
            raise PlanError(f"unknown guest {name}")
        if table not in self.tables:
            raise PlanError(f"unknown table {table}")
        if self.fixed.get(name, table) != table:
            raise PlanError(f"{name} is already fixed at {self.fixed[name]}")
        self.fixed[name] = table

    def apply(self, keyword: str, args: list[str]) -> None:
        match keyword:
            case "table":
                self.add_table(args)
            case "guest":
                self.add_guest(args)
            case "together":
                self.add_together(args)
            case "apart":
                self.add_apart(args)
            case "likes":
                self.add_wish(args, +1)
            case "avoids":
                self.add_wish(args, -1)
            case "fix":
                self.add_fix(args)
            case _:
                raise PlanError(f"unknown statement {keyword!r}")

    def known(self, names: list[str]) -> list[str]:
        if len(names) < 2:
            raise PlanError("name at least two guests")
        for name in names:
            if name not in self.guests:
                raise PlanError(f"unknown guest {name}")
        if len(set(names)) != len(names):
            raise PlanError("the same guest is named twice")
        return names

    # -- derived facts ------------------------------------------------------

    def groups(self) -> list[tuple[str, ...]]:
        """Merge overlapping 'together' rules (union-find), in guest order."""
        parent = {name: name for name in self.guests}

        def root(name: str) -> str:
            while parent[name] != name:
                parent[name] = parent[parent[name]]
                name = parent[name]
            return name

        for first, *others in self.together:
            for other in others:
                parent[root(other)] = root(first)

        members: dict[str, list[str]] = {}
        for name in self.guests:
            members.setdefault(root(name), []).append(name)
        return [tuple(group) for group in members.values()]

    def affinity(self, first: str, second: str) -> int:
        score = self.wishes[frozenset((first, second))]
        party = self.guests[first].party
        if party is not None and party == self.guests[second].party:
            score += PARTY_BONUS
        return score


def positive(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise PlanError(f"expected a positive number, not {text!r}")
    return value


Seating = dict[str, list[tuple[str, ...]]]


class Planner:
    def __init__(self, venue: Venue) -> None:
        self.venue = venue
        self.steps = 0

    def fits(self, group: tuple[str, ...], table: Table, seated: list[str]) -> bool:
        """Can the group join those already at the table?"""
        venue = self.venue
        if len(seated) + len(group) > table.seats:
            return False
        for name in group:
            if venue.fixed.get(name, table.name) != table.name:
                return False
            if not venue.guests[name].needs <= table.tags:
                return False
            if any(frozenset((name, other)) in venue.apart for other in seated):
                return False
        return True

    def solve(self) -> Seating:
        venue = self.venue
        groups = venue.groups()
        for group in groups:
            if not any(self.fits(group, t, []) for t in venue.tables.values()):
                raise PlanError(f"no table can take {', '.join(group)}")

        # Hardest groups first: fixed, then needy, then large.
        def difficulty(group: tuple[str, ...]) -> tuple[bool, int, int]:
            return (
                any(name in venue.fixed for name in group),
                sum(len(venue.guests[name].needs) for name in group),
                len(group),
            )

        groups.sort(key=difficulty, reverse=True)
        seating: Seating = {name: [] for name in venue.tables}
        if not self.search(groups, 0, seating):
            raise PlanError("the hard rules cannot all be met")
        self.improve(seating)
        return seating

    def search(
        self, groups: list[tuple[str, ...]], index: int, seating: Seating
    ) -> bool:
        if index == len(groups):
            return True
        self.steps += 1
        if self.steps > SEARCH_LIMIT:
            raise PlanError("search gave up; relax some rules")
        group = groups[index]
        for table in self.venue.tables.values():
            if self.fits(group, table, flatten(seating[table.name])):
                seating[table.name].append(group)
                if self.search(groups, index + 1, seating):
                    return True
                seating[table.name].pop()
        return False

    def table_score(self, names: list[str]) -> int:
        return sum(self.venue.affinity(a, b) for a, b in combinations(names, 2))

    def score(self, seating: Seating) -> int:
        return sum(self.table_score(flatten(g)) for g in seating.values())

    def neighbours(self, seating: Seating) -> Iterator[Seating]:
        """Every legal plan one move or one swap away."""
        tables = self.venue.tables
        for source, target in combinations(tables, 2):
            for origin, dest in ((source, target), (target, source)):
                for group in seating[origin]:
                    if self.fits(group, tables[dest], flatten(seating[dest])):
                        changed = dict(seating)
                        changed[origin] = [g for g in seating[origin] if g != group]
                        changed[dest] = [*seating[dest], group]
                        yield changed
            for first in seating[source]:
                for second in seating[target]:
                    left = [g for g in seating[source] if g != first]
                    right = [g for g in seating[target] if g != second]
                    if self.fits(second, tables[source], flatten(left)) and self.fits(
                        first, tables[target], flatten(right)
                    ):
                        yield {
                            **seating,
                            source: [*left, second],
                            target: [*right, first],
                        }

    def improve(self, seating: Seating) -> None:
        """Hill-climb in place; each accepted step raises the score."""
        best = self.score(seating)
        while True:
            for candidate in self.neighbours(seating):
                value = self.score(candidate)
                if value > best:
                    seating.update(candidate)
                    best = value
                    break
            else:
                return


def flatten(groups: list[tuple[str, ...]]) -> list[str]:
    return [name for group in groups for name in group]


def report(planner: Planner, seating: Seating) -> Iterator[str]:
    venue = planner.venue
    for table in venue.tables.values():
        names = sorted(flatten(seating[table.name]))
        tags = f" [{', '.join(sorted(table.tags))}]" if table.tags else ""
        yield (
            f"{table.name}{tags}: {len(names)}/{table.seats} seats, "
            f"score {planner.table_score(names):+d}"
        )
        for name in names:
            party = venue.guests[name].party
            yield f"    {name}" + (f" ({party})" if party else "")
    yield f"Total score: {planner.score(seating):+d}"

    where = {n: t for t, groups in seating.items() for n in flatten(groups)}
    missed = []
    for pair, weight in venue.wishes.items():
        first, second = sorted(pair)
        same = where[first] == where[second]
        if weight > 0 and not same:
            missed.append(f"    {first} and {second} are apart")
        elif weight < 0 and same:
            missed.append(f"    {first} and {second} share {where[first]}")
    if missed:
        yield "Unmet wishes:"
        yield from sorted(missed)


def main() -> None:
    venue = Venue()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            venue.apply(words[0], words[1:])
        except PlanError as error:
            print(f"line {number}: {error}")

    if not venue.guests:
        print("No guests to seat.")
        return
    seats = sum(table.seats for table in venue.tables.values())
    print(f"{len(venue.guests)} guests, {seats} seats, {len(venue.tables)} tables")
    planner = Planner(venue)
    try:
        seating = planner.solve()
    except PlanError as error:
        print(f"No plan: {error}")
        return
    print("\n".join(report(planner, seating)))


if __name__ == "__main__":
    main()
