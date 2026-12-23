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
    goals_for: int = 0
    goals_against: int = 0

    def record(self, scored, conceded):
        self.goals_for += scored
        self.goals_against += conceded
        if scored > conceded:
            self.wins += 1
        elif scored == conceded:
            self.draws += 1
        else:
            self.losses += 1

    @property
    def played(self):
        return self.wins + self.draws + self.losses

    @property
    def difference(self):
        return self.goals_for - self.goals_against

    @property
    def points(self):
        return 3 * self.wins + self.draws


def main():
    teams = {}
    for line in sys.stdin:
        match = RESULT.fullmatch(line.strip())
        if not match:
            continue
        home, home_goals, away_goals, away = match.groups()
        home_goals, away_goals = int(home_goals), int(away_goals)
        teams.setdefault(home, Team(home)).record(home_goals, away_goals)
        teams.setdefault(away, Team(away)).record(away_goals, home_goals)

    ranking = sorted(
        teams.values(),
        key=lambda t: (-t.points, -t.difference, -t.goals_for, t.name),
    )

    print("Pos Team P W D L GF GA GD Pts")
    for position, team in enumerate(ranking, 1):
        difference = f"{team.difference:+d}" if team.difference else "0"
        print(
            position, team.name, team.played,
            team.wins, team.draws, team.losses,
            team.goals_for, team.goals_against, difference, team.points,
        )


if __name__ == "__main__":
    main()
