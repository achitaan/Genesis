#!/usr/bin/env python3
"""Allocate legislative seats from vote tallies and compare methods.

Input is a line-oriented script read from stdin:

    election NAME seats=N [threshold=PCT]
    party CODE VOTES Full party name
    method NAME [NAME ...]
    paradox MAXSEATS
    end
"""
from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cached_property
from itertools import combinations, count, islice, pairwise
from math import floor, isqrt
from typing import ClassVar, NamedTuple


class InputError(Exception):
    """A problem with one line of the input script."""

    def __init__(self, line_no: int, reason: str) -> None:
        super().__init__(f"line {line_no}: {reason}")
        self.line_no = line_no
        self.reason = reason


class TieError(Exception):
    """The last seat cannot be awarded without drawing lots."""

    def __init__(self, seat: int, codes: tuple[str, ...]) -> None:
        super().__init__(f"tie for seat {seat} between {', '.join(codes)}")
        self.seat = seat
        self.codes = codes


class Party(NamedTuple):
    code: str
    votes: int
    name: str

    def share(self, total: int) -> Fraction:
        return Fraction(self.votes, total) if total else Fraction(0)


@dataclass
class Election:
    name: str
    seats: int
    threshold: Fraction = Fraction(0)
    parties: dict[str, Party] = field(default_factory=dict)

    def add(self, party: Party) -> None:
        if party.code in self.parties:
            raise ValueError(f"duplicate party code {party.code}")
        self.parties[party.code] = party

    @property
    def total(self) -> int:
        return sum(p.votes for p in self.parties.values())

    @cached_property
    def eligible(self) -> list[Party]:
        """Parties that clear the threshold, largest first."""
        total = self.total
        passing = (p for p in self.parties.values()
                   if p.share(total) >= self.threshold)
        return sorted(passing, key=lambda p: (-p.votes, p.code))


Allocation = dict[str, int]


class Method(ABC):
    """Base class; concrete methods register themselves by keyword."""

    registry: ClassVar[dict[str, type[Method]]] = {}
    title: ClassVar[str]

    def __init_subclass__(cls, *, key: str | None = None, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        if key:
            Method.registry[key] = cls

    @abstractmethod
    def allocate(self, parties: list[Party], seats: int) -> Allocation:
        """Return the number of seats per party code."""


class DivisorMethod(Method):
    """Highest-averages methods differ only in their divisor sequence."""

    @abstractmethod
    def divisor(self, held: int) -> Fraction:
        ...

    def awards(self, parties: list[Party]) -> Iterator[str]:
        """Yield party codes in the order they win successive seats."""
        held: Counter[str] = Counter()
        for seat in count(1):
            quotients = {p.code: Fraction(p.votes) / self.divisor(held[p.code])
                         for p in parties}
            best = max(quotients.values())
            leaders = [code for code, q in quotients.items() if q == best]
            if len(leaders) > 1:
                # Equal quotients are harmless while seats remain for all.
                self.pending_tie = (seat, tuple(sorted(leaders)))
            winner = min(leaders)
            held[winner] += 1
            yield winner

    def allocate(self, parties: list[Party], seats: int) -> Allocation:
        order = list(islice(self.awards(parties), seats + 1))
        inside, after = order[:seats], order[seats]
        result = Counter(inside)
        if inside:
            last = inside[-1]
            by_code = {p.code: p for p in parties}
            last_q = by_code[last].votes / self.divisor(result[last] - 1)
            next_q = by_code[after].votes / self.divisor(result[after])
            if last != after and last_q == next_q:
                raise TieError(seats, tuple(sorted((last, after))))
        return {p.code: result[p.code] for p in parties}


class DHondt(DivisorMethod, key="dhondt"):
    title = "D'Hondt"

    def divisor(self, held: int) -> Fraction:
        return Fraction(held + 1)


class SainteLague(DivisorMethod, key="sainte-lague"):
    title = "Sainte-Lague"

    def divisor(self, held: int) -> Fraction:
        return Fraction(2 * held + 1)


class HuntingtonHill(DivisorMethod, key="hill"):
    title = "Hill"

    def divisor(self, held: int) -> Fraction:
        if held == 0:
            return Fraction(1, 10**9)  # everyone gets a first seat early
        scale = 10**12
        return Fraction(isqrt(held * (held + 1) * scale * scale), scale)


class QuotaMethod(Method):
    """Largest-remainder methods differ only in their quota."""

    @staticmethod
    @abstractmethod
    def quota(votes: int, seats: int) -> Fraction:
        ...

    def allocate(self, parties: list[Party], seats: int) -> Allocation:
        total = sum(p.votes for p in parties)
        q = self.quota(total, seats)
        exact = {p.code: p.votes / q for p in parties}
        result = {code: floor(value) for code, value in exact.items()}
        remaining = seats - sum(result.values())
        ranked = sorted(exact, key=lambda c: (-(exact[c] - result[c]), c))
        if 0 < remaining < len(ranked):
            edge, out = ranked[remaining - 1], ranked[remaining]
            if exact[edge] - result[edge] == exact[out] - result[out]:
                raise TieError(seats, tuple(sorted((edge, out))))
        for code in ranked[:remaining]:
            result[code] += 1
        return result


class Hare(QuotaMethod, key="hare"):
    title = "Hare"

    @staticmethod
    def quota(votes: int, seats: int) -> Fraction:
        return Fraction(votes, seats)


class Droop(QuotaMethod, key="droop"):
    title = "Droop"

    @staticmethod
    def quota(votes: int, seats: int) -> Fraction:
        return Fraction(votes // (seats + 1) + 1)


def gallagher(election: Election, allocation: Allocation) -> float:
    """Least-squares disproportionality index, in percentage points."""
    total = election.total
    squares = sum(
        (100 * p.share(total)
         - Fraction(100 * allocation.get(p.code, 0), election.seats)) ** 2
        for p in election.parties.values())
    return float(squares / 2) ** 0.5


def minimal_coalitions(allocation: Allocation,
                       seats: int) -> Iterable[tuple[str, ...]]:
    majority = seats // 2 + 1
    holders = sorted((c for c, n in allocation.items() if n),
                     key=lambda c: (-allocation[c], c))
    for size in range(1, len(holders) + 1):
        for group in combinations(holders, size):
            strength = sum(allocation[c] for c in group)
            if strength >= majority and all(
                    strength - allocation[c] < majority for c in group):
                yield group


def report(election: Election, names: list[str]) -> None:
    total = election.total
    print(f"== {election.name}: {election.seats} seats, {total:,} votes ==")
    for party in sorted(election.parties.values(), key=lambda p: -p.votes):
        mark = " " if party in election.eligible else "x"
        print(f" {mark} {party.code:<6}{party.votes:>10,}"
              f"{float(party.share(total)):>8.2%}  {party.name}")

    results: dict[str, Allocation] = {}
    for name in names:
        method = Method.registry[name]()
        try:
            results[method.title] = method.allocate(election.eligible,
                                                    election.seats)
        except TieError as err:
            print(f"! {method.title}: {err}")
    if not results:
        print("  no method produced a result\n")
        return

    print("\n" + " " * 8 + "".join(f"{t:>14}" for t in results))
    for party in election.eligible:
        row = "".join(f"{a[party.code]:>14}" for a in results.values())
        print(f"{party.code:<8}{row}")
    scores = {t: gallagher(election, a) for t, a in results.items()}
    print(f"{'LSq':<8}" + "".join(f"{s:>14.3f}" for s in scores.values()))
    best = min(scores, key=scores.__getitem__)
    print(f"Most proportional: {best}")

    print(f"Minimal majorities under {best}:")
    found = list(minimal_coalitions(results[best], election.seats))
    for group in found[:6]:
        size = sum(results[best][c] for c in group)
        print(f"  {' + '.join(group)} = {size}")
    if (extra := len(found) - 6) > 0:
        print(f"  ... and {extra} more")
    print()


def paradox(election: Election, limit: int) -> None:
    """Look for the Alabama paradox: a bigger house that costs a seat."""
    print(f"Alabama paradox scan (Hare, up to {limit} seats)")
    method = Hare()

    def houses() -> Iterator[tuple[int, Allocation]]:
        for size in range(1, limit + 1):
            try:
                yield size, method.allocate(election.eligible, size)
            except TieError:
                continue

    hits = 0
    for (small, before), (large, after) in pairwise(houses()):
        for code in before:
            if after[code] < before[code]:
                hits += 1
                print(f"  {code}: {before[code]} of {small} -> "
                      f"{after[code]} of {large}")
    print(f"  {hits} occurrence(s)\n")


def parse_options(words: list[str]) -> Callable[[str, str], str]:
    options = dict(w.split("=", 1) for w in words if "=" in w)
    return lambda key, default: options.get(key, default)


def run(lines: Iterable[str]) -> None:
    election: Election | None = None
    for line_no, raw in enumerate(lines, 1):
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        command, *args = words
        try:
            match command, args:
                case "election", [name, *rest]:
                    option = parse_options(rest)
                    seats = int(option("seats", "0"))
                    if seats < 1:
                        raise ValueError("seats must be positive")
                    cutoff = Fraction(option("threshold", "0")) / 100
                    election = Election(name, seats, cutoff)
                case _ if election is None:
                    raise ValueError(f"'{command}' outside an election")
                case "party", [code, votes, *title] if title:
                    if (tally := int(votes.replace(",", ""))) < 0:
                        raise ValueError("votes cannot be negative")
                    election.add(Party(code, tally, " ".join(title)))
                    election.__dict__.pop("eligible", None)
                case "method", [_, *_]:
                    if unknown := [a for a in args if a not in Method.registry]:
                        raise ValueError(f"unknown method {unknown[0]!r}")
                    if not election.eligible or not election.total:
                        raise ValueError("no party can receive seats")
                    report(election, args)
                case "paradox", [limit] if election.eligible:
                    paradox(election, int(limit))
                case "end", []:
                    election = None
                case _:
                    raise ValueError(f"cannot understand {command!r}")
        except (ValueError, ZeroDivisionError) as exc:
            print(InputError(line_no, str(exc)))


if __name__ == "__main__":
    run(sys.stdin)
