"""Count ranked votes, driven by commands on standard input."""

import re
import sys
from dataclasses import dataclass

MAX_CANDIDATES = 20
UNIT = 1000  # weights are held as whole thousandths


class CommandError(Exception):
    pass


@dataclass
class Ballot:
    count: int
    ranking: list[str]


def parse_number(word: str) -> int:
    if re.fullmatch(r"[0-9]{1,4}", word) and int(word) > 0:
        return int(word)
    raise CommandError("bad number")


def parse_name(word: str) -> str:
    if re.fullmatch(r"[a-z]{1,10}", word):
        return word
    raise CommandError("bad name")


def thousandths(value: int) -> str:
    return f"{value // UNIT}.{value % UNIT:03}"


class Election:
    def __init__(self) -> None:
        self.standing: list[str] = []  # in standing order
        self.ballots: dict[int, Ballot] = {}
        self.issued = 0

    # Checks

    def require_standing(self, names: list[str]) -> None:
        for name in names:
            if name not in self.standing:
                raise CommandError(f"not standing {name}")

    def require_ranking(self, names: list[str]) -> None:
        self.require_standing(names)
        seen = set()
        for name in names:
            if name in seen:
                raise CommandError(f"repeated {name}")
            seen.add(name)

    def require_candidates(self) -> None:
        if not self.standing:
            raise CommandError("no candidates")

    def require_ballot(self, number: int) -> Ballot:
        if number not in self.ballots:
            raise CommandError("unknown ballot")
        return self.ballots[number]

    # Commands that change the election

    def stand(self, name: str) -> None:
        if name in self.standing:
            raise CommandError("already standing")
        if len(self.standing) >= MAX_CANDIDATES:
            raise CommandError("too many candidates")
        self.standing.append(name)
        print(f"{name} stands")

    def withdraw(self, name: str) -> None:
        self.require_standing([name])
        self.standing.remove(name)
        print(f"{name} withdraws")

    def vote(self, count: int, *names: str) -> None:
        self.require_ranking(list(names))
        self.issued += 1
        self.ballots[self.issued] = Ballot(count, list(names))
        print(f"ballot {self.issued}")

    def amend(self, number: int, *names: str) -> None:
        ballot = self.require_ballot(number)
        self.require_ranking(list(names))
        ballot.ranking = list(names)
        print(f"amended {number}")

    def spoil(self, number: int) -> None:
        self.require_ballot(number)
        del self.ballots[number]
        print(f"spoiled {number}")

    # Reports

    def list_ballots(self) -> None:
        for number, ballot in sorted(self.ballots.items()):
            ranking = ">".join(
                name if name in self.standing else f"({name})"
                for name in ballot.ranking)
            print(number, ballot.count, ranking)
        if not self.ballots:
            print("none")

    def preferences(self, a: str, b: str) -> tuple[int, int]:
        """Votes preferring a to b, and b to a. Ranked beats unranked."""
        for_a = for_b = 0
        for ballot in self.ballots.values():
            for name in ballot.ranking:
                if name == a:
                    for_a += ballot.count
                    break
                if name == b:
                    for_b += ballot.count
                    break
        return for_a, for_b

    def compare(self, a: str, b: str) -> None:
        self.require_ranking([a, b])
        for_a, for_b = self.preferences(a, b)
        total = sum(ballot.count for ballot in self.ballots.values())
        print(a, for_a, b, for_b, "neither", total - for_a - for_b)

    def first(self) -> None:
        self.require_candidates()
        votes = dict.fromkeys(self.standing, 0)
        for ballot in self.ballots.values():
            if top := next((n for n in ballot.ranking if n in votes), None):
                votes[top] += ballot.count
        total = sum(votes.values())
        for name in sorted(votes, key=votes.get, reverse=True):
            # Tenths of a percent, halves rounded up.
            share = (2000 * votes[name] + total) // (2 * total) if total else 0
            print(f"{name} {votes[name]} {share // 10}.{share % 10}%")

    def points(self, candidates: list[str]) -> dict[str, int]:
        """Borda scores as if only these candidates stood."""
        points = dict.fromkeys(candidates, 0)
        for ballot in self.ballots.values():
            ranked = [n for n in ballot.ranking if n in points]
            for place, name in enumerate(ranked, start=1):
                points[name] += (len(candidates) - place) * ballot.count
        return points

    def score(self) -> None:
        self.require_candidates()
        points = self.points(self.standing)
        for name in sorted(points, key=points.get, reverse=True):
            rank = 1 + sum(p > points[name] for p in points.values())
            print(rank, name, points[name])

    def knockout(self) -> None:
        self.require_candidates()
        remaining = self.standing
        while True:
            points = self.points(remaining)
            total = sum(points.values())
            out = [n for n in remaining if points[n] * len(remaining) < total]
            if not out:
                break
            print("out", *out)
            remaining = [n for n in remaining if n not in out]
        print("left", *remaining)

    def beats(self) -> None:
        self.require_candidates()
        names = self.standing
        strength = {}
        for a in names:
            for b in names:
                x, y = self.preferences(a, b) if a != b else (0, 0)
                strength[a, b] = x if x > y else 0
        # Widest paths, by Floyd-Warshall.
        for via in names:
            for a in names:
                for b in names:
                    through = min(strength[a, via], strength[via, b])
                    strength[a, b] = max(strength[a, b], through)
        ranks = {
            b: 1 + sum(strength[a, b] > strength[b, a] for a in names)
            for b in names
        }
        for name in sorted(names, key=ranks.get):
            print(ranks[name], name)

    def seats(self, seats: int) -> None:
        self.require_candidates()
        if seats > len(self.standing):
            raise CommandError("not enough candidates")

        # Each pile is [number of votes, weight of each, ranking].
        piles = [[b.count, UNIT, b.ranking] for b in self.ballots.values()]
        continuing = list(self.standing)
        valid = sum(count for count, _, ranking in piles
                    if any(n in continuing for n in ranking))
        quota = valid // (seats + 1) + 1
        print(f"quota {quota}.000")

        def holder(ranking: list[str]) -> str | None:
            return next((n for n in ranking if n in continuing), None)

        elected: list[str] = []
        round_number = 0
        while len(elected) < seats:
            round_number += 1
            held = dict.fromkeys(continuing, 0)
            for count, weight, ranking in piles:
                if name := holder(ranking):
                    held[name] += count * weight
            totals = ", ".join(f"{n} {thousandths(w)}" for n, w in held.items())
            print(f"round {round_number}: {totals}")

            if len(continuing) <= seats - len(elected):
                for name in sorted(held, key=held.get, reverse=True):
                    elected.append(name)
                    print(f"elect {name}")
                continue

            # max and min keep the first of equals, hence reversed() for min.
            leader = max(held, key=held.get)
            if held[leader] >= quota * UNIT:
                surplus = held[leader] - quota * UNIT
                for pile in piles:
                    if holder(pile[2]) == leader:
                        pile[1] = pile[1] * surplus // held[leader]
                elected.append(leader)
                continuing.remove(leader)
                print(f"elect {leader}")
            else:
                loser = min(reversed(continuing), key=held.get)
                continuing.remove(loser)
                print(f"exclude {loser}")
        print("winners", *elected)


# Each command: method, fixed argument parsers, parser for any further words.
COMMANDS = {
    "stand": (Election.stand, [parse_name], None),
    "withdraw": (Election.withdraw, [parse_name], None),
    "vote": (Election.vote, [parse_number, parse_name], parse_name),
    "amend": (Election.amend, [parse_number, parse_name], parse_name),
    "spoil": (Election.spoil, [parse_number], None),
    "ballots": (Election.list_ballots, [], None),
    "compare": (Election.compare, [parse_name, parse_name], None),
    "first": (Election.first, [], None),
    "score": (Election.score, [], None),
    "knockout": (Election.knockout, [], None),
    "beats": (Election.beats, [], None),
    "seats": (Election.seats, [parse_number], None),
}


def execute(election: Election, words: list[str]) -> None:
    command, *args = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers, extra = COMMANDS[command]
    surplus = len(args) - len(parsers)
    if surplus < 0 or (surplus and not extra):
        raise CommandError("wrong arguments")
    parsers = parsers + [extra] * surplus
    action(election, *[parse(arg) for parse, arg in zip(parsers, args)])


def main() -> None:
    election = Election()
    for line in sys.stdin:
        if words := [w for w in line.rstrip("\n").split(" ") if w]:
            try:
                execute(election, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
