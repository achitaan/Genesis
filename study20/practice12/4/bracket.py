"""Single elimination tournament bracket with seeding.

Commands:

    team NAME RATING       enter a team (before the draw)
    withdraw NAME          remove a team (before the draw)
    draw [rating|random N] seed teams and build the bracket (N is a random seed)
    result MATCH A B       record the score of a match, e.g. result R1M2 3 1
    undo MATCH             erase a result if nothing later depends on it
    simulate N             play every open match using seeded random scores
    bracket                print the bracket
    pending                list matches ready to be played
    path NAME              show a team's run
    standings              print final places so far
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass, field
from enum import Enum


class TournamentError(Exception):
    """A command that the tournament rules do not allow."""


class Status(Enum):
    WAITING = "waiting"
    READY = "ready"
    PLAYED = "played"
    BYE = "bye"


@dataclass(frozen=True)
class Team:
    name: str
    rating: int


@dataclass
class Match:
    round: int
    slot: int
    teams: list[Team | None] = field(default_factory=lambda: [None, None])
    score: tuple[int, int] | None = None
    bye: bool = False

    @property
    def label(self) -> str:
        return f"R{self.round}M{self.slot + 1}"

    @property
    def status(self) -> Status:
        if self.bye:
            return Status.BYE
        if self.score is not None:
            return Status.PLAYED
        if all(self.teams):
            return Status.READY
        return Status.WAITING

    @property
    def winner(self) -> Team | None:
        if self.bye:
            return self.teams[0] or self.teams[1]
        if self.score is None:
            return None
        return self.teams[0] if self.score[0] > self.score[1] else self.teams[1]

    @property
    def loser(self) -> Team | None:
        if self.bye or self.score is None:
            return None
        return self.teams[1] if self.score[0] > self.score[1] else self.teams[0]


def seed_order(size: int) -> list[int]:
    """Return seed numbers in bracket order so that 1 and 2 can only meet last."""
    order = [1]
    while len(order) < size:
        total = len(order) * 2 + 1
        order = [s for seed in order for s in (seed, total - seed)]
    return order


class Bracket:
    def __init__(self, seeds: list[Team]) -> None:
        self.seeds = {team.name: number for number, team in enumerate(seeds, start=1)}
        size = 1
        while size < len(seeds):
            size *= 2
        self.rounds: list[list[Match]] = []
        width, number = size // 2, 1
        while width:
            self.rounds.append([Match(number, slot) for slot in range(width)])
            width //= 2
            number += 1
        self._place(seeds, size)

    def _place(self, seeds: list[Team], size: int) -> None:
        positions = [seeds[s - 1] if s <= len(seeds) else None for s in seed_order(size)]
        for match, (home, away) in zip(self.rounds[0], zip(positions[::2], positions[1::2])):
            match.teams = [home, away]
            if home is None or away is None:
                match.bye = True
                self._advance(match)

    def matches(self) -> list[Match]:
        return [match for matches in self.rounds for match in matches]

    def find(self, label: str) -> Match:
        for match in self.matches():
            if match.label == label.upper():
                return match
        raise TournamentError(f"no match '{label}'")

    def parent(self, match: Match) -> Match | None:
        if match.round == len(self.rounds):
            return None
        return self.rounds[match.round][match.slot // 2]

    def _advance(self, match: Match) -> None:
        parent = self.parent(match)
        if parent is not None:
            parent.teams[match.slot % 2] = match.winner

    def record(self, label: str, home: int, away: int) -> Match:
        match = self.find(label)
        if match.status is not Status.READY:
            raise TournamentError(f"{match.label} is {match.status.value}, not ready")
        if home < 0 or away < 0:
            raise TournamentError("scores cannot be negative")
        if home == away:
            raise TournamentError("a knockout match cannot end level")
        match.score = (home, away)
        self._advance(match)
        return match

    def undo(self, label: str) -> Match:
        match = self.find(label)
        if match.status is not Status.PLAYED:
            raise TournamentError(f"{match.label} has no result to undo")
        parent = self.parent(match)
        if parent is not None:
            if parent.score is not None:
                raise TournamentError(f"undo {parent.label} first")
            parent.teams[match.slot % 2] = None
        match.score = None
        return match

    @property
    def champion(self) -> Team | None:
        return self.rounds[-1][0].winner

    def round_name(self, number: int) -> str:
        remaining = len(self.rounds) - number
        names = {0: "Final", 1: "Semifinals", 2: "Quarterfinals"}
        return names.get(remaining, f"Round {number}")

    def describe(self, team: Team | None, bye: bool = False) -> str:
        if team is None:
            return "(bye)" if bye else "?"
        return f"[{self.seeds[team.name]}] {team.name}"


class Tournament:
    def __init__(self) -> None:
        self.teams: dict[str, Team] = {}
        self.bracket: Bracket | None = None

    def require_open(self) -> None:
        if self.bracket is not None:
            raise TournamentError("the draw has already been made")

    def require_bracket(self) -> Bracket:
        if self.bracket is None:
            raise TournamentError("no draw yet")
        return self.bracket

    def add(self, name: str, rating: str) -> str:
        self.require_open()
        if name in self.teams:
            raise TournamentError(f"'{name}' is already entered")
        value = int(rating)
        if not 0 <= value <= 3000:
            raise TournamentError("rating must be between 0 and 3000")
        self.teams[name] = Team(name, value)
        return f"entered {name} ({value})"

    def withdraw(self, name: str) -> str:
        self.require_open()
        if self.teams.pop(name, None) is None:
            raise TournamentError(f"'{name}' is not entered")
        return f"withdrew {name}"

    def draw(self, mode: str = "rating", seed: str = "0") -> str:
        self.require_open()
        if len(self.teams) < 2:
            raise TournamentError("at least two teams are needed")
        entrants = sorted(self.teams.values(), key=lambda t: (-t.rating, t.name))
        if mode == "random":
            random.Random(int(seed)).shuffle(entrants)
        elif mode != "rating":
            raise TournamentError(f"unknown draw mode '{mode}'")
        self.bracket = Bracket(entrants)
        byes = sum(m.bye for m in self.bracket.rounds[0])
        return f"draw made: {len(entrants)} teams, {len(self.bracket.rounds)} rounds, {byes} byes"

    def result(self, label: str, home: str, away: str) -> str:
        bracket = self.require_bracket()
        match = bracket.record(label, int(home), int(away))
        text = f"{match.label}: {match.winner.name} beat {match.loser.name} {max(match.score)}-{min(match.score)}"
        if bracket.seeds[match.winner.name] > bracket.seeds[match.loser.name]:
            text += " (upset)"
        if bracket.champion:
            text += f"\nchampion: {bracket.champion.name}"
        return text

    def undo(self, label: str) -> str:
        return f"cleared {self.require_bracket().undo(label).label}"

    def simulate(self, seed: str) -> str:
        bracket = self.require_bracket()
        rng = random.Random(int(seed))
        lines = []
        for match in bracket.matches():
            if match.status is not Status.READY:
                continue
            home, away = match.teams
            odds = 1 / (1 + 10 ** ((away.rating - home.rating) / 400))
            winning, losing = rng.randint(2, 5), rng.randint(0, 1)
            score = (winning, losing) if rng.random() < odds else (losing, winning)
            lines.append(self.result(match.label, str(score[0]), str(score[1])))
        return "\n".join(lines) or "nothing left to play"

    def show(self) -> str:
        bracket = self.require_bracket()
        lines = []
        for number, matches in enumerate(bracket.rounds, start=1):
            lines.append(f"-- {bracket.round_name(number)} --")
            for match in matches:
                home, away = (bracket.describe(t, match.bye) for t in match.teams)
                score = f"{match.score[0]}-{match.score[1]}" if match.score else match.status.value
                lines.append(f"  {match.label:<5} {home:<18} v {away:<18} {score}")
        return "\n".join(lines)

    def pending(self) -> str:
        ready = [m for m in self.require_bracket().matches() if m.status is Status.READY]
        if not ready:
            return "no matches pending"
        return "pending: " + ", ".join(
            f"{m.label} ({m.teams[0].name} v {m.teams[1].name})" for m in ready
        )

    def path(self, name: str) -> str:
        bracket = self.require_bracket()
        if name not in bracket.seeds:
            raise TournamentError(f"'{name}' is not in the draw")
        lines = [f"path of {name} (seed {bracket.seeds[name]}):"]
        for match in bracket.matches():
            names = [t.name if t else None for t in match.teams]
            if name not in names:
                continue
            side = names.index(name)
            opponent = names[1 - side]
            stage = bracket.round_name(match.round)
            if match.bye:
                lines.append(f"  {stage}: bye")
            elif match.score:
                outcome = "won" if match.winner.name == name else "lost"
                own, other = match.score[side], match.score[1 - side]
                lines.append(f"  {stage}: {outcome} {own}-{other} v {opponent}")
            else:
                lines.append(f"  {stage}: to play {opponent or 'TBD'}")
        return "\n".join(lines)

    def standings(self) -> str:
        bracket = self.require_bracket()
        places: list[tuple[int, int, str]] = []
        if bracket.champion:
            places.append((1, bracket.seeds[bracket.champion.name], bracket.champion.name))
        for number, matches in enumerate(bracket.rounds, start=1):
            place = 2 ** (len(bracket.rounds) - number) + 1
            for match in matches:
                if match.loser:
                    places.append((place, bracket.seeds[match.loser.name], match.loser.name))
        if not places:
            return "no places decided"
        return "\n".join(f"{place:>3}. {name}" for place, _, name in sorted(places))


COMMANDS = {
    "team": (Tournament.add, (2,)),
    "withdraw": (Tournament.withdraw, (1,)),
    "draw": (Tournament.draw, (0, 1, 2)),
    "result": (Tournament.result, (3,)),
    "undo": (Tournament.undo, (1,)),
    "simulate": (Tournament.simulate, (1,)),
    "bracket": (Tournament.show, (0,)),
    "pending": (Tournament.pending, (0,)),
    "path": (Tournament.path, (1,)),
    "standings": (Tournament.standings, (0,)),
}


def main() -> None:
    tournament = Tournament()
    for number, raw in enumerate(sys.stdin, start=1):
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        name, *args = words
        try:
            if name not in COMMANDS:
                raise TournamentError(f"unknown command '{name}'")
            method, arities = COMMANDS[name]
            if len(args) not in arities:
                raise TournamentError(f"wrong number of arguments for '{name}'")
            print(method(tournament, *args))
        except TournamentError as exc:
            print(f"line {number}: error: {exc}")
        except ValueError:
            print(f"line {number}: error: expected a whole number")


if __name__ == "__main__":
    main()
