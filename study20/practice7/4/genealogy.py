"""Answer questions about a family tree: relationships, generations, ancestors and anomalies."""
from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass, field
from functools import cached_property
from graphlib import TopologicalSorter


@dataclass(eq=False)
class Person:
    key: str
    name: str
    sex: str
    born: int | None = None
    died: int | None = None
    parents: list[Person] = field(default_factory=list)
    children: list[Person] = field(default_factory=list)
    spouses: dict[Person, int] = field(default_factory=dict)

    @cached_property
    def years(self) -> str:
        if self.born is None and self.died is None:
            return ""
        born = self.born if self.born is not None else "?"
        return f"({born}-{self.died if self.died is not None else ''})"

    def label(self) -> str:
        return f"{self.name} {self.years}".rstrip()

    def pick(self, male: str, female: str, neutral: str) -> str:
        return {"m": male, "f": female}.get(self.sex, neutral)


class Family:
    def __init__(self) -> None:
        self.people: dict[str, Person] = {}

    def find(self, key: str) -> Person:
        if key not in self.people:
            raise KeyError(f"nobody called '{key}'")
        return self.people[key]

    def add_person(self, parts: list[str]) -> None:
        if len(parts) < 3:
            raise ValueError("person KEY SEX NAME [| born | died]")
        key, sex = parts[0], parts[1].lower()
        name, *dates = [piece.strip() for piece in " ".join(parts[2:]).split("|")]
        if sex not in ("m", "f", "x"):
            raise ValueError(f"sex must be m, f or x, not {sex}")
        if key in self.people:
            raise ValueError(f"{key} is already recorded")
        born, died = (int(d) if d else None for d in (dates + ["", ""])[:2])
        if born is not None and died is not None and died < born:
            raise ValueError(f"{name} died before being born")
        self.people[key] = Person(key, name, sex, born, died)

    def add_child(self, parts: list[str]) -> None:
        if len(parts) not in (2, 3):
            raise ValueError("child KEY PARENT [PARENT]")
        child, *parents = [self.find(p) for p in parts]
        if len(set(child.parents) | set(parents)) > 2:
            raise ValueError(f"{child.name} would have more than two parents")
        for parent in parents:
            if parent is child or self.distances(parent).get(child) is not None:
                raise ValueError(f"{child.name} cannot descend from themselves")
            if parent in child.parents:
                continue
            child.parents.append(parent)
            parent.children.append(child)

    def marry(self, parts: list[str]) -> None:
        first, second = self.find(parts[0]), self.find(parts[1])
        year = int(parts[2])
        if first is second:
            raise ValueError("cannot marry oneself")
        first.spouses[second] = second.spouses[first] = year

    def distances(self, person: Person) -> dict[Person, int]:
        """Breadth-first walk upwards: each ancestor (and self) with its distance."""
        seen = {person: 0}
        queue = deque([person])
        while queue:
            current = queue.popleft()
            for parent in current.parents:
                if parent not in seen:
                    seen[parent] = seen[current] + 1
                    queue.append(parent)
        return seen

    def common(self, a: Person, b: Person) -> tuple[int, int, list[Person]] | None:
        up_a, up_b = self.distances(a), self.distances(b)
        shared = up_a.keys() & up_b.keys()
        if not shared:
            return None
        best = min((up_a[p] + up_b[p], up_a[p]) for p in shared)
        nearest = sorted((p for p in shared if (up_a[p] + up_b[p], up_a[p]) == best),
                         key=lambda p: p.key)
        return up_a[nearest[0]], up_b[nearest[0]], nearest

    def relation(self, a: Person, b: Person) -> str:
        """Describe what `a` is to `b`."""
        if a is b:
            return "the same person"
        if b in a.spouses:
            return a.pick("husband", "wife", "spouse")
        found = self.common(a, b)
        if found is None:
            for partner in a.spouses:
                if self.common(partner, b):
                    return f"{a.pick('husband', 'wife', 'spouse')} of the {self.relation(partner, b)}"
            return "no known relation"
        up, down, shared = found
        if up == 0:
            return greats(down - 2, down, a.pick("father", "mother", "parent"))
        if down == 0:
            return greats(up - 2, up, a.pick("son", "daughter", "child"))
        half = "half-" if len(shared) == 1 and len(a.parents) == 2 == len(b.parents) else ""
        if up == down == 1:
            return half + a.pick("brother", "sister", "sibling")
        if up == 1:
            return half + "great-" * (down - 2) + a.pick("uncle", "aunt", "parent's sibling")
        if down == 1:
            return half + "great-" * (up - 2) + a.pick("nephew", "niece", "sibling's child")
        degree = min(up, down) - 1
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(degree % 10 if degree % 100 not in (11, 12, 13) else 0, "th")
        removed = abs(up - down)
        tail = f" {removed}x removed" if removed else ""
        return f"{half}{degree}{suffix} cousin{tail}"

    def generations(self) -> dict[Person, int]:
        graph = {p: p.parents for p in self.people.values()}
        depth: dict[Person, int] = {}
        for person in TopologicalSorter(graph).static_order():
            depth[person] = 1 + max((depth[p] for p in person.parents), default=0)
        return depth

    def tree(self, person: Person, prefix: str = "", shown: set[Person] | None = None):
        shown = set() if shown is None else shown
        partners = ", ".join(f"m. {s.name} {y}" for s, y in sorted(person.spouses.items(), key=lambda i: i[1]))
        yield person.label() + (f"  [{partners}]" if partners else "")
        if person in shown:
            return
        shown.add(person)
        kids = sorted(person.children, key=lambda c: (c.born or 9999, c.key))
        for index, child in enumerate(kids):
            last = index == len(kids) - 1
            branch = self.tree(child, prefix + ("    " if last else "|   "), shown)
            yield prefix + ("`-- " if last else "|-- ") + next(branch)
            yield from branch

    def anomalies(self):
        for person in sorted(self.people.values(), key=lambda p: p.key):
            for parent in person.parents:
                if person.born is None or parent.born is None:
                    continue
                age = person.born - parent.born
                if age < 14:
                    yield f"{parent.name} was only {age} when {person.name} was born"
                elif parent.died is not None and person.born > parent.died + 1:
                    yield f"{person.name} born after {parent.name} died"
            for spouse, year in person.spouses.items():
                if person.born is not None and year - person.born < 16:
                    yield f"{person.name} married {spouse.name} aged {year - person.born}"


def greats(count: int, distance: int, word: str) -> str:
    if distance == 1:
        return word
    return "great-" * count + "grand" + word


def answer(family: Family, parts: list[str]) -> list[str]:
    match parts:
        case ["relation", a, b]:
            first, second = family.find(a), family.find(b)
            text = family.relation(first, second)
            if text in ("no known relation", "the same person"):
                return [f"{first.name} and {second.name}: {text}"]
            found = family.common(first, second)
            via = ""
            if found and found[0] and found[1]:
                via = " (through " + " and ".join(p.name for p in found[2]) + ")"
            return [f"{first.name} is the {text} of {second.name}{via}"]
        case ["ancestors", key]:
            person = family.find(key)
            ranked = sorted(family.distances(person).items(), key=lambda i: (i[1], i[0].key))
            lines = [f"Ancestors of {person.name}:"]
            lines += [f"  {'  ' * (d - 1)}{p.label()}" for p, d in ranked if d]
            return lines if len(lines) > 1 else [f"No ancestors recorded for {person.name}"]
        case ["tree", key]:
            return list(family.tree(family.find(key)))
        case ["living", when] if when.isdigit():
            year = int(when)
            alive = sorted(
                (p for p in family.people.values()
                 if p.born is not None and p.born <= year and (p.died is None or year <= p.died)),
                key=lambda p: (p.born, p.key),
            )
            if not alive:
                return [f"Nobody on record was alive in {year}"]
            return [f"Alive in {year}:"] + [f"  {p.name}, aged {year - p.born}" for p in alive]
        case ["oldest"]:
            aged = [(p.died - p.born, p.name) for p in family.people.values()
                    if p.born is not None and p.died is not None]
            if not aged:
                return ["No complete lifespans"]
            age, name = max(aged)
            return [f"Longest recorded life: {name}, {age} years"]
        case ["generations"]:
            levels: dict[int, list[str]] = {}
            for person, depth in family.generations().items():
                levels.setdefault(depth, []).append(person.name)
            return [f"Generation {d}: {', '.join(sorted(n))}" for d, n in sorted(levels.items())]
        case _:
            raise ValueError(f"unknown question '{' '.join(parts)}'")


def main() -> None:
    family = Family()
    problems: list[tuple[int, str]] = []
    questions: list[tuple[int, list[str]]] = []
    builders = {"person": family.add_person, "child": family.add_child, "married": family.marry}
    for number, line in enumerate(sys.stdin, 1):
        parts = line.split()
        if not parts or parts[0] == "#":
            continue
        if parts[0] != "ask":
            try:
                if parts[0] not in builders:
                    raise ValueError(f"unknown record '{parts[0]}'")
                builders[parts[0]](parts[1:])
            except (ValueError, KeyError, IndexError) as error:
                problems.append((number, error.args[0]))
        else:
            questions.append((number, parts[1:]))

    print(f"{len(family.people)} people on record")
    for number, parts in questions:
        try:
            print("\n".join(answer(family, parts)))
        except (ValueError, KeyError) as error:
            problems.append((number, error.args[0]))
    notes = list(family.anomalies())
    if notes:
        print("Check these records:", *notes, sep="\n  ")
    if problems:
        print("Problems:")
        for number, message in sorted(problems):
            print(f"  line {number}: {message}")


if __name__ == "__main__":
    main()
