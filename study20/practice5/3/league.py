"""Football league tables from a list of results, in a functional style.

  win POINTS | draw POINTS              change the scoring (before any result)
  team CODE NAME...
  match ROUND HOME AWAY SCORE           SCORE like 2-1
  forfeit ROUND HOME AWAY LOSER         awarded as 3-0 against LOSER
  deduct CODE POINTS REASON...
  table [home|away]
  upto ROUND                            table as it stood after ROUND
  form CODE
  versus CODE CODE
  records
"""

import re
import sys
from collections import defaultdict
from functools import reduce
from itertools import groupby
from typing import NamedTuple

SCORE = re.compile(r"(\d{1,2})-(\d{1,2})")


class Match(NamedTuple):
    round: int
    home: str
    away: str
    home_goals: int
    away_goals: int
    forfeited: bool = False


class Row(NamedTuple):
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    scored: int = 0
    conceded: int = 0

    @property
    def difference(self):
        return self.scored - self.conceded


class Season(NamedTuple):
    teams: dict
    matches: tuple = ()
    penalties: tuple = ()
    win: int = 3
    draw: int = 1


class BadLine(Exception):
    pass


def add_result(row, goals):
    scored, conceded = goals
    return Row(
        row.played + 1,
        row.won + (scored > conceded),
        row.drawn + (scored == conceded),
        row.lost + (scored < conceded),
        row.scored + scored,
        row.conceded + conceded,
    )


def sides(match, venue=None):
    """Yield (team, (for, against)) for the sides that count under venue."""
    if venue in (None, "home"):
        yield match.home, (match.home_goals, match.away_goals)
    if venue in (None, "away"):
        yield match.away, (match.away_goals, match.home_goals)


def tally(teams, matches, venue=None):
    results = defaultdict(list)
    for match in matches:
        for team, goals in sides(match, venue):
            results[team].append(goals)
    return {code: reduce(add_result, results[code], Row()) for code in teams}


def points(season, row):
    return row.won * season.win + row.drawn * season.draw


def penalty_for(season, code):
    return sum(amount for team, amount, _ in season.penalties if team == code)


def head_to_head(season, tied, matches):
    """Points and goal difference counting only games among the tied teams."""
    between = [m for m in matches if m.home in tied and m.away in tied]
    rows = tally(tied, between)
    return {code: (points(season, rows[code]), rows[code].difference) for code in tied}


def standings(season, matches, venue=None):
    rows = tally(season.teams, matches, venue)
    penalise = venue is None

    def total(code):
        return points(season, rows[code]) - (penalty_for(season, code) if penalise else 0)

    def primary(code):
        return total(code), rows[code].difference, rows[code].scored

    ordered = []
    for _, group in groupby(sorted(season.teams, key=primary, reverse=True), key=primary):
        tied = list(group)
        if len(tied) > 1:
            mini = head_to_head(season, set(tied), matches)
            tied.sort(key=lambda c: (-mini[c][0], -mini[c][1], season.teams[c]))
        ordered.extend(tied)
    return [(code, rows[code], total(code)) for code in ordered]


def render(season, table, title):
    header = f"{'#':>2} {'Team':<18}{'P':>3}{'W':>3}{'D':>3}{'L':>3}{'GF':>4}{'GA':>4}{'GD':>5}{'Pts':>5}"
    body = (
        f"{place:>2} {season.teams[code]:<18}{r.played:>3}{r.won:>3}{r.drawn:>3}{r.lost:>3}"
        f"{r.scored:>4}{r.conceded:>4}{r.difference:>+5}{pts:>5}"
        for place, (code, r, pts) in enumerate(table, 1)
    )
    return [title, header, *body]


def number(text, lowest=0, highest=99):
    if not text.isdecimal() or not lowest <= int(text) <= highest:
        raise BadLine(f"'{text}' should be a number from {lowest} to {highest}")
    return int(text)


def known(season, *codes):
    for code in codes:
        if code not in season.teams:
            raise BadLine(f"unknown team {code}")
    return codes


def new_match(season, round_text, home, away, goals, forfeited=False):
    round_no = number(round_text, 1, 60)
    known(season, home, away)
    if home == away:
        raise BadLine("a team cannot play itself")
    for played in season.matches:
        if (played.home, played.away) == (home, away):
            raise BadLine(f"{home} v {away} already has a result")
        if played.round == round_no and {home, away} & {played.home, played.away}:
            raise BadLine(f"one of these teams already played in round {round_no}")
    match = Match(round_no, home, away, *goals, forfeited)
    return season._replace(matches=(*season.matches, match))


def form_guide(season, code):
    games = sorted((m for m in season.matches if code in (m.home, m.away)), key=lambda m: m.round)
    letters = []
    for match in games:
        scored, conceded = next(g for t, g in sides(match) if t == code)
        letters.append("W" if scored > conceded else "D" if scored == conceded else "L")
    streak = 0
    for letter in reversed(letters):
        if letter != letters[-1]:
            break
        streak += 1
    latest = f"{streak}{letters[-1]}" if letters else "none"
    return f"{season.teams[code]}: {' '.join(letters[-5:]) or '-'} (streak {latest})"


def versus(season, first, second):
    meetings = [m for m in season.matches if {m.home, m.away} == {first, second}]
    lines = [f"{season.teams[first]} v {season.teams[second]}: {len(meetings)} meeting(s)"]
    lines += [
        f"  round {m.round}: {m.home} {m.home_goals}-{m.away_goals} {m.away}"
        + (" (forfeit)" if m.forfeited else "")
        for m in meetings
    ]
    return lines


def records(season):
    real = [m for m in season.matches if not m.forfeited]
    if not real:
        return ["no matches played"]
    biggest = max(real, key=lambda m: (abs(m.home_goals - m.away_goals), m.home_goals + m.away_goals))
    busiest = max(real, key=lambda m: m.home_goals + m.away_goals)
    goals = sum(m.home_goals + m.away_goals for m in real)
    show = lambda m: f"{m.home} {m.home_goals}-{m.away_goals} {m.away} (round {m.round})"
    return [
        f"biggest margin: {show(biggest)}",
        f"most goals: {show(busiest)}",
        f"goals per game: {goals / len(real):.2f}",
    ]


def step(season, words):
    """Apply one command, returning the new season and any lines to print."""
    match words:
        case [("win" | "draw") as what, value]:
            if season.matches:
                raise BadLine("scoring cannot change after results are in")
            return season._replace(**{what: number(value, 0, 10)}), []
        case ["team", code, *name] if name:
            if code in season.teams:
                raise BadLine(f"team code {code} is taken")
            return season._replace(teams={**season.teams, code: " ".join(name)}), []
        case ["match", round_no, home, away, score]:
            if not (found := SCORE.fullmatch(score)):
                raise BadLine(f"bad score '{score}'")
            goals = int(found[1]), int(found[2])
            return new_match(season, round_no, home, away, goals), []
        case ["forfeit", round_no, home, away, loser]:
            if loser not in (home, away):
                raise BadLine(f"{loser} is not playing in that match")
            goals = (0, 3) if loser == home else (3, 0)
            return new_match(season, round_no, home, away, goals, True), []
        case ["deduct", code, amount, *reason] if reason:
            known(season, code)
            entry = (code, number(amount, 1, 30), " ".join(reason))
            return season._replace(penalties=(*season.penalties, entry)), []
        case ["table"]:
            lines = render(season, standings(season, season.matches), "League table")
            lines += [f"  * {c} docked {n}: {why}" for c, n, why in season.penalties]
            return season, lines
        case ["table", ("home" | "away") as venue]:
            table = standings(season, season.matches, venue)
            return season, render(season, table, f"{venue.title()} table")
        case ["upto", round_text]:
            limit = number(round_text, 1, 60)
            early = [m for m in season.matches if m.round <= limit]
            return season, render(season, standings(season, early), f"After round {limit}")
        case ["form", code]:
            known(season, code)
            return season, [form_guide(season, code)]
        case ["versus", first, second]:
            if first == second:
                raise BadLine("versus needs two different teams")
            return season, versus(season, *known(season, first, second))
        case ["records"]:
            return season, records(season)
        case _:
            raise BadLine(f"cannot understand '{' '.join(words)}'")


def main():
    season = Season(teams={})
    for index, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            season, output = step(season, words)
        except BadLine as problem:
            output = [f"line {index}: {problem}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
