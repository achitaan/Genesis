"""Weekly shift roster with a swap board.

    staff ana max 40 skills nurse,lead
    shift S1 mon 08:00-16:00 nurse ana     (the name is optional)
    assign S1 bob          fill a vacant shift
    give S1 bob            hand a shift over
    offer S1 for S2 S3     ana would trade S1 for either; "any" takes all
    withdraw S1
    match                  carry out swaps between two, three or four people
    undo / redo
    offers / vacant / roster / hours / week ana

Every change must keep the roster legal: skills fit, eleven hours of rest,
weekly hours within the contract and no more than five working days in a row.
"""

import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Protocol

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_MINUTES = 24 * 60
LONGEST_CYCLE = 4


class RosterError(Exception):
    """A request that cannot be granted."""


@dataclass(frozen=True)
class Worker:
    name: str
    max_minutes: int
    skills: frozenset[str]


@dataclass(frozen=True, order=True)
class Shift:
    """A shift in minutes since Monday 00:00; it may run past midnight."""

    start: int
    end: int
    key: str
    skill: str

    @property
    def minutes(self) -> int:
        return self.end - self.start

    @property
    def day(self) -> int:
        return self.start // DAY_MINUTES

    def __str__(self) -> str:
        begin, end = clock(self.start), clock(self.end)
        return f"{self.key} {DAYS[self.day]} {begin}-{end} {self.skill}"


def clock(minutes: int) -> str:
    hours, rest = divmod(minutes % DAY_MINUTES, 60)
    return f"{hours:02}:{rest:02}"


def hours(minutes: int) -> str:
    return f"{minutes / 60:g}h"


# --- Rules ----------------------------------------------------------------

class Rule(Protocol):
    def problems(self, worker: Worker, shifts: list[Shift]) -> Iterator[str]:
        """Yield what is wrong with a worker's week, given in time order."""
        ...


class SkillRule:
    def problems(self, worker: Worker, shifts: list[Shift]) -> Iterator[str]:
        for shift in shifts:
            if shift.skill not in worker.skills:
                yield f"{worker.name} is no {shift.skill} ({shift.key})"


@dataclass(frozen=True)
class RestRule:
    minutes: int

    def problems(self, worker: Worker, shifts: list[Shift]) -> Iterator[str]:
        for before, after in zip(shifts, shifts[1:]):
            gap = after.start - before.end
            if gap < 0:
                yield f"{before.key} and {after.key} overlap for {worker.name}"
            elif gap < self.minutes:
                yield (f"{worker.name} has only {hours(gap)} of rest "
                       f"between {before.key} and {after.key}")


class HoursRule:
    def problems(self, worker: Worker, shifts: list[Shift]) -> Iterator[str]:
        total = sum(shift.minutes for shift in shifts)
        if total > worker.max_minutes:
            yield f"{worker.name} would work {hours(total)} of {hours(worker.max_minutes)}"


@dataclass(frozen=True)
class StreakRule:
    longest: int

    def problems(self, worker: Worker, shifts: list[Shift]) -> Iterator[str]:
        worked = {shift.day for shift in shifts}
        streak = 0
        for day in range(len(DAYS)):
            streak = streak + 1 if day in worked else 0
            if streak > self.longest:
                yield f"{worker.name} would work {streak} days in a row"
                return


RULES: tuple[Rule, ...] = (SkillRule(), RestRule(11 * 60), HoursRule(), StreakRule(5))


# --- Roster ---------------------------------------------------------------

@dataclass(frozen=True)
class Roster:
    """An immutable snapshot, so that undo only has to keep old ones."""

    workers: Mapping[str, Worker] = field(default_factory=dict)
    shifts: Mapping[str, Shift] = field(default_factory=dict)
    owners: Mapping[str, str] = field(default_factory=dict)
    offers: Mapping[str, frozenset[str] | None] = field(default_factory=dict)

    def worker(self, name: str) -> Worker:
        if name not in self.workers:
            raise RosterError(f"nobody is called {name}")
        return self.workers[name]

    def shift(self, key: str) -> Shift:
        if key not in self.shifts:
            raise RosterError(f"there is no shift {key}")
        return self.shifts[key]

    def owner(self, key: str) -> str:
        self.shift(key)
        if key not in self.owners:
            raise RosterError(f"{key} is vacant")
        return self.owners[key]

    def week(self, name: str) -> list[Shift]:
        return sorted(self.shifts[key] for key, owner in self.owners.items() if owner == name)

    def with_worker(self, worker: Worker) -> "Roster":
        if worker.name in self.workers:
            raise RosterError(f"{worker.name} is already on the staff")
        return replace(self, workers={**self.workers, worker.name: worker})

    def with_shift(self, shift: Shift) -> "Roster":
        if shift.key in self.shifts:
            raise RosterError(f"shift {shift.key} exists")
        return replace(self, shifts={**self.shifts, shift.key: shift})

    def move(self, changes: Mapping[str, str]) -> "Roster":
        """Give shifts to new owners; offers for those shifts lapse."""
        moved = replace(
            self,
            owners={**self.owners, **changes},
            offers={k: wants for k, wants in self.offers.items() if k not in changes},
        )
        problems = [
            problem
            for name in dict.fromkeys(changes.values())
            for rule in RULES
            for problem in rule.problems(self.worker(name), moved.week(name))
        ]
        if problems:
            raise RosterError("; ".join(problems))
        return moved

    def with_offer(self, key: str, wants: frozenset[str] | None) -> "Roster":
        owner = self.owner(key)
        for wanted in sorted(wants or ()):
            if self.owner(wanted) == owner:
                raise RosterError(f"{owner} already works {wanted}")
        return replace(self, offers={**self.offers, key: wants})

    def without_offer(self, key: str) -> "Roster":
        if key not in self.offers:
            raise RosterError(f"{key} is not on offer")
        return replace(self, offers={k: w for k, w in self.offers.items() if k != key})


class SwapBoard:
    """Looks for rings of offers in which everybody gets a wanted shift."""

    def __init__(self, roster: Roster) -> None:
        self.roster = roster

    def accepts(self, key: str, other: str) -> bool:
        wants = self.roster.offers[key]
        return wants is None or other in wants

    def rings(self) -> list[tuple[str, ...]]:
        found = [ring for start in sorted(self.roster.offers) for ring in self.extend((start,))]
        return sorted(found, key=lambda ring: (len(ring), ring))

    def extend(self, path: tuple[str, ...]) -> Iterator[tuple[str, ...]]:
        """Follow offers from the end of the path; the first key stays smallest."""
        if len(path) > 1 and self.accepts(path[-1], path[0]):
            yield path
        if len(path) == LONGEST_CYCLE:
            return
        owners = {self.roster.owners[key] for key in path}
        for key in sorted(self.roster.offers):
            fresh = key > path[0] and self.roster.owners[key] not in owners
            if fresh and self.accepts(path[-1], key):
                yield from self.extend((*path, key))

    def first_legal(self) -> tuple[dict[str, str], Roster] | None:
        for ring in self.rings():
            following = (*ring[1:], ring[0])
            changes = {new: self.roster.owners[old] for old, new in zip(ring, following)}
            try:
                return changes, self.roster.move(changes)
            except RosterError:
                continue
        return None


# --- Commands -------------------------------------------------------------

def parse_shift(key: str, day: str, span: str, skill: str) -> Shift:
    if day not in DAYS:
        raise RosterError(f"unknown day {day}")
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)", span)
    if not match:
        raise RosterError(f"bad times {span}")
    h1, m1, h2, m2 = map(int, match.groups())
    start = DAYS.index(day) * DAY_MINUTES
    length = (h2 * 60 + m2 - h1 * 60 - m1) % DAY_MINUTES
    if length == 0:
        raise RosterError("a shift cannot start and end at the same time")
    begin = start + h1 * 60 + m1
    return Shift(begin, begin + length, key, skill)


class Planner:
    def __init__(self, write: Callable[[str], object]) -> None:
        self.write = write
        self.roster = Roster()
        self.past: list[tuple[str, Roster]] = []
        self.future: list[tuple[str, Roster]] = []

    def commit(self, label: str, roster: Roster) -> None:
        self.past.append((label, self.roster))
        self.future.clear()
        self.roster = roster

    def step(self, source: list[tuple[str, Roster]],
             target: list[tuple[str, Roster]], word: str) -> None:
        if not source:
            raise RosterError(f"nothing to {word}")
        label, roster = source.pop()
        target.append((label, self.roster))
        self.roster = roster
        self.write(f"{word}: {label}")

    def execute(self, line: str) -> None:
        now = self.roster
        match line.split():
            case ["staff", name, "max", limit, "skills", skills] if limit.isdecimal():
                worker = Worker(name, int(limit) * 60, frozenset(skills.split(",")))
                self.commit(line, now.with_worker(worker))
            case ["shift", key, day, span, skill, *owner] if len(owner) < 2:
                roster = now.with_shift(parse_shift(key, day, span, skill))
                self.commit(line, roster.move({key: owner[0]}) if owner else roster)
            case ["assign", key, name]:
                if now.shift(key).key in now.owners:
                    raise RosterError(f"{key} belongs to {now.owners[key]}")
                self.commit(line, now.move({key: name}))
            case ["give", key, name]:
                if now.owner(key) == name:
                    raise RosterError(f"{key} is with {name} already")
                self.commit(line, now.move({key: name}))
                self.write(f"{key}: {now.owner(key)} -> {name}")
            case ["offer", key, "for", "any"]:
                self.commit(line, now.with_offer(key, None))
            case ["offer", key, "for", *wanted] if wanted:
                self.commit(line, now.with_offer(key, frozenset(wanted)))
            case ["withdraw", key]:
                self.commit(line, now.without_offer(key))
            case ["match"]:
                self.match_offers()
            case ["undo"]:
                self.step(self.past, self.future, "undo")
            case ["redo"]:
                self.step(self.future, self.past, "redo")
            case ["offers"]:
                self.show_offers()
            case ["vacant"]:
                vacant = sorted(s for key, s in now.shifts.items() if key not in now.owners)
                self.write_all(map(str, vacant), "no vacant shifts")
            case ["roster"]:
                self.show_roster()
            case ["hours"]:
                self.show_hours()
            case ["week", name]:
                self.write(f"{now.worker(name).name}:")
                self.write_all((f"  {shift}" for shift in now.week(name)), "  free")
            case _:
                raise RosterError(f"cannot follow '{line}'")

    def write_all(self, lines: Iterable[str], otherwise: str) -> None:
        for line in list(lines) or [otherwise]:
            self.write(line)

    def match_offers(self) -> None:
        roster, swaps = self.roster, 0
        while found := SwapBoard(roster).first_legal():
            changes, after = found
            swaps += 1
            moves = [f"{key} {roster.owners[key]} -> {name}" for key, name in sorted(changes.items())]
            self.write(f"swap {swaps}: {', '.join(moves)}")
            roster = after
        if swaps:
            self.commit(f"match ({swaps} swaps)", roster)
        blocked = len(SwapBoard(roster).rings())
        if blocked or not swaps:
            self.write(f"no{' further' if swaps else ''} swaps, {blocked} would break a rule")

    def show_offers(self) -> None:
        self.write_all(
            (f"{self.roster.owners[key]} offers {key} for "
             f"{'any' if wants is None else ' or '.join(sorted(wants))}"
             for key, wants in sorted(self.roster.offers.items())),
            "no offers")

    def show_roster(self) -> None:
        by_day: defaultdict[int, list[Shift]] = defaultdict(list)
        for shift in sorted(self.roster.shifts.values()):
            by_day[shift.day].append(shift)
        owners = MappingProxyType(self.roster.owners)
        for day, shifts in by_day.items():
            cells = [f"{s.key} {clock(s.start)} {owners.get(s.key, '(vacant)')}" for s in shifts]
            self.write(f"{DAYS[day]}  " + " | ".join(cells))

    def show_hours(self) -> None:
        for worker in self.roster.workers.values():
            total = sum(shift.minutes for shift in self.roster.week(worker.name))
            bar = "#" * (total * 20 // worker.max_minutes) if worker.max_minutes else ""
            self.write(f"{worker.name:<6}{hours(total):>6} of {hours(worker.max_minutes):<5}|{bar:<20}|")


def main() -> None:
    planner = Planner(print)
    for number, line in enumerate(sys.stdin, 1):
        text = line.split("#")[0].strip().lower()
        if not text:
            continue
        try:
            planner.execute(text)
        except RosterError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
