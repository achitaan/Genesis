"""Build a weekly staff rota from requirements, skills and availability.

  staff NAME MAXSHIFTS SKILL[,SKILL...]
  off NAME DAY [SHIFT]              unavailable
  prefer NAME SHIFT
  need DAY SHIFT SKILL COUNT        DAY may be 'daily', 'weekdays' or 'weekend'
  fix NAME DAY SHIFT SKILL          pin an assignment before solving
  swap NAME DAY NAME DAY            exchange shifts after solving
  solve
  rota
  person NAME
  gaps

Nobody works two shifts in one day, or an early shift right after a late one.
"""

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Flag, IntEnum, auto


class Day(IntEnum):
    MON = 0
    TUE = 1
    WED = 2
    THU = 3
    FRI = 4
    SAT = 5
    SUN = 6


class Shift(IntEnum):
    EARLY = 0
    DAY = 1
    LATE = 2


class Skill(Flag):
    TILL = auto()
    STOCK = auto()
    KEYS = auto()
    BAKERY = auto()


GROUPS = {"daily": list(Day), "weekdays": list(Day)[:5], "weekend": list(Day)[5:]}


class RotaError(Exception):
    pass


@dataclass
class Person:
    name: str
    limit: int
    skills: Skill
    blocked: set[tuple[Day, Shift]] = field(default_factory=set)
    likes: set[Shift] = field(default_factory=set)
    work: dict[Day, tuple[Shift, Skill]] = field(default_factory=dict)

    def objection(self, day: Day, shift: Shift) -> str | None:
        """Why this person cannot take the slot, or None if they can."""
        if (day, shift) in self.blocked:
            return "is unavailable"
        if day in self.work:
            return "already works that day"
        if len(self.work) >= self.limit:
            return "is at their weekly limit"
        if shift is Shift.EARLY and self.after(day - 1) is Shift.LATE:
            return "worked late the night before"
        if shift is Shift.LATE and self.after(day + 1) is Shift.EARLY:
            return "starts early the next morning"
        return None

    def after(self, day: int) -> Shift | None:
        entry = self.work.get(day)
        return entry[0] if entry else None


@dataclass(frozen=True)
class Slot:
    day: Day
    shift: Shift
    skill: Skill

    def __str__(self) -> str:
        return f"{self.day.name.title()} {self.shift.name.lower()} {self.skill.name.lower()}"


class Rota:
    def __init__(self) -> None:
        self.people: dict[str, Person] = {}
        self.needs: dict[Slot, int] = {}
        self.pinned: set[tuple[str, Day]] = set()

    def person(self, name: str) -> Person:
        if name not in self.people:
            raise RotaError(f"no staff member {name}")
        return self.people[name]

    def filled(self, slot: Slot) -> list[str]:
        return sorted(
            p.name for p in self.people.values() if p.work.get(slot.day) == (slot.shift, slot.skill)
        )

    def shortfalls(self) -> Iterator[tuple[Slot, int]]:
        for slot, count in sorted(self.needs.items(), key=lambda kv: order(kv[0])):
            if (missing := count - len(self.filled(slot))) > 0:
                yield slot, missing

    def candidates(self, slot: Slot) -> list[Person]:
        able = [
            p for p in self.people.values()
            if slot.skill in p.skills and p.objection(slot.day, slot.shift) is None
        ]
        return sorted(
            able,
            key=lambda p: (slot.shift not in p.likes, len(p.work) / p.limit, len(p.skills), p.name),
        )

    def solve(self) -> int:
        """Greedy: always fill the slot with the fewest spare candidates."""
        for person in self.people.values():
            person.work = {
                day: entry for day, entry in person.work.items() if (person.name, day) in self.pinned
            }
        placed = 0
        while True:
            options = [
                (len(able) - missing, order(slot), slot, able[0])
                for slot, missing in self.shortfalls()
                if (able := self.candidates(slot))
            ]
            if not options:
                return placed
            _, _, slot, person = min(options, key=lambda o: o[:2])
            person.work[slot.day] = (slot.shift, slot.skill)
            placed += 1

    def fix(self, name: str, slot: Slot) -> None:
        person = self.person(name)
        if slot.skill not in person.skills:
            raise RotaError(f"{name} does not have the {slot.skill.name.lower()} skill")
        if reason := person.objection(slot.day, slot.shift):
            raise RotaError(f"{name} {reason}")
        person.work[slot.day] = (slot.shift, slot.skill)
        self.pinned.add((name, slot.day))

    def swap(self, first: str, day_a: Day, second: str, day_b: Day) -> None:
        a, b = self.person(first), self.person(second)
        if a is b:
            raise RotaError("choose two different people")
        if day_a not in a.work or day_b not in b.work:
            raise RotaError("both people need a shift on the day named")
        saved = dict(a.work), dict(b.work)
        given, taken = a.work.pop(day_a), b.work.pop(day_b)
        for person, day, (shift, skill) in ((a, day_b, taken), (b, day_a, given)):
            problem = "lacks the skill" if skill not in person.skills else person.objection(day, shift)
            if problem:
                a.work, b.work = saved
                raise RotaError(f"swap refused: {person.name} {problem}")
            person.work[day] = (shift, skill)
        self.pinned -= {(first, day_a), (second, day_b)}


def order(slot: Slot) -> tuple[int, int, int]:
    return slot.day, slot.shift, slot.skill.value


def lookup(enum, word: str):
    try:
        return enum[word.upper()]
    except KeyError:
        raise RotaError(f"unknown {enum.__name__.lower()} '{word}'") from None


def days(word: str) -> list[Day]:
    return GROUPS.get(word.lower()) or [lookup(Day, word)]


def number(word: str, top: int) -> int:
    if not word.isdecimal() or not 1 <= int(word) <= top:
        raise RotaError(f"'{word}' should be between 1 and {top}")
    return int(word)


def print_rota(rota: Rota) -> None:
    for day in Day:
        cells = []
        for shift in Shift:
            names = sorted(
                f"{p.name}({p.work[day][1].name[0]})"
                for p in rota.people.values()
                if p.after(day) is shift
            )
            cells.append(f"{shift.name.lower()}: {' '.join(names) or '-'}")
        print(f"{day.name.title()}  " + " | ".join(cells))


def print_person(person: Person) -> None:
    skills = ", ".join(s.name.lower() for s in person.skills)
    print(f"{person.name}: {len(person.work)}/{person.limit} shifts; {skills}")
    for day, (shift, skill) in sorted(person.work.items()):
        liked = " *" if shift in person.likes else ""
        print(f"  {day.name.title()} {shift.name.lower()} ({skill.name.lower()}){liked}")


def run_command(rota: Rota, words: list[str]) -> None:
    match [words[0].lower(), *words[1:]]:
        case ["staff", name, limit, skill_list]:
            if name in rota.people:
                raise RotaError(f"{name} is already on the staff")
            skills = Skill(0)
            for word in skill_list.split(","):
                skills |= lookup(Skill, word)
            rota.people[name] = Person(name, number(limit, 7), skills)
        case ["off", name, day, *shift] if len(shift) <= 1:
            chosen = [lookup(Shift, shift[0])] if shift else list(Shift)
            rota.person(name).blocked.update((d, s) for d in days(day) for s in chosen)
        case ["prefer", name, shift]:
            rota.person(name).likes.add(lookup(Shift, shift))
        case ["need", day, shift, skill, count]:
            when, what = lookup(Shift, shift), lookup(Skill, skill)
            wanted = number(count, 20)
            for d in days(day):
                rota.needs[Slot(d, when, what)] = wanted
        case ["fix", name, day, shift, skill]:
            rota.fix(name, Slot(lookup(Day, day), lookup(Shift, shift), lookup(Skill, skill)))
        case ["swap", first, day_a, second, day_b]:
            rota.swap(first, lookup(Day, day_a), second, lookup(Day, day_b))
            print(f"swapped {first} {day_a} with {second} {day_b}")
        case ["solve"]:
            placed = rota.solve()
            short = sum(missing for _, missing in rota.shortfalls())
            print(f"solved: {placed} assignment(s) made, {short} unfilled")
        case ["rota"]:
            print_rota(rota)
        case ["person", name]:
            print_person(rota.person(name))
        case ["gaps"]:
            missing = list(rota.shortfalls())
            print(f"gaps: {len(missing)}")
            for slot, count in missing:
                print(f"  {slot} x{count}")
        case [verb, *_]:
            raise RotaError(f"bad command or arguments: {verb}")


def main() -> None:
    rota = Rota()
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            run_command(rota, words)
        except RotaError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
