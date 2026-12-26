"""Sports league: table with layered tie-breakers, and fixture list.

Input:
    points WIN DRAW LOSS
    tiebreak rule,rule,...      (gd, gf, wins, away, h2h, fairplay)
    team CODE Full Name
    fixtures single|double
    result HOME AWAY H-A
    cards CODE YELLOW RED
    deduct CODE POINTS reason...
    table | schedule | form CODE

The defaults are 3/1/0 points and "gd,gf,h2h".  Teams that cannot be
separated share a position.
"""

import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from itertools import groupby, zip_longest

Rule = Callable[["League", str, Sequence[str]], int]
RULES: dict[str, Rule] = {}


def rule(name: str) -> Callable[[Rule], Rule]:
    """Register a tie-breaker; larger return values rank higher."""

    def register(func: Rule) -> Rule:
        RULES[name] = func
        return func

    return register


@dataclass(frozen=True, slots=True)
class Match:
    home: str
    away: str
    home_goals: int
    away_goals: int

    def goals(self, team: str) -> tuple[int, int]:
        """Return (scored, conceded) from the given team's point of view."""
        if team == self.home:
            return self.home_goals, self.away_goals
        return self.away_goals, self.home_goals

    def involves(self, team: str) -> bool:
        return team in (self.home, self.away)


@dataclass
class Record:
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    scored: int = 0
    conceded: int = 0
    away_goals: int = 0

    def add(self, match: Match, team: str) -> None:
        mine, theirs = match.goals(team)
        self.played += 1
        self.scored += mine
        self.conceded += theirs
        if team == match.away:
            self.away_goals += mine
        if mine > theirs:
            self.won += 1
        elif mine == theirs:
            self.drawn += 1
        else:
            self.lost += 1

    @property
    def difference(self) -> int:
        return self.scored - self.conceded


@dataclass
class League:
    teams: dict[str, str] = field(default_factory=dict)
    matches: list[Match] = field(default_factory=list)
    fair_play: dict[str, int] = field(default_factory=dict)
    deductions: dict[str, int] = field(default_factory=dict)
    scoring: tuple[int, int, int] = (3, 1, 0)
    tiebreaks: tuple[str, ...] = ("gd", "gf", "h2h")
    legs: int = 1

    def record(self, team: str) -> Record:
        total = Record()
        for match in self.matches:
            if match.involves(team):
                total.add(match, team)
        return total

    def points_from(self, record: Record) -> int:
        win, draw, loss = self.scoring
        return record.won * win + record.drawn * draw + record.lost * loss

    def points(self, team: str) -> int:
        return self.points_from(self.record(team)) - self.deductions.get(team, 0)

    def ranking(self) -> list[list[str]]:
        """Groups of codes, best first; a group of several is a true tie."""
        order = sorted(self.teams, key=lambda t: (-self.points(t), t))
        groups = []
        for _, level in groupby(order, key=self.points):
            groups.extend(self._separate(list(level), self.tiebreaks))
        return groups

    def _separate(self, tied: list[str], rules: Sequence[str]) -> Iterator[list[str]]:
        if len(tied) == 1 or not rules:
            yield tied
            return
        head, *tail = rules
        scores = {team: RULES[head](self, team, tied) for team in tied}
        ordered = sorted(tied, key=lambda t: (-scores[t], t))
        for _, level in groupby(ordered, key=scores.__getitem__):
            yield from self._separate(list(level), tail)

    @cached_property
    def rounds(self) -> list[list[tuple[str, str]]]:
        """Circle-method round robin; None marks the bye."""
        ring: list[str | None] = sorted(self.teams)
        if len(ring) % 2:
            ring.append(None)
        half = len(ring) // 2
        first_leg = []
        for number in range(len(ring) - 1):
            pairs = []
            for i, (a, b) in enumerate(zip(ring[:half], reversed(ring[half:]))):
                if a is None or b is None:
                    continue
                # Alternate the fixed team's venue to even out home games.
                pairs.append((b, a) if i == 0 and number % 2 else (a, b))
            first_leg.append(pairs)
            ring[1:] = [ring[-1], *ring[1:-1]]
        if self.legs == 1:
            return first_leg
        return first_leg + [[(away, home) for home, away in r] for r in first_leg]


@rule("gd")
def goal_difference(league: League, team: str, tied: Sequence[str]) -> int:
    return league.record(team).difference


@rule("gf")
def goals_for(league: League, team: str, tied: Sequence[str]) -> int:
    return league.record(team).scored


@rule("wins")
def most_wins(league: League, team: str, tied: Sequence[str]) -> int:
    return league.record(team).won


@rule("away")
def away_goals(league: League, team: str, tied: Sequence[str]) -> int:
    return league.record(team).away_goals


@rule("h2h")
def head_to_head(league: League, team: str, tied: Sequence[str]) -> int:
    """Points then goal difference, counting only matches among the tied."""
    mini = Record()
    for match in league.matches:
        if match.involves(team) and match.home in tied and match.away in tied:
            mini.add(match, team)
    return league.points_from(mini) * 1000 + mini.difference


@rule("fairplay")
def fair_play(league: League, team: str, tied: Sequence[str]) -> int:
    return -league.fair_play.get(team, 0)


def require_teams(league: League, *codes: str) -> None:
    if unknown := [c for c in codes if c not in league.teams]:
        raise ValueError(f"unknown team {', '.join(unknown)}")


def add_result(league: League, home: str, away: str, score: str) -> None:
    require_teams(league, home, away)
    if home == away:
        raise ValueError(f"{home} cannot play itself")
    left, dash, right = score.partition("-")
    if not (dash and left.isdecimal() and right.isdecimal()):
        raise ValueError(f"bad score {score!r}")
    meetings = sum(1 for m in league.matches if (m.home, m.away) == (home, away))
    either = sum(1 for m in league.matches if {m.home, m.away} == {home, away})
    if meetings or either >= league.legs:
        raise ValueError(f"{home} v {away} has already been played")
    league.matches.append(Match(home, away, int(left), int(right)))


def print_table(league: League) -> None:
    print(f"\n{'#':>3} {'Team':<20}{'P':>3}{'W':>3}{'D':>3}{'L':>3}"
          f"{'GF':>4}{'GA':>4}{'GD':>5}{'Pts':>5}")
    position = 1
    for group in league.ranking():
        for index, code in enumerate(group):
            r = league.record(code)
            label = "=" if index else str(position)
            mark = "*" if code in league.deductions else ""
            print(f"{label:>3} {league.teams[code]:<20.20}{r.played:>3}{r.won:>3}"
                  f"{r.drawn:>3}{r.lost:>3}{r.scored:>4}{r.conceded:>4}"
                  f"{r.difference:>+5}{league.points(code):>5}{mark}")
        position += len(group)
    for code, points in sorted(league.deductions.items()):
        print(f"  * {league.teams[code]}: {points} point(s) deducted")


def print_schedule(league: League) -> None:
    if len(league.teams) < 2:
        raise ValueError("need at least two teams for fixtures")
    played = {(m.home, m.away): f"{m.home_goals}-{m.away_goals}" for m in league.matches}
    print()
    for number, pairs in enumerate(league.rounds, 1):
        cells = []
        for home, away in pairs:
            score = played.get((home, away))
            if score is None and league.legs == 1 and (away, home) in played:
                # Single round robin: the venue was swapped on the day.
                score = "-".join(reversed(played[away, home].split("-")))
            cells.append(f"{home} {score or ' v '} {away}")
        print(f"Round {number:>2}: " + " | ".join(cells))
    total = sum(len(r) for r in league.rounds)
    print(f"{len(league.matches)} of {total} fixtures played")


def print_form(league: League, code: str) -> None:
    require_teams(league, code)
    letters = []
    for match in league.matches:
        if match.involves(code):
            mine, theirs = match.goals(code)
            letters.append("W" if mine > theirs else "L" if mine < theirs else "D")
    recent = "".join(letters[-5:]) or "no matches yet"
    print(f"form {league.teams[code]}: {recent}")


def execute(league: League, line: str) -> None:
    match line.split():
        case ["points", *values] if len(values) == 3:
            league.scoring = tuple(int(v) for v in values)
        case ["tiebreak", names]:
            chosen = tuple(names.split(","))
            if bad := [n for n in chosen if n not in RULES]:
                raise ValueError(f"unknown tie-break rule {bad[0]!r}")
            league.tiebreaks = chosen
        case ["team", code, first, *rest]:
            if code in league.teams:
                raise ValueError(f"team code {code} already used")
            league.teams[code] = " ".join([first, *rest])
            vars(league).pop("rounds", None)  # fixture cache is now stale
        case ["fixtures", ("single" | "double") as kind]:
            league.legs = 1 if kind == "single" else 2
            vars(league).pop("rounds", None)
        case ["result", home, away, score]:
            add_result(league, home, away, score)
        case ["cards", code, yellow, red]:
            require_teams(league, code)
            total = int(yellow) + 3 * int(red)
            league.fair_play[code] = league.fair_play.get(code, 0) + total
        case ["deduct", code, points, *reason] if reason:
            require_teams(league, code)
            league.deductions[code] = league.deductions.get(code, 0) + int(points)
            print(f"deduction: {league.teams[code]} -{int(points)} ({' '.join(reason)})")
        case ["table"]:
            print_table(league)
        case ["schedule"]:
            print_schedule(league)
        case ["form", code]:
            print_form(league, code)
        case [word, *_]:
            raise ValueError(f"cannot parse {word!r} line")


def main() -> None:
    league = League()
    failures = []
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            execute(league, line)
        except ValueError as error:
            failures.append((number, str(error)))
    if failures:
        print(f"\n{len(failures)} line(s) rejected:")
        for number, message in failures:
            print(f"  line {number}: {message}")


if __name__ == "__main__":
    main()
