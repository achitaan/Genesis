"""Build a football league table from match results."""
import re
import sys
from dataclasses import dataclass

RESULT = re.compile(r"(.+) (\d+)-(\d+) (.+)")


@dataclass
class Team:
    name: str
    wins: int = 0
    draws: int = 0
    losses: int = 0
    scored: int = 0
    conceded: int = 0

    @property
    def played(self):
        return self.wins + self.draws + self.losses

    @property
    def difference(self):
        return self.scored - self.conceded

    @property
    def points(self):
        return 3 * self.wins + self.draws

    def record(self, scored, conceded):
        self.scored += scored
        self.conceded += conceded
        if scored > conceded:
            self.wins += 1
        elif scored == conceded:
            self.draws += 1
        else:
            self.losses += 1


def main():
    teams = {}
    for line in sys.stdin:
        match = RESULT.fullmatch(line.strip())
        if not match:
            continue
        home, home_goals, away, away_goals = match.group(1, 2, 4, 3)
        home_goals, away_goals = int(home_goals), int(away_goals)
        teams.setdefault(home, Team(home)).record(home_goals, away_goals)
        teams.setdefault(away, Team(away)).record(away_goals, home_goals)

    table = sorted(
        teams.values(),
        key=lambda t: (-t.points, -t.difference, -t.scored, t.name),
    )
    print("Pos Team P W D L GF GA GD Pts")
    for position, t in enumerate(table, 1):
        difference = f"{t.difference:+d}" if t.difference else "0"
        print(position, t.name, t.played, t.wins, t.draws, t.losses,
              t.scored, t.conceded, difference, t.points)


if __name__ == "__main__":
    main()
