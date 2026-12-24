"""Answer questions about a family tree.

Records:

    person ID Full Name (m|f) BORN[-DIED]
    child ID of PARENT [PARENT]
    marriage ID ID YEAR

Queries:

    relation A B      what A is to B
    ancestors A       tree of known ancestors
    descendants A     numbered descendants
    inbreeding A      coefficient of inbreeding
    stats             lifespans and generations
"""

from __future__ import annotations

import re
import sys
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache, partial
from itertools import combinations
from operator import attrgetter
from statistics import fmean, median
from typing import NamedTuple


class FamilyError(Exception):
    """Base class for bad records and queries."""


class UnknownPerson(FamilyError):
    def __init__(self, identifier: str) -> None:
        super().__init__(f"nobody is recorded as {identifier}")
        self.identifier = identifier


class ImpossibleRecord(FamilyError):
    def __init__(self, subject: Person, other: Person, reason: str) -> None:
        super().__init__(f"{subject.name} / {other.name}: {reason}")
        self.subject = subject
        self.other = other


@dataclass(eq=False)
class Person:
    id: str
    name: str
    sex: str
    born: int
    died: int | None = None
    parents: list[Person] = field(default_factory=list, repr=False)
    children: list[Person] = field(default_factory=list, repr=False)
    spouses: dict[str, int] = field(default_factory=dict, repr=False)

    @property
    def years(self) -> str:
        return f"{self.born}-{self.died if self.died is not None else ''}"

    @property
    def lifespan(self) -> int | None:
        return None if self.died is None else self.died - self.born

    def word(self, male: str, female: str) -> str:
        return male if self.sex == "m" else female

    def __str__(self) -> str:
        return f"{self.name} ({self.years})"


class Link(NamedTuple):
    """Steps from two people up to a nearest common ancestor."""

    up: int
    down: int
    ancestor: Person

    @property
    def distance(self) -> int:
        return self.up + self.down


def ordinal(n: int) -> str:
    if n % 100 in (11, 12, 13):
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def greats(count: int) -> str:
    match count:
        case 0:
            return ""
        case 1:
            return "great-"
        case _:
            return f"{ordinal(count)} great-"


def times_removed(count: int) -> str:
    words = {0: "", 1: " once removed", 2: " twice removed"}
    return words.get(count, f" {count} times removed")


def name_blood_relation(person: Person, up: int, down: int, half: bool) -> str:
    """Name what person is, up steps below the ancestor; the other is down below."""
    prefix = "half-" if half else ""
    match up, down:
        case 0, 0:
            return "same person"
        case 0, 1:
            return person.word("father", "mother")
        case 1, 0:
            return person.word("son", "daughter")
        case 0, n:
            return greats(n - 2) + person.word("grandfather", "grandmother")
        case n, 0:
            return greats(n - 2) + person.word("grandson", "granddaughter")
        case 1, 1:
            return prefix + person.word("brother", "sister")
        case 1, n:
            return prefix + greats(n - 2) + person.word("uncle", "aunt")
        case n, 1:
            return prefix + greats(n - 2) + person.word("nephew", "niece")
        case _:
            degree = ordinal(min(up, down) - 1)
            return f"{prefix}{degree} cousin{times_removed(abs(up - down))}"


class Family:
    def __init__(self) -> None:
        self.people: dict[str, Person] = {}

    def __getitem__(self, identifier: str) -> Person:
        try:
            return self.people[identifier]
        except KeyError:
            raise UnknownPerson(identifier) from None

    def __iter__(self) -> Iterator[Person]:
        return iter(sorted(self.people.values(), key=attrgetter("born", "id")))

    def __len__(self) -> int:
        return len(self.people)

    def add(self, person: Person) -> None:
        if person.id in self.people:
            raise FamilyError(f"{person.id} is already {self.people[person.id].name}")
        if person.died is not None and person.died < person.born:
            raise FamilyError(f"{person.name} died before being born")
        self.people[person.id] = person

    def add_child(self, child: Person, parents: list[Person]) -> None:
        if len(child.parents) + len(parents) > 2:
            raise FamilyError(f"{child.name} would have more than two parents")
        for parent in parents:
            if parent.born >= child.born:
                raise ImpossibleRecord(child, parent, "child is not younger than parent")
            if parent.died is not None and parent.died < child.born - 1:
                raise ImpossibleRecord(child, parent, "parent was long dead")
        for parent in parents:
            child.parents.append(parent)
            parent.children.append(child)
            parent.children.sort(key=attrgetter("born", "id"))

    def marry(self, first: Person, second: Person, year: int) -> None:
        for person, other in ((first, second), (second, first)):
            alive_until = person.died if person.died is not None else year
            if not person.born < year <= alive_until:
                raise ImpossibleRecord(person, other, f"not alive to marry in {year}")
        first.spouses[second.id] = second.spouses[first.id] = year

    @staticmethod
    def distances(person: Person) -> dict[Person, int]:
        """Fewest generations from a person to each ancestor, self included."""
        found = {person: 0}
        queue = deque([person])
        while queue:
            current = queue.popleft()
            for parent in current.parents:
                if parent not in found:
                    found[parent] = found[current] + 1
                    queue.append(parent)
        return found

    def links(self, a: Person, b: Person) -> list[Link]:
        """All shared ancestors at the least total distance."""
        from_a, from_b = self.distances(a), self.distances(b)
        shared = [Link(n, from_b[p], p) for p, n in from_a.items() if p in from_b]
        if not shared:
            return []
        nearest = min(link.distance for link in shared)
        return [link for link in shared if link.distance == nearest]

    def relation(self, a: Person, b: Person) -> str:
        if links := self.links(a, b):
            up, down, _ = links[0]
            known_parents = len(a.parents) == len(b.parents) == 2
            half = len(links) == 1 and up > 0 < down and known_parents
            via = " and ".join(sorted(link.ancestor.name for link in links))
            name = name_blood_relation(a, up, down, half)
            return f"{name} (through {via})" if up and down else name
        if b.id in a.spouses:
            return a.word("husband", "wife")
        for spouse in map(self.__getitem__, sorted(b.spouses)):
            if links := self.links(a, spouse):
                up, down, _ = links[0]
                return f"{name_blood_relation(a, up, down, False)} of spouse {spouse.name}"
        for spouse in map(self.__getitem__, sorted(a.spouses)):
            if links := self.links(spouse, b):
                up, down, _ = links[0]
                kin = name_blood_relation(spouse, up, down, False)
                return f"{a.word('husband', 'wife')} of {kin} {spouse.name}"
        return "not related"


@cache
def kinship(a: Person, b: Person) -> Fraction:
    """Probability that genes drawn from each are copies of one ancestral gene."""
    if a is b:
        return (1 + inbreeding(a)) / 2
    younger, older = (a, b) if (a.born, a.id) > (b.born, b.id) else (b, a)
    return sum((kinship(p, older) for p in younger.parents), Fraction(0)) / 2


def inbreeding(person: Person) -> Fraction:
    return kinship(*person.parents) if len(person.parents) == 2 else Fraction(0)


Handler = Callable[[Family, re.Match[str]], Iterator[str]]
RULES: list[tuple[re.Pattern[str], Handler]] = []


def rule(pattern: str, **shorthand: str) -> Callable[[Handler], Handler]:
    """Run the function on lines that match; <name> stands for an identifier."""
    expanded = re.sub(r"(?<!P)<(\w+)>", r"(?P<\1>[A-Z]\\w*)", pattern)
    compiled = re.compile(expanded.format_map(shorthand) if shorthand else expanded)

    def register(handler: Handler) -> Handler:
        RULES.append((compiled, handler))
        return handler

    return register


@rule(r"person <id> (?P<name>.+) {sex} {born}(?:-{died})?",
      sex="(?P<sex>[mf])", born=r"(?P<born>\d+)", died=r"(?P<died>\d+)")
def add_person(family: Family, match: re.Match[str]) -> Iterator[str]:
    died = match["died"]
    family.add(
        Person(match["id"], match["name"], match["sex"], int(match["born"]),
               None if died is None else int(died))
    )
    yield from ()


@rule(r"child <id> of <first>(?: <second>)?")
def add_child(family: Family, match: re.Match[str]) -> Iterator[str]:
    parents = [family[key] for key in match.group("first", "second") if key]
    family.add_child(family[match["id"]], parents)
    yield from ()


@rule(r"marriage <a> <b> (?P<year>\d+)")
def add_marriage(family: Family, match: re.Match[str]) -> Iterator[str]:
    family.marry(family[match["a"]], family[match["b"]], int(match["year"]))
    yield from ()


@rule(r"relation <a> <b>")
def show_relation(family: Family, match: re.Match[str]) -> Iterator[str]:
    a, b = family[match["a"]], family[match["b"]]
    yield f"{a.name} -> {b.name}: {family.relation(a, b)}"


@rule(r"ancestors <a>")
def show_ancestors(family: Family, match: re.Match[str]) -> Iterator[str]:
    def walk(person: Person, indent: str) -> Iterator[str]:
        for i, parent in enumerate(person.parents, start=1):
            last = i == len(person.parents)
            yield f"{indent}{'`-' if last else '|-'} {parent}"
            yield from walk(parent, indent + ("   " if last else "|  "))

    person = family[match["a"]]
    yield str(person)
    yield from walk(person, "")


@rule(r"descendants <a>")
def show_descendants(family: Family, match: re.Match[str]) -> Iterator[str]:
    def walk(person: Person, number: str) -> Iterator[str]:
        partners = ", ".join(f"m. {year} {family[p].name}"
                             for p, year in sorted(person.spouses.items(), key=lambda x: x[1]))
        yield f"{number:<8} {person}{', ' if partners else ''}{partners}"
        for i, child in enumerate(person.children, start=1):
            yield from walk(child, f"{number}.{i}")

    yield from walk(family[match["a"]], "1")


@rule(r"inbreeding <a>")
def show_inbreeding(family: Family, match: re.Match[str]) -> Iterator[str]:
    person = family[match["a"]]
    value = inbreeding(person)
    yield f"{person.name}: {value} ({float(value):.2%})"


@rule(r"stats")
def show_stats(family: Family, match: re.Match[str]) -> Iterator[str]:
    people = list(family)
    yield f"{len(family)} people, {sum(not p.parents for p in people)} without known parents"
    if spans := [p.lifespan for p in people if p.lifespan is not None]:
        yield f"lifespan: mean {fmean(spans):.1f}, median {median(spans):g}, max {max(spans)}"
    if ages := [p.born - parent.born for p in people for parent in p.parents]:
        yield f"age of parents at birth: {min(ages)} to {max(ages)}"
    related = sum(bool(kinship(a, b)) for a, b in combinations(people, 2))
    yield f"{related} pairs related by blood"


def execute(family: Family, line: str) -> Iterator[str]:
    for pattern, handler in RULES:
        if match := pattern.fullmatch(line):
            return handler(family, match)
    raise FamilyError(f"cannot understand {line!r}")


def main() -> None:
    run = partial(execute, Family())
    for number, line in enumerate(map(str.strip, sys.stdin), start=1):
        if not line or line.startswith("#"):
            continue
        try:
            for output in run(line):
                print(output)
        except FamilyError as error:
            print(f"line {number}: {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
