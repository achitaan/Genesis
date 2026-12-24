"""League table from a season of results, with head-to-head tiebreaks and form guides."""
import sys
from collections import deque
from functools import cmp_to_key
from itertools import combinations, groupby


class Record:
    __slots__ = ("team", "played", "won", "drawn", "lost", "scored", "conceded",
                 "deduction", "form", "run", "best_run", "home_points", "away_points")

    def __init__(self, team):
        self.team = team
        self.played = self.won = self.drawn = self.lost = 0
        self.scored = self.conceded = self.deduction = 0
        self.home_points = self.away_points = 0
        self.form = deque(maxlen=5)
        self.run = self.best_run = 0

    @property
    def difference(self):
        return self.scored - self.conceded

    @property
    def points(self):
        return self.won * 3 + self.drawn - self.deduction

    def add(self, mine, theirs, at_home):
        self.played += 1
        self.scored += mine
        self.conceded += theirs
        if mine > theirs:
            self.won += 1
            gained, letter = 3, "W"
        elif mine == theirs:
            self.drawn += 1
            gained, letter = 1, "D"
        else:
            self.lost += 1
            gained, letter = 0, "L"
        if at_home:
            self.home_points += gained
        else:
            self.away_points += gained
        self.form.append(letter)
        self.run = self.run + 1 if letter != "L" else 0
        self.best_run = max(self.best_run, self.run)


class Match:
    def __init__(self, day, home, away, home_goals=None, away_goals=None):
        self.day = day
        self.home = home
        self.away = away
        self.score = None if home_goals is None else (home_goals, away_goals)

    def __str__(self):
        middle = "v" if self.score is None else "%d-%d" % self.score
        return f"R{self.day}: {self.home} {middle} {self.away}"


def parse(stream):
    teams, matches, deductions, problems = [], [], {}, []
    seen_pairs = set()
    day = 0
    for number, line in enumerate(stream, 1):
        text = line.strip()
        if not text or text[0] == "#":
            continue

        def complain(why):
            problems.append(f"{number}: {why} [{text}]")

        head, colon, tail = text.partition(":")
        if colon and head.lower() == "teams":
            for name in filter(None, (t.strip() for t in tail.split(","))):
                if name in teams:
                    complain(f"{name} entered twice")
                else:
                    teams.append(name)
        elif colon and head.lower() == "round":
            if tail.strip().isdigit() and int(tail) > day:
                day = int(tail)
            else:
                complain("rounds must increase")
        elif colon and head.lower() == "deduct":
            name, _, amount = tail.rpartition(" ")
            name = name.strip()
            if name not in teams or not amount.isdigit():
                complain("bad deduction")
            else:
                deductions[name] = deductions.get(name, 0) + int(amount)
        else:
            match = parse_match(text, teams, day)
            if isinstance(match, str):
                complain(match)
            elif (match.home, match.away) in seen_pairs:
                complain("fixture already recorded")
            else:
                seen_pairs.add((match.home, match.away))
                matches.append(match)
    return teams, matches, deductions, problems


def parse_match(text, teams, day):
    """Accepts 'Home 2-1 Away' or 'Home v Away'; returns a Match or an error string."""
    if day == 0:
        return "match before first round"
    words = text.split()
    for i, word in enumerate(words):
        goals = word.split("-")
        is_score = len(goals) == 2 and all(g.isdigit() for g in goals)
        if word != "v" and not is_score:
            continue
        home, away = " ".join(words[:i]), " ".join(words[i + 1:])
        unknown = [t for t in (home, away) if t not in teams]
        if unknown:
            return f"unknown team '{unknown[0]}'"
        if home == away:
            return "team cannot play itself"
        if word == "v":
            return Match(day, home, away)
        return Match(day, home, away, int(goals[0]), int(goals[1]))
    return "not a result"


def tabulate(teams, matches, deductions):
    table = {team: Record(team) for team in teams}
    for team, amount in deductions.items():
        table[team].deduction = amount
    for match in sorted(matches, key=lambda m: m.day):
        if match.score is None:
            continue
        home_goals, away_goals = match.score
        table[match.home].add(home_goals, away_goals, True)
        table[match.away].add(away_goals, home_goals, False)
    return table


def head_to_head(group, matches):
    """Mini-league among the tied teams: (points, goal difference) per team."""
    mini = {team: [0, 0] for team in group}
    for match in matches:
        if match.score is None or match.home not in mini or match.away not in mini:
            continue
        a, b = match.score
        for team, mine, theirs in ((match.home, a, b), (match.away, b, a)):
            mini[team][0] += 3 if mine > theirs else (1 if mine == theirs else 0)
            mini[team][1] += mine - theirs
    return mini


def rank(table, matches):
    def overall(record):
        return (-record.points, -record.difference, -record.scored)

    ordered = []
    notes = []
    for _, tied in groupby(sorted(table.values(), key=overall), key=overall):
        group = list(tied)
        if len(group) > 1:
            mini = head_to_head([r.team for r in group], matches)

            def compare(x, y):
                left, right = mini[x.team], mini[y.team]
                if left != right:
                    return -1 if left > right else 1
                return (x.team > y.team) - (x.team < y.team)

            group.sort(key=cmp_to_key(compare))
            for first, second in combinations(group, 2):
                if mini[first.team] == mini[second.team]:
                    notes.append(f"{first.team} and {second.team} cannot be separated; listed by name")
                else:
                    notes.append(f"{first.team} ahead of {second.team} on head-to-head")
        ordered.extend(group)
    return ordered, notes


def render(ordered):
    width = max([len(r.team) for r in ordered] + [4])
    header = f"{'#':>2} {'Team':<{width}}  P  W  D  L  GF  GA  GD Pts  Form"
    print(header)
    print("=" * len(header))
    for position, r in enumerate(ordered, 1):
        print(f"{position:>2} {r.team:<{width}} {r.played:>2} {r.won:>2} {r.drawn:>2} {r.lost:>2} "
              f"{r.scored:>3} {r.conceded:>3} {r.difference:>+3} {r.points:>3}  {''.join(r.form) or '-'}")


def highlights(table, matches):
    played = [m for m in matches if m.score is not None]
    if not played:
        print("No matches played yet.")
        return
    goals = sum(sum(m.score) for m in played)
    print(f"Matches: {len(played)}  goals: {goals}  per match: {goals / len(played):.2f}")
    biggest = max(played, key=lambda m: (abs(m.score[0] - m.score[1]), sum(m.score)))
    print("Biggest win:", biggest if biggest.score[0] != biggest.score[1] else "none")
    home_wins = sum(m.score[0] > m.score[1] for m in played)
    away_wins = sum(m.score[0] < m.score[1] for m in played)
    print(f"Home wins {home_wins}, away wins {away_wins}, draws {len(played) - home_wins - away_wins}")
    streak = max(table.values(), key=lambda r: r.best_run)
    print(f"Longest unbeaten run: {streak.team} ({streak.best_run})")
    traveller = max(table.values(), key=lambda r: r.away_points)
    print(f"Best travellers: {traveller.team} with {traveller.away_points} away points")


def crosstable(ordered, matches):
    """Home results down the side, away sides across the top."""
    results = {(m.home, m.away): m.score for m in matches}
    codes = {}
    for record in ordered:
        words = record.team.split()
        code = (words[0][0] + words[-1][:2] if len(words) > 1 else words[0][:3]).upper()
        while code in codes.values():
            code = code[:-1] + chr(ord(code[-1]) + 1)
        codes[record.team] = code
    print("\nHome \\ away " + " ".join(f"{codes[r.team]:>4}" for r in ordered))
    for row in ordered:
        cells = []
        for column in ordered:
            pair = (row.team, column.team)
            if row is column:
                cells.append("  x ")
            elif pair not in results:
                cells.append("  . ")
            elif results[pair] is None:
                cells.append("  ? ")
            else:
                cells.append("%2d-%d" % results[pair])
        print(f"{codes[row.team]:<11} " + " ".join(cells))


def outlook(ordered, matches):
    remaining = [m for m in matches if m.score is None]
    if not remaining:
        return
    print("\nStill to play:")
    for day, fixtures in groupby(sorted(remaining, key=lambda m: m.day), key=lambda m: m.day):
        print(f"  Round {day}: " + "; ".join(f"{m.home} v {m.away}" for m in fixtures))
    left = {r.team: 0 for r in ordered}
    for match in remaining:
        left[match.home] += 1
        left[match.away] += 1
    leader = ordered[0]
    contenders = [r.team for r in ordered if r.points + 3 * left[r.team] >= leader.points]
    if len(contenders) == 1:
        print(f"{leader.team} are champions.")
    else:
        print("Title contenders:", ", ".join(contenders))


def main():
    teams, matches, deductions, problems = parse(sys.stdin)
    if len(teams) < 2:
        print("Need at least two teams.")
    else:
        table = tabulate(teams, matches, deductions)
        ordered, notes = rank(table, matches)
        render(ordered)
        for note in notes:
            print("*", note)
        for team, amount in sorted(deductions.items()):
            print(f"* {team} deducted {amount} point{'s' if amount != 1 else ''}")
        print()
        highlights(table, matches)
        crosstable(ordered, matches)
        outlook(ordered, matches)
    if problems:
        print("\nIgnored input:")
        for problem in problems:
            print("  line", problem)


if __name__ == "__main__":
    main()
