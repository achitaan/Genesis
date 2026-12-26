"""Count ranked-choice elections: instant runoff, STV, Borda and pairwise.

Input:
  election NAME SEATS        begin an election (discards nothing already run)
  candidate NAME
  ballot [COUNT x] NAME > NAME > ...
  withdraw NAME
  count irv | stv | borda | condorcet
"""

import sys
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import combinations
from typing import Callable, Iterator


class InputError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Ballot:
    ranking: tuple[str, ...]
    copies: int = 1


@dataclass
class Election:
    name: str
    seats: int
    candidates: list[str] = field(default_factory=list)
    ballots: list[Ballot] = field(default_factory=list)
    withdrawn: set[str] = field(default_factory=set)

    @property
    def running(self) -> list[str]:
        return [c for c in self.candidates if c not in self.withdrawn]

    @property
    def votes(self) -> int:
        return sum(b.copies for b in self.ballots)


Method = Callable[[Election], Iterator[str]]
METHODS: dict[str, Method] = {}


def method(name: str):
    def register(function: Method) -> Method:
        METHODS[name] = function
        return function

    return register


def first_choice(ranking: tuple[str, ...], hopeful: set[str]) -> str | None:
    return next((name for name in ranking if name in hopeful), None)


def weakest(totals: dict, history: list[dict]) -> str:
    """Lowest total; ties go back through earlier rounds, then by name."""
    return min(
        totals,
        key=lambda name: (totals[name], [old.get(name, 0) for old in reversed(history)], name),
    )


def fmt(value: Fraction | int) -> str:
    if value == int(value):
        return str(int(value))
    return f"{float(value):.3f}"


def board(totals: dict) -> str:
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    return ", ".join(f"{name} {fmt(value)}" for name, value in ranked)


@method("irv")
def instant_runoff(election: Election) -> Iterator[str]:
    hopeful = set(election.running)
    history: list[dict] = []
    round_no = 0
    while hopeful:
        round_no += 1
        totals = dict.fromkeys(hopeful, 0)
        exhausted = 0
        for ballot in election.ballots:
            if (choice := first_choice(ballot.ranking, hopeful)) is None:
                exhausted += ballot.copies
            else:
                totals[choice] += ballot.copies
        yield f"round {round_no}: {board(totals)} (exhausted {exhausted})"
        leader = max(sorted(totals), key=totals.get)
        continuing = sum(totals.values())
        if totals[leader] * 2 > continuing:
            yield f"winner: {leader}"
            return
        if not continuing:
            break
        loser = weakest(totals, history)
        history.append(totals)
        hopeful.remove(loser)
        yield f"  eliminated {loser}"
    yield "no winner"


@method("stv")
def single_transferable(election: Election) -> Iterator[str]:
    """Droop quota with fractional (Gregory) surplus transfers."""
    hopeful = set(election.running)
    quota = election.votes // (election.seats + 1) + 1
    piles: list[tuple[Ballot, Fraction]] = [(b, Fraction(b.copies)) for b in election.ballots]
    elected: list[str] = []
    history: list[dict] = []
    yield f"quota: {quota}"
    stage = 0
    while len(elected) < election.seats and hopeful:
        if len(hopeful) <= election.seats - len(elected):
            for name in sorted(hopeful):
                yield f"elected without quota: {name}"
                elected.append(name)
            break
        stage += 1
        totals = {name: Fraction(0) for name in hopeful}
        holding: dict[str, list[int]] = {name: [] for name in hopeful}
        for index, (ballot, weight) in enumerate(piles):
            if choice := first_choice(ballot.ranking, hopeful):
                totals[choice] += weight
                holding[choice].append(index)
        yield f"stage {stage}: {board(totals)}"
        best = max(sorted(totals), key=totals.get)
        if totals[best] >= quota:
            ratio = (totals[best] - quota) / totals[best]
            for index in holding[best]:
                ballot, weight = piles[index]
                piles[index] = (ballot, weight * ratio)
            elected.append(best)
            hopeful.remove(best)
            yield f"  elected {best}, surplus {fmt(totals[best] - quota)}"
        else:
            loser = weakest(totals, history)
            hopeful.remove(loser)
            yield f"  eliminated {loser}"
        history.append(totals)
    yield f"elected: {', '.join(elected) or 'nobody'}"
    if len(elected) < election.seats:
        yield f"{election.seats - len(elected)} seat(s) left vacant"


@method("borda")
def borda(election: Election) -> Iterator[str]:
    names = election.running
    scores = Counter(dict.fromkeys(names, 0))
    for ballot in election.ballots:
        ranked = [n for n in ballot.ranking if n in names]
        for position, name in enumerate(ranked):
            scores[name] += (len(names) - 1 - position) * ballot.copies
    yield f"points: {board(scores)}"
    top = max(scores.values())
    leaders = sorted(n for n in names if scores[n] == top)
    yield f"winner: {leaders[0]}" if len(leaders) == 1 else f"tie: {', '.join(leaders)}"


def preference(ballots: list[Ballot], a: str, b: str) -> tuple[int, int]:
    """Votes preferring a to b and b to a; unranked means last."""
    for_a = for_b = 0
    for ballot in ballots:
        rank = {name: i for i, name in enumerate(ballot.ranking)}
        ra, rb = rank.get(a, len(rank)), rank.get(b, len(rank))
        if ra < rb:
            for_a += ballot.copies
        elif rb < ra:
            for_b += ballot.copies
    return for_a, for_b


@method("condorcet")
def condorcet(election: Election) -> Iterator[str]:
    names = sorted(election.running)
    wins = Counter(dict.fromkeys(names, 0))
    beaten: set[str] = set()
    for a, b in combinations(names, 2):
        x, y = preference(election.ballots, a, b)
        yield f"  {a} v {b}: {x}-{y}"
        if x > y:
            wins[a] += 1
            beaten.add(b)
        elif y > x:
            wins[b] += 1
            beaten.add(a)
        else:
            beaten.update((a, b))
    champions = [n for n in names if wins[n] == len(names) - 1]
    if champions:
        yield f"Condorcet winner: {champions[0]}"
    else:
        unbeaten = [n for n in names if n not in beaten]
        yield f"no Condorcet winner; unbeaten: {', '.join(unbeaten) or 'none'}"


def parse_ballot(election: Election, text: str) -> Ballot:
    copies = 1
    head, sep, tail = text.partition(" x ")
    if sep and head.strip().isdecimal():
        copies, text = int(head), tail
        if copies < 1:
            raise InputError("ballot count must be positive")
    ranking = tuple(part.strip() for part in text.split(">"))
    if not all(ranking):
        raise InputError("empty preference in ballot")
    for name in ranking:
        if name not in election.candidates:
            raise InputError(f"ballot names unknown candidate '{name}'")
    if len(set(ranking)) != len(ranking):
        raise InputError("ballot ranks a candidate twice")
    return Ballot(ranking, copies)


def interpret(lines) -> Iterator[str]:
    election: Election | None = None
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        verb, _, rest = line.partition(" ")
        rest = rest.strip()
        try:
            if verb == "election":
                name, _, seats = rest.rpartition(" ")
                if not name or not seats.isdecimal() or int(seats) < 1:
                    raise InputError("usage: election NAME SEATS")
                election = Election(name, int(seats))
                yield f"== {name} ({seats} seat(s))"
                continue
            if election is None:
                raise InputError("no election has been started")
            match verb:
                case "candidate":
                    if not rest or ">" in rest:
                        raise InputError("bad candidate name")
                    if rest in election.candidates:
                        raise InputError(f"{rest} is already standing")
                    election.candidates.append(rest)
                case "ballot":
                    election.ballots.append(parse_ballot(election, rest))
                case "withdraw":
                    if rest not in election.running:
                        raise InputError(f"'{rest}' is not running")
                    election.withdrawn.add(rest)
                    yield f"{rest} withdraws"
                case "count":
                    if rest not in METHODS:
                        raise InputError(f"unknown method '{rest}'")
                    if not election.ballots or not election.running:
                        raise InputError("nothing to count")
                    yield f"-- {rest}: {election.votes} votes"
                    yield from METHODS[rest](election)
                case _:
                    raise InputError(f"unknown instruction '{verb}'")
        except InputError as error:
            yield f"error on line {number}: {error}"


def main() -> None:
    for line in interpret(sys.stdin):
        print(line)


if __name__ == "__main__":
    main()
