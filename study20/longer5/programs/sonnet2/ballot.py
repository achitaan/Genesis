"""Count ranked votes, driven by commands on standard input."""

import re
import sys
from dataclasses import dataclass
from itertools import count

MAX_CANDIDATES = 20
UNIT = 1000  # weights are held in thousandths of a vote


class CommandError(Exception):
    pass


@dataclass
class Ballot:
    votes: int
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
        self.standing: list[str] = []
        self.ballots: dict[int, Ballot] = {}
        self.ids = count(1)

    # Checks

    def require_standing(self, *names: str) -> None:
        for name in names:
            if name not in self.standing:
                raise CommandError(f"not standing {name}")

    def require_ranking(self, names: tuple[str, ...]) -> None:
        self.require_standing(*names)
        seen = set()
        for name in names:
            if name in seen:
                raise CommandError(f"repeated {name}")
            seen.add(name)

    def require_ballot(self, number: int) -> None:
        if number not in self.ballots:
            raise CommandError("unknown ballot")

    def require_candidates(self) -> None:
        if not self.standing:
            raise CommandError("no candidates")

    # Counting helpers

    def preferences(self, a: str, b: str) -> int:
        """Number of votes ranking a above b; ranked beats unranked."""
        return sum(
            ballot.votes
            for ballot in self.ballots.values()
            if a in ballot.ranking
            and (b not in ballot.ranking or ballot.ranking.index(a) < ballot.ranking.index(b))
        )

    def points(self, candidates: list[str]) -> dict[str, int]:
        totals = dict.fromkeys(candidates, 0)
        for ballot in self.ballots.values():
            ranked = (name for name in ballot.ranking if name in totals)
            for place, name in enumerate(ranked, 1):
                totals[name] += ballot.votes * (len(candidates) - place)
        return totals

    # Commands

    def stand(self, name: str) -> None:
        if name in self.standing:
            raise CommandError("already standing")
        if len(self.standing) >= MAX_CANDIDATES:
            raise CommandError("too many candidates")
        self.standing.append(name)
        print(f"{name} stands")

    def withdraw(self, name: str) -> None:
        self.require_standing(name)
        self.standing.remove(name)
        print(f"{name} withdraws")

    def vote(self, votes: int, *names: str) -> None:
        self.require_ranking(names)
        number = next(self.ids)
        self.ballots[number] = Ballot(votes, list(names))
        print(f"ballot {number}")

    def amend(self, number: int, *names: str) -> None:
        self.require_ballot(number)
        self.require_ranking(names)
        self.ballots[number].ranking = list(names)
        print(f"amended {number}")

    def spoil(self, number: int) -> None:
        self.require_ballot(number)
        del self.ballots[number]
        print(f"spoiled {number}")

    def list_ballots(self) -> None:
        for number, ballot in sorted(self.ballots.items()):
            ranking = ">".join(n if n in self.standing else f"({n})" for n in ballot.ranking)
            print(number, ballot.votes, ranking)
        if not self.ballots:
            print("none")

    def compare(self, a: str, b: str) -> None:
        self.require_ranking((a, b))
        for_a, for_b = self.preferences(a, b), self.preferences(b, a)
        total = sum(ballot.votes for ballot in self.ballots.values())
        print(f"{a} {for_a} {b} {for_b} neither {total - for_a - for_b}")

    def first(self) -> None:
        self.require_candidates()
        totals = dict.fromkeys(self.standing, 0)
        for ballot in self.ballots.values():
            if top := next((n for n in ballot.ranking if n in totals), None):
                totals[top] += ballot.votes
        overall = sum(totals.values())
        for name, votes in sorted(totals.items(), key=lambda item: -item[1]):
            tenths = (2000 * votes + overall) // (2 * overall) if overall else 0
            print(f"{name} {votes} {tenths // 10}.{tenths % 10}%")

    def score(self) -> None:
        self.require_candidates()
        totals = self.points(self.standing)
        for name, points in sorted(totals.items(), key=lambda item: -item[1]):
            rank = 1 + sum(other > points for other in totals.values())
            print(rank, name, points)

    def knockout(self) -> None:
        self.require_candidates()
        remaining = list(self.standing)
        while True:
            totals = self.points(remaining)
            overall = sum(totals.values())
            out = [n for n in remaining if totals[n] * len(remaining) < overall]
            if not out:
                break
            print("out", *out)
            remaining = [n for n in remaining if n not in out]
        print("left", *remaining)

    def beats(self) -> None:
        self.require_candidates()
        names = self.standing
        support = {(a, b): self.preferences(a, b) for a in names for b in names if a != b}
        strength = {
            (a, b): votes if votes > support[b, a] else 0
            for (a, b), votes in support.items()
        }
        # Widest paths, Floyd-Warshall style.
        for via in names:
            for a in names:
                for b in names:
                    if len({a, b, via}) == 3:
                        through = min(strength[a, via], strength[via, b])
                        strength[a, b] = max(strength[a, b], through)
        ranks = {
            name: 1 + sum(strength[o, name] > strength[name, o] for o in names if o != name)
            for name in names
        }
        for name in sorted(names, key=ranks.__getitem__):
            print(ranks[name], name)

    def seats(self, places: int) -> None:
        self.require_candidates()
        if places > len(self.standing):
            raise CommandError("not enough candidates")
        hopefuls = list(self.standing)

        def choice(ranking: list[str]) -> str | None:
            return next((n for n in ranking if n in hopefuls), None)

        # Each pile is [votes, weight per vote, ranking, current holder].
        piles = [
            [ballot.votes, UNIT, ballot.ranking, holder]
            for ballot in self.ballots.values()
            if (holder := choice(ballot.ranking))
        ]
        quota = sum(pile[0] for pile in piles) // (places + 1) + 1
        print(f"quota {quota}.000")
        threshold = quota * UNIT
        winners: list[str] = []
        for round_number in count(1):
            held = dict.fromkeys(hopefuls, 0)
            for votes, weight, _, holder in piles:
                if holder in held:
                    held[holder] += votes * weight
            listing = ", ".join(f"{n} {thousandths(w)}" for n, w in held.items())
            print(f"round {round_number}: {listing}")

            if len(hopefuls) <= places - len(winners):
                for name in sorted(hopefuls, key=lambda n: -held[n]):
                    print(f"elect {name}")
                    winners.append(name)
                break

            leader = max(hopefuls, key=held.__getitem__)
            elected = held[leader] >= threshold
            if elected:
                chosen = leader
                winners.append(chosen)
                print(f"elect {chosen}")
            else:
                # min keeps the first of equals, so search from the latest standing.
                chosen = min(reversed(hopefuls), key=held.__getitem__)
                print(f"exclude {chosen}")
            hopefuls.remove(chosen)
            if len(winners) == places:
                break

            for pile in piles:
                if pile[3] == chosen:
                    if elected:
                        pile[1] = pile[1] * (held[chosen] - threshold) // held[chosen]
                    pile[3] = choice(pile[2])
        print("winners", *winners)


# command: (handler, parsers for the leading words, parser for any further words)
COMMANDS = {
    "stand": (Election.stand, (parse_name,), None),
    "withdraw": (Election.withdraw, (parse_name,), None),
    "vote": (Election.vote, (parse_number, parse_name), parse_name),
    "amend": (Election.amend, (parse_number, parse_name), parse_name),
    "spoil": (Election.spoil, (parse_number,), None),
    "ballots": (Election.list_ballots, (), None),
    "compare": (Election.compare, (parse_name, parse_name), None),
    "first": (Election.first, (), None),
    "score": (Election.score, (), None),
    "knockout": (Election.knockout, (), None),
    "beats": (Election.beats, (), None),
    "seats": (Election.seats, (parse_number,), None),
}


def execute(election: Election, words: list[str]) -> None:
    command, *args = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    handler, parsers, extra = COMMANDS[command]
    surplus = len(args) - len(parsers)
    if surplus < 0 or (surplus and not extra):
        raise CommandError("wrong arguments")
    all_parsers = [*parsers, *([extra] * surplus)]
    handler(election, *[parse(arg) for parse, arg in zip(all_parsers, args)])


def main() -> None:
    election = Election()
    for line in sys.stdin:
        if words := [word for word in line.rstrip("\r\n").split(" ") if word]:
            try:
                execute(election, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
