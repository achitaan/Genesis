"""Sort parcels into chutes by rules, then pack each chute into cages.

Commands, one per line ("#" starts a comment):

    CHUTE name capacity=KG
    RULE chute priority WHEN clause [AND clause ...]
    DEFAULT chute
    PARCEL id weight_kg LxWxH postcode [FLAG ...]
    HOLD id
    RELEASE id
    DISPATCH chute
    STATUS

A clause is "field op value". Fields are weight, volume (litres), longest (cm),
postcode and flag. Numbers take < <= > >= =; postcode takes = and ^ (starts
with); flag takes "has" and "lacks". Flags are fragile, express and hazard.
The rule with the lowest priority number wins; ties go to the earlier rule.
A dispatch packs waiting parcels into cages no heavier than the chute's
capacity, express first, then heaviest first (first-fit decreasing).
"""

from __future__ import annotations

import heapq
import operator
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from enum import Flag, auto
from functools import reduce
from typing import NamedTuple, TextIO


class CommandError(Exception):
    """A command that cannot be carried out."""


class Handling(Flag):
    NONE = 0
    FRAGILE = auto()
    EXPRESS = auto()
    HAZARD = auto()

    @classmethod
    def from_word(cls, word: str) -> Handling:
        member = cls.__members__.get(word.upper())
        if member is None or member is cls.NONE:
            raise CommandError(f"unknown flag {word!r}")
        return member


class Parcel(NamedTuple):
    ident: str
    grams: int
    dims: tuple[int, int, int]
    postcode: str
    handling: Handling

    @property
    def litres(self) -> float:
        length, width, height = self.dims
        return length * width * height / 1000

    @property
    def longest(self) -> int:
        return max(self.dims)

    def describe(self) -> str:
        marks = [flag.name.lower() for flag in Handling if flag & self.handling]
        suffix = f" [{' '.join(marks)}]" if marks else ""
        return f"{self.ident} {kilos(self.grams)} to {self.postcode}{suffix}"


Test = Callable[[Parcel], bool]


class Rule(NamedTuple):
    priority: int
    order: int
    chute: str
    tests: tuple[Test, ...]

    def matches(self, parcel: Parcel) -> bool:
        return all(test(parcel) for test in self.tests)


COMPARISONS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
}

MEASURES: dict[str, Callable[[Parcel], float]] = {
    "weight": lambda parcel: parcel.grams / 1000,
    "volume": lambda parcel: parcel.litres,
    "longest": lambda parcel: parcel.longest,
}

NUMBER = re.compile(r"\d+(?:\.\d{1,3})?", re.ASCII)
DIMENSIONS = re.compile(r"(\d+)x(\d+)x(\d+)", re.ASCII)
POSTCODE = re.compile(r"[A-Z]{1,2}\d{1,2}-\d[A-Z]{2}", re.ASCII)


def kilos(grams: int) -> str:
    return f"{grams / 1000:.3f}kg"


def parse_grams(text: str) -> int:
    if not NUMBER.fullmatch(text):
        raise CommandError(f"bad weight {text!r}")
    grams = round(float(text) * 1000)
    if grams == 0:
        raise CommandError("weight must be above zero")
    return grams


def compile_clause(words: Sequence[str]) -> Test:
    """Turn ["weight", ">", "5"] into a predicate on parcels."""
    match words:
        case [("weight" | "volume" | "longest") as name, symbol, value]:
            if symbol not in COMPARISONS:
                raise CommandError(f"{name} cannot use {symbol!r}")
            if not NUMBER.fullmatch(value):
                raise CommandError(f"{value!r} is not a number")
            compare, measure, limit = COMPARISONS[symbol], MEASURES[name], float(value)
            return lambda parcel: compare(measure(parcel), limit)
        case ["postcode", "=", code]:
            return lambda parcel: parcel.postcode == code
        case ["postcode", "^", prefix]:
            return lambda parcel: parcel.postcode.startswith(prefix)
        case ["flag", ("has" | "lacks") as verb, word]:
            flag = Handling.from_word(word)
            wanted = verb == "has"
            return lambda parcel: bool(parcel.handling & flag) is wanted
        case _:
            raise CommandError(f"cannot read clause {' '.join(words)!r}")


def split_clauses(words: Sequence[str]) -> Iterator[list[str]]:
    clause: list[str] = []
    for word in words:
        if word == "AND":
            yield clause
            clause = []
        else:
            clause.append(word)
    yield clause


# Heap entries sort express first, then heavier first, then by arrival.
Entry = tuple[bool, int, int, str]


class Chute:
    def __init__(self, name: str, capacity: int) -> None:
        self.name = name
        self.capacity = capacity
        self.queue: list[Entry] = []
        self.cages_sent = 0

    def push(self, parcel: Parcel, arrival: int) -> None:
        express = bool(parcel.handling & Handling.EXPRESS)
        heapq.heappush(
            self.queue, (not express, -parcel.grams, arrival, parcel.ident)
        )

    def remove(self, ident: str) -> None:
        self.queue = [entry for entry in self.queue if entry[3] != ident]
        heapq.heapify(self.queue)

    def pack(self) -> list[list[tuple[str, int]]]:
        """Empty the queue into cages of (ident, grams) pairs."""
        cages: list[list[tuple[str, int]]] = []
        room: list[int] = []
        while self.queue:
            _, negative, _, ident = heapq.heappop(self.queue)
            grams = -negative
            index = next((i for i, free in enumerate(room) if free >= grams), None)
            if index is None:
                index = len(cages)
                cages.append([])
                room.append(self.capacity)
            cages[index].append((ident, grams))
            room[index] -= grams
        return cages


class SortingHall:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.chutes: dict[str, Chute] = {}
        self.rules: list[Rule] = []
        self.default: str | None = None
        self.parcels: dict[str, Parcel] = {}
        self.location: dict[str, str] = {}  # parcel id -> chute, "HELD" or "SENT"
        self.arrivals = 0

    def execute(self, words: Sequence[str]) -> None:
        match words:
            case ["CHUTE", name, setting]:
                self.add_chute(name, setting)
            case ["RULE", chute, priority, "WHEN", *clauses]:
                self.add_rule(chute, priority, clauses)
            case ["DEFAULT", chute]:
                self.default = self.chute(chute).name
            case ["PARCEL", ident, weight, size, postcode, *flags]:
                self.accept(ident, weight, size, postcode, flags)
            case ["HOLD", ident]:
                self.hold(ident)
            case ["RELEASE", ident]:
                self.release(ident)
            case ["DISPATCH", chute]:
                self.dispatch(self.chute(chute))
            case ["STATUS"]:
                self.status()
            case [("CHUTE" | "RULE" | "DEFAULT" | "PARCEL" | "HOLD" | "RELEASE"
                   | "DISPATCH" | "STATUS") as verb, *_]:
                raise CommandError(f"wrong form of {verb}")
            case [verb, *_]:
                raise CommandError(f"unknown command {verb!r}")

    def say(self, text: str) -> None:
        print(text, file=self.out)

    def chute(self, name: str) -> Chute:
        if name not in self.chutes:
            raise CommandError(f"no chute {name!r}")
        return self.chutes[name]

    def add_chute(self, name: str, setting: str) -> None:
        if name in self.chutes:
            raise CommandError(f"chute {name!r} already defined")
        if name in ("HELD", "SENT"):
            raise CommandError(f"{name} is a reserved name")
        key, _, value = setting.partition("=")
        if key != "capacity":
            raise CommandError("expected capacity=KG")
        self.chutes[name] = Chute(name, parse_grams(value))

    def add_rule(self, chute: str, priority: str, words: Sequence[str]) -> None:
        self.chute(chute)
        if not priority.isdecimal():
            raise CommandError(f"bad priority {priority!r}")
        tests = tuple(map(compile_clause, split_clauses(words)))
        self.rules.append(Rule(int(priority), len(self.rules), chute, tests))

    def route(self, parcel: Parcel) -> Chute:
        matching = (rule for rule in self.rules if rule.matches(parcel))
        best = min(matching, key=lambda r: (r.priority, r.order), default=None)
        name = best.chute if best else self.default
        if name is None:
            raise CommandError(f"no rule covers {parcel.ident}")
        chute = self.chutes[name]
        if parcel.grams > chute.capacity:
            raise CommandError(f"{parcel.ident} is too heavy for chute {name}")
        return chute

    def accept(
        self, ident: str, weight: str, size: str, postcode: str, flags: Sequence[str]
    ) -> None:
        if ident in self.parcels:
            raise CommandError(f"parcel {ident} already scanned")
        found = DIMENSIONS.fullmatch(size)
        if not found or "0" in found.groups():
            raise CommandError(f"bad size {size!r}")
        if not POSTCODE.fullmatch(postcode):
            raise CommandError(f"bad postcode {postcode!r}")
        handling = reduce(operator.or_, map(Handling.from_word, flags), Handling.NONE)
        length, width, height = map(int, found.groups())
        parcel = Parcel(
            ident, parse_grams(weight), (length, width, height), postcode, handling
        )
        chute = self.route(parcel)
        self.parcels[ident] = parcel
        self.queue_up(parcel, chute)
        self.say(f"{ident} -> {chute.name}")

    def queue_up(self, parcel: Parcel, chute: Chute) -> None:
        self.arrivals += 1
        chute.push(parcel, self.arrivals)
        self.location[parcel.ident] = chute.name

    def whereabouts(self, ident: str) -> str:
        if ident not in self.location:
            raise CommandError(f"unknown parcel {ident}")
        return self.location[ident]

    def hold(self, ident: str) -> None:
        where = self.whereabouts(ident)
        if where in ("HELD", "SENT"):
            raise CommandError(f"{ident} is already {where.lower()}")
        self.chutes[where].remove(ident)
        self.location[ident] = "HELD"
        self.say(f"{ident} held")

    def release(self, ident: str) -> None:
        if self.whereabouts(ident) != "HELD":
            raise CommandError(f"{ident} is not held")
        # Rules may have changed since the first scan, so route again.
        parcel = self.parcels[ident]
        chute = self.route(parcel)
        self.queue_up(parcel, chute)
        self.say(f"{ident} released -> {chute.name}")

    def dispatch(self, chute: Chute) -> None:
        if not chute.queue:
            self.say(f"{chute.name}: nothing to dispatch")
            return
        for cage in chute.pack():
            chute.cages_sent += 1
            total = sum(grams for _, grams in cage)
            self.say(
                f"{chute.name} cage {chute.cages_sent}: {kilos(total)} "
                f"of {kilos(chute.capacity)}"
            )
            for ident, _ in cage:
                self.location[ident] = "SENT"
                self.say(f"    {self.parcels[ident].describe()}")

    def status(self) -> None:
        self.say("-- status")
        for chute in self.chutes.values():
            grams = -sum(entry[1] for entry in chute.queue)
            self.say(
                f"   {chute.name:<10} waiting {len(chute.queue):>2} "
                f"({kilos(grams)}), cages sent {chute.cages_sent}"
            )
        held = [ident for ident, where in self.location.items() if where == "HELD"]
        self.say(f"   held: {', '.join(held) or 'none'}")


def main() -> None:
    hall = SortingHall(sys.stdout)
    for number, line in enumerate(sys.stdin, start=1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            hall.execute(words)
        except CommandError as error:
            hall.say(f"line {number}: {error}")
    hall.say("== end of shift")
    hall.status()


if __name__ == "__main__":
    main()
