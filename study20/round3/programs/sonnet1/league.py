#!/usr/bin/env python3
"""Build a league table from football results."""
import re
import sys

RESULT = re.compile(r"(.+?) (\d+)-(\d+) (.+)")


class Team:
    def __init__(self, name):
        self.name = name
        self.won = self.drawn = self.lost = 0
        self.scored = self.conceded = 0

    def record(self, scored, conceded):
        self.scored += scored
        self.conceded += conceded
        if scored > conceded:
            self.won += 1
        elif scored == conceded:
            self.drawn += 1
        else:
            self.lost += 1

    @property
    def played(self):
        return self.won + self.drawn + self.lost

    @property
    def difference(self):
        return self.scored - self.conceded

    @property
    def points(self):
        return 3 * self.won + self.drawn


def main():
    teams = {}
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        home, home_goals, away_goals, away = RESULT.fullmatch(line).groups()
        home_goals, away_goals = int(home_goals), int(away_goals)
        teams.setdefault(home, Team(home)).record(home_goals, away_goals)
        teams.setdefault(away, Team(away)).record(away_goals, home_goals)

    table = sorted(teams.values(),
                   key=lambda t: (-t.points, -t.difference, -t.scored, t.name))
    print("Pos Team P W D L GF GA GD Pts")
    for position, t in enumerate(table, 1):
        difference = f"+{t.difference}" if t.difference > 0 else str(t.difference)
        print(position, t.name, t.played, t.won, t.drawn, t.lost,
              t.scored, t.conceded, difference, t.points)


if __name__ == "__main__":
    main()
