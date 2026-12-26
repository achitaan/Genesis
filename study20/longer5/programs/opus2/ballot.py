"""Count ranked votes by several methods, driven by commands on standard input."""

import re
import sys
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from itertools import count, permutations

MAX_CANDIDATES = 20
UNIT = 1000  # vote weights are held as whole thousandths


class CommandError(Exception):
    """A command that fails; the message is what the user sees."""


@dataclass
class Ballot:
    votes: int
    ranking: list[str]

    def among(self, candidates: Collection[str]) -> list[str]:
        return [name for name in self.ranking if name in candidates]

    def prefers(self, a: str, b: str) -> bool:
        """Tell whether `a` is ranked, and `b` is ranked lower or not at all."""
        return next((name for name in self.ranking if name in (a, b)), None) == a


@dataclass
class Parcel:
    """Identical votes, of equal weight, during a `seats` count."""

    votes: int
    ranking: list[str]
    weight: int = UNIT

    def holder(self, hopefuls: Collection[str]) -> str | None:
        return next((name for name in self.ranking if name in hopefuls), None)


def ranked_lines(names: Iterable[str], rank: Callable[[str], int], suffix: Callable[[str], str]) -> str:
    """List names by rank; the sort is stable, so ties keep their order."""
    return "\n".join(f"{rank(name)} {name}{suffix(name)}" for name in sorted(names, key=rank))


class Election:
    def __init__(self) -> None:
        self.standing: list[str] = []
        self.papers: dict[int, Ballot] = {}
        self.ballot_numbers = count(1)

    def stand(self, name: str) -> str:
        if name in self.standing:
            raise CommandError("already standing")
        if len(self.standing) == MAX_CANDIDATES:
            raise CommandError("too many candidates")
        self.standing.append(name)
        return f"{name} stands"

    def withdraw(self, name: str) -> str:
        self._check_names([name])
        self.standing.remove(name)
        return f"{name} withdraws"

    def vote(self, votes: int, *ranking: str) -> str:
        self._check_names(ranking)
        number = next(self.ballot_numbers)
        self.papers[number] = Ballot(votes, list(ranking))
        return f"ballot {number}"

    def amend(self, number: int, *ranking: str) -> str:
        ballot = self._ballot(number)
        self._check_names(ranking)
        ballot.ranking = list(ranking)
        return f"amended {number}"

    def spoil(self, number: int) -> str:
        self._ballot(number)
        del self.papers[number]
        return f"spoiled {number}"

    def ballots(self) -> str:
        lines = []
        for number, ballot in self.papers.items():
            shown = (name if name in self.standing else f"({name})" for name in ballot.ranking)
            lines.append(f"{number} {ballot.votes} {'>'.join(shown)}")
        return "\n".join(lines) or "none"

    def compare(self, a: str, b: str) -> str:
        self._check_names([a, b])
        for_a, for_b = self._preferring(a, b), self._preferring(b, a)
        neither = sum(ballot.votes for ballot in self.papers.values()) - for_a - for_b
        return f"{a} {for_a} {b} {for_b} neither {neither}"

    def first(self) -> str:
        self._require_candidates()
        tally = dict.fromkeys(self.standing, 0)
        for ballot in self.papers.values():
            if ranking := ballot.among(tally):
                tally[ranking[0]] += ballot.votes
        total = sum(tally.values())

        def share(votes: int) -> str:
            tenths = (2000 * votes + total) // (2 * total) if total else 0
            return f"{tenths // 10}.{tenths % 10}"

        ordered = sorted(tally.items(), key=lambda item: -item[1])
        return "\n".join(f"{name} {votes} {share(votes)}%" for name, votes in ordered)

    def score(self) -> str:
        self._require_candidates()
        points = self._points(self.standing)

        def rank(name: str) -> int:
            return 1 + sum(other > points[name] for other in points.values())

        return ranked_lines(points, rank, lambda name: f" {points[name]}")

    def knockout(self) -> str:
        self._require_candidates()
        remaining = self.standing
        lines = []
        while True:
            points = self._points(remaining)
            total = sum(points.values())
            out = [name for name in remaining if points[name] * len(remaining) < total]
            if not out:
                lines.append(f"left {' '.join(remaining)}")
                return "\n".join(lines)
            lines.append(f"out {' '.join(out)}")
            remaining = [name for name in remaining if name not in out]

    def beats(self) -> str:
        self._require_candidates()
        strength = {}
        for a, b in permutations(self.standing, 2):
            votes = self._preferring(a, b)
            strength[a, b] = votes if votes > self._preferring(b, a) else 0
        # Widest paths, by the Floyd-Warshall scheme.
        for via in self.standing:
            for a, b in permutations(self.standing, 2):
                if via not in (a, b):
                    through = min(strength[a, via], strength[via, b])
                    strength[a, b] = max(strength[a, b], through)

        def rank(name: str) -> int:
            return 1 + sum(
                strength[other, name] > strength[name, other]
                for other in self.standing
                if other != name
            )

        return ranked_lines(self.standing, rank, lambda name: "")

    def seats(self, seats: int) -> str:
        self._require_candidates()
        if len(self.standing) < seats:
            raise CommandError("not enough candidates")

        parcels = [
            Parcel(ballot.votes, ranking)
            for ballot in self.papers.values()
            if (ranking := ballot.among(self.standing))
        ]
        quota = sum(parcel.votes for parcel in parcels) // (seats + 1) + 1
        lines = [f"quota {quota}.000"]
        quota *= UNIT
        hopefuls = list(self.standing)
        winners: list[str] = []

        for round_number in count(1):
            held = dict.fromkeys(hopefuls, 0)
            for parcel in parcels:
                if holder := parcel.holder(hopefuls):
                    held[holder] += parcel.votes * parcel.weight
            shown = ", ".join(f"{name} {w // UNIT}.{w % UNIT:03}" for name, w in held.items())
            lines.append(f"round {round_number}: {shown}")

            by_weight = sorted(hopefuls, key=lambda name: -held[name])
            highest, lowest = by_weight[0], by_weight[-1]
            if len(hopefuls) <= seats - len(winners):
                elected = by_weight
            elif held[highest] >= quota:
                elected = [highest]
                surplus = held[highest] - quota
                for parcel in parcels:
                    if parcel.holder(hopefuls) == highest:
                        parcel.weight = parcel.weight * surplus // held[highest]
                hopefuls.remove(highest)
            else:
                elected = []
                lines.append(f"exclude {lowest}")
                hopefuls.remove(lowest)

            lines += [f"elect {name}" for name in elected]
            winners += elected
            if len(winners) == seats:
                break

        lines.append(f"winners {' '.join(winners)}")
        return "\n".join(lines)

    def _ballot(self, number: int) -> Ballot:
        try:
            return self.papers[number]
        except KeyError:
            raise CommandError("unknown ballot") from None

    def _check_names(self, names: Iterable[str]) -> None:
        """Require every name to stand, then every name to be different."""
        for name in names:
            if name not in self.standing:
                raise CommandError(f"not standing {name}")
        seen = set()
        for name in names:
            if name in seen:
                raise CommandError(f"repeated {name}")
            seen.add(name)

    def _require_candidates(self) -> None:
        if not self.standing:
            raise CommandError("no candidates")

    def _preferring(self, a: str, b: str) -> int:
        return sum(ballot.votes for ballot in self.papers.values() if ballot.prefers(a, b))

    def _points(self, candidates: Collection[str]) -> dict[str, int]:
        points = dict.fromkeys(candidates, 0)
        for ballot in self.papers.values():
            for place, name in enumerate(ballot.among(candidates), start=1):
                points[name] += ballot.votes * (len(candidates) - place)
        return points


def parse_number(word: str) -> int:
    if not re.fullmatch(r"[0-9]{1,4}", word) or int(word) == 0:
        raise CommandError("bad number")
    return int(word)


def parse_name(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,10}", word):
        raise CommandError("bad name")
    return word


@dataclass(frozen=True)
class Command:
    action: Callable[..., str]
    parsers: tuple[Callable[[str], int | str], ...] = ()
    repeats_last: bool = False  # the last argument may be given many times

    def run(self, election: Election, words: list[str]) -> str:
        extra = len(words) - len(self.parsers)
        if extra < 0 or (extra > 0 and not self.repeats_last):
            raise CommandError("wrong arguments")
        parsers = self.parsers + self.parsers[-1:] * extra
        return self.action(election, *(parse(word) for parse, word in zip(parsers, words)))


COMMANDS = {
    "stand": Command(Election.stand, (parse_name,)),
    "withdraw": Command(Election.withdraw, (parse_name,)),
    "vote": Command(Election.vote, (parse_number, parse_name), repeats_last=True),
    "amend": Command(Election.amend, (parse_number, parse_name), repeats_last=True),
    "spoil": Command(Election.spoil, (parse_number,)),
    "ballots": Command(Election.ballots),
    "compare": Command(Election.compare, (parse_name, parse_name)),
    "first": Command(Election.first),
    "score": Command(Election.score),
    "knockout": Command(Election.knockout),
    "beats": Command(Election.beats),
    "seats": Command(Election.seats, (parse_number,)),
}


def main() -> None:
    election = Election()
    for line in sys.stdin:
        if not (words := line.split()):
            continue
        try:
            if words[0] not in COMMANDS:
                raise CommandError("unknown command")
            print(COMMANDS[words[0]].run(election, words[1:]))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
