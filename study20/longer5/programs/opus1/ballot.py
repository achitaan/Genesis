"""Count ranked votes by several methods, driven by commands on standard input."""

import re
import sys
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from itertools import permutations

MAX_CANDIDATES = 20
UNIT = 1000  # weights are counted in thousandths of a vote


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


@dataclass
class Ballot:
    count: int
    ranking: list[str]

    def top(self, candidates: Collection[str]) -> str | None:
        """Return the highest ranked of the given candidates, if any."""
        return next((name for name in self.ranking if name in candidates), None)


@dataclass
class Parcel:
    """Identical votes of equal weight, as they pass between candidates."""

    ballot: Ballot
    weight: int = UNIT


def parse_number(word: str) -> int:
    if not re.fullmatch(r"[0-9]{1,4}", word) or int(word) == 0:
        raise CommandError("bad number")
    return int(word)


def parse_name(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,10}", word):
        raise CommandError("bad name")
    return word


def check_distinct(names: Iterable[str]) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise CommandError(f"repeated {name}")
        seen.add(name)


def format_weight(weight: int) -> str:
    return f"{weight // UNIT}.{weight % UNIT:03}"


def format_percentage(part: int, whole: int) -> str:
    """Format a share to one decimal, rounding halves up."""
    tenths = (2000 * part + whole) // (2 * whole) if whole else 0
    return f"{tenths // 10}.{tenths % 10}%"


class Election:
    def __init__(self) -> None:
        self.standing: list[str] = []
        self.votes: dict[int, Ballot] = {}
        self.last_ballot = 0

    # Checks

    def _check_standing(self, names: Iterable[str]) -> None:
        for name in names:
            if name not in self.standing:
                raise CommandError(f"not standing {name}")

    def _check_ballot(self, number: int) -> None:
        if number not in self.votes:
            raise CommandError("unknown ballot")

    def _check_any_standing(self) -> None:
        if not self.standing:
            raise CommandError("no candidates")

    # Counting

    def _preferring(self, a: str, b: str) -> int:
        """Count the votes that prefer a to b."""
        return sum(
            ballot.count for ballot in self.votes.values() if ballot.top((a, b)) == a
        )

    def _scores(self, candidates: list[str]) -> dict[str, int]:
        """Score the candidates, in the order given, as if no others stood."""
        scores = dict.fromkeys(candidates, 0)
        for ballot in self.votes.values():
            ranked = [name for name in ballot.ranking if name in scores]
            for place, name in enumerate(ranked, start=1):
                scores[name] += ballot.count * (len(candidates) - place)
        return scores

    def _strongest_paths(self) -> dict[tuple[str, str], int]:
        strength: dict[tuple[str, str], int] = {}
        for a, b in permutations(self.standing, 2):
            support = self._preferring(a, b)
            strength[a, b] = support if support > self._preferring(b, a) else 0
        for middle in self.standing:
            others = [name for name in self.standing if name != middle]
            for a, b in permutations(others, 2):
                via_middle = min(strength[a, middle], strength[middle, b])
                strength[a, b] = max(strength[a, b], via_middle)
        return strength

    # Commands

    def stand(self, name: str) -> str:
        if name in self.standing:
            raise CommandError("already standing")
        if len(self.standing) == MAX_CANDIDATES:
            raise CommandError("too many candidates")
        self.standing.append(name)
        return f"{name} stands"

    def withdraw(self, name: str) -> str:
        self._check_standing([name])
        self.standing.remove(name)
        return f"{name} withdraws"

    def vote(self, count: int, *names: str) -> str:
        self._check_standing(names)
        check_distinct(names)
        self.last_ballot += 1
        self.votes[self.last_ballot] = Ballot(count, list(names))
        return f"ballot {self.last_ballot}"

    def amend(self, number: int, *names: str) -> str:
        self._check_ballot(number)
        self._check_standing(names)
        check_distinct(names)
        self.votes[number].ranking = list(names)
        return f"amended {number}"

    def spoil(self, number: int) -> str:
        self._check_ballot(number)
        del self.votes[number]
        return f"spoiled {number}"

    def ballots(self) -> str:
        lines = []
        for number, ballot in self.votes.items():
            ranking = ">".join(
                name if name in self.standing else f"({name})"
                for name in ballot.ranking
            )
            lines.append(f"{number} {ballot.count} {ranking}")
        return "\n".join(lines) or "none"

    def compare(self, a: str, b: str) -> str:
        self._check_standing([a, b])
        check_distinct([a, b])
        for_a, for_b = self._preferring(a, b), self._preferring(b, a)
        total = sum(ballot.count for ballot in self.votes.values())
        return f"{a} {for_a} {b} {for_b} neither {total - for_a - for_b}"

    def first(self) -> str:
        self._check_any_standing()
        tally = dict.fromkeys(self.standing, 0)
        for ballot in self.votes.values():
            if favourite := ballot.top(tally):
                tally[favourite] += ballot.count
        total = sum(tally.values())
        return "\n".join(
            f"{name} {tally[name]} {format_percentage(tally[name], total)}"
            for name in sorted(tally, key=tally.__getitem__, reverse=True)
        )

    def score(self) -> str:
        self._check_any_standing()
        scores = self._scores(self.standing)
        points = sorted(scores.values(), reverse=True)
        return "\n".join(
            f"{points.index(scores[name]) + 1} {name} {scores[name]}"
            for name in sorted(scores, key=scores.__getitem__, reverse=True)
        )

    def knockout(self) -> str:
        self._check_any_standing()
        remaining = self.standing
        lines = []
        while True:
            scores = self._scores(remaining)
            total = sum(scores.values())
            out = [name for name in remaining if scores[name] * len(remaining) < total]
            if not out:
                lines.append(f"left {' '.join(remaining)}")
                return "\n".join(lines)
            lines.append(f"out {' '.join(out)}")
            remaining = [name for name in remaining if name not in out]

    def beats(self) -> str:
        self._check_any_standing()
        strength = self._strongest_paths()
        ranks = dict.fromkeys(self.standing, 1)
        for a, b in permutations(self.standing, 2):
            if strength[a, b] > strength[b, a]:
                ranks[b] += 1
        return "\n".join(
            f"{ranks[name]} {name}" for name in sorted(ranks, key=ranks.__getitem__)
        )

    def seats(self, seats: int) -> str:
        self._check_any_standing()
        if len(self.standing) < seats:
            raise CommandError("not enough candidates")

        hopefuls = list(self.standing)
        parcels = [Parcel(b) for b in self.votes.values() if b.top(hopefuls)]
        turnout = sum(parcel.ballot.count for parcel in parcels)
        quota = (turnout // (seats + 1) + 1) * UNIT
        lines = [f"quota {format_weight(quota)}"]
        winners: list[str] = []
        round_number = 0

        while len(winners) < seats:
            round_number += 1
            held = dict.fromkeys(hopefuls, 0)
            for parcel in parcels:
                if holder := parcel.ballot.top(hopefuls):
                    held[holder] += parcel.ballot.count * parcel.weight
            holdings = ", ".join(f"{n} {format_weight(w)}" for n, w in held.items())
            lines.append(f"round {round_number}: {holdings}")

            by_weight = sorted(hopefuls, key=held.__getitem__, reverse=True)
            if len(hopefuls) <= seats - len(winners):
                winners += by_weight
                lines += [f"elect {name}" for name in by_weight]
                break

            leader, last = by_weight[0], by_weight[-1]
            if held[leader] >= quota:
                surplus = held[leader] - quota
                for parcel in parcels:
                    if parcel.ballot.top(hopefuls) == leader:
                        parcel.weight = parcel.weight * surplus // held[leader]
                winners.append(leader)
                hopefuls.remove(leader)
                lines.append(f"elect {leader}")
            else:
                hopefuls.remove(last)
                lines.append(f"exclude {last}")

        lines.append(f"winners {' '.join(winners)}")
        return "\n".join(lines)


@dataclass(frozen=True)
class Command:
    action: Callable[..., str]
    parsers: tuple[Callable[[str], int | str], ...] = ()
    repeats: bool = False  # whether the last argument may be given many times

    def parse(self, words: list[str]) -> list[int | str]:
        extra = len(words) - len(self.parsers)
        if extra < 0 or (extra > 0 and not self.repeats):
            raise CommandError("wrong arguments")
        parsers = self.parsers + self.parsers[-1:] * extra
        return [parse(word) for parse, word in zip(parsers, words)]


COMMANDS = {
    "stand": Command(Election.stand, (parse_name,)),
    "withdraw": Command(Election.withdraw, (parse_name,)),
    "vote": Command(Election.vote, (parse_number, parse_name), repeats=True),
    "amend": Command(Election.amend, (parse_number, parse_name), repeats=True),
    "spoil": Command(Election.spoil, (parse_number,)),
    "ballots": Command(Election.ballots),
    "compare": Command(Election.compare, (parse_name, parse_name)),
    "first": Command(Election.first),
    "score": Command(Election.score),
    "knockout": Command(Election.knockout),
    "beats": Command(Election.beats),
    "seats": Command(Election.seats, (parse_number,)),
}


def execute(election: Election, words: list[str]) -> str:
    name, *arguments = words
    if name not in COMMANDS:
        raise CommandError("unknown command")
    command = COMMANDS[name]
    return command.action(election, *command.parse(arguments))


def main() -> None:
    election = Election()
    for line in sys.stdin:
        words = [word for word in line.rstrip("\n").split(" ") if word]
        if not words:
            continue
        try:
            print(execute(election, words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
