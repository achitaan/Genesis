"""Turn a play-by-play record of a baseball game into a box score.

Input, one entry per line ('#' starts a comment):

    away Owls: Reed, Stone, Park ...     the nine batters in order
    home Bears: ...
    pitcher away Cole                    who pitches for the away team
    top 1  /  bottom 1                   a half inning begins
    Reed 1B                              batter and result
    Stone GO 6-3; Reed 1-2               '; ' moves runners: base-base
    Park 2B; Reed 2-H, Stone 1-X         H scores, X is out
    run Reed SB 2                        SB steal, CS caught, WP, PB, BK, PO
    sub home Lee for Diaz

Results: 1B 2B 3B HR, BB IBB HBP, K, GO FO (fielders may follow), FC, SF, SH,
DP and E.  Forced runners advance by themselves on walks, everybody scores on
a home run; all other movements must be written down.
"""

import re
import sys
from collections import Counter, defaultdict

HIT_BASES = {"1B": 1, "2B": 2, "3B": 3, "HR": 4}
WALKS = {"BB", "IBB", "HBP"}
OUTS = {"K", "GO", "FO", "SF", "SH", "DP"}
REACHES = {"FC", "E"}
NOT_AT_BAT = WALKS | {"SF", "SH"}
NO_RBI = {"E", "DP"}
RUNNING = {"SB", "CS", "WP", "PB", "BK", "PO"}
HOME_PLATE = 4
INNINGS = 9
BATTING_COLUMNS = ["AB", "R", "H", "RBI", "BB", "K"]
PITCHING_COLUMNS = ["H", "R", "BB", "K", "HR"]


class PlayError(Exception):
    """An entry that contradicts the rules or the situation."""


class Team:
    def __init__(self, side, name, players):
        self.side = side
        self.name = name
        self.lineup = players
        self.batters = list(players)  # everybody who played, in box score order
        self.next_batter = 0
        self.pitcher = None
        self.pitchers = []
        self.batting = defaultdict(Counter)
        self.pitching = defaultdict(Counter)
        self.runs_by_inning = []
        self.left_on_base = 0
        self.errors = 0

    @property
    def runs(self):
        return sum(self.runs_by_inning)

    @property
    def hits(self):
        return sum(line["H"] for line in self.batting.values())

    def set_pitcher(self, name):
        self.pitcher = name
        if name not in self.pitchers:
            self.pitchers.append(name)

    def substitute(self, new, old):
        if old not in self.lineup:
            raise PlayError(f"{old} is not in the lineup of the {self.name}")
        if new in self.batters:
            raise PlayError(f"{new} has already played")
        self.lineup[self.lineup.index(old)] = new
        self.batters.insert(self.batters.index(old) + 1, new)


class Game:
    """The state of play.

    `bases` maps an occupied base (1 to 3) to a pair: the runner and the
    pitcher who let him on, since a run counts against that pitcher.
    """

    def __init__(self):
        self.teams = {}
        self.half = None  # e.g. ("top", 3)
        self.outs = 0
        self.bases = {}
        self.extra_base_hits = defaultdict(Counter)
        self.log = []

    @property
    def batting(self):
        return self.teams["away" if self.half[0] == "top" else "home"]

    @property
    def fielding(self):
        return self.teams["home" if self.half[0] == "top" else "away"]

    @property
    def finished(self):
        """Is the game decided at this very moment?"""
        if self.half is None or self.half[1] < INNINGS:
            return False
        away, home = self.teams["away"].runs, self.teams["home"].runs
        inning_over = self.outs == 3
        if self.half[0] == "top":
            return inning_over and home > away
        return home > away or (inning_over and home != away)

    # ---- entries that set up the game

    def add_team(self, side, name, players):
        if self.half:
            raise PlayError("the game has begun already")
        if side in self.teams:
            raise PlayError(f"the {side} team is known already")
        if len(players) != 9:
            raise PlayError(f"a lineup has 9 batters, not {len(players)}")
        everybody = players + [p for team in self.teams.values() for p in team.lineup]
        repeated = [name for name, count in Counter(everybody).items() if count > 1]
        if repeated:
            raise PlayError(f"{repeated[0]} is listed twice")
        self.teams[side] = Team(side, name, players)

    def team(self, side):
        if side not in self.teams:
            raise PlayError(f"there is no {side} team yet")
        return self.teams[side]

    def start_half(self, part, inning):
        for side in ("away", "home"):
            if self.team(side).pitcher is None:
                raise PlayError(f"the {side} team has no pitcher")
        if self.half and self.outs < 3:
            raise PlayError(f"only {self.outs} out in the {self.half[0]} of {self.half[1]}")
        if self.finished:
            raise PlayError("the game is over")
        if self.half is None:
            expected = ("top", 1)
        elif self.half[0] == "top":
            expected = ("bottom", self.half[1])
        else:
            expected = ("top", self.half[1] + 1)
        if (part, inning) != expected:
            raise PlayError(f"expected the {expected[0]} of {expected[1]}")
        self.half = expected
        self.outs = 0
        self.bases = {}
        self.batting.runs_by_inning.append(0)

    # ---- plays

    def check_running(self):
        if self.half is None:
            raise PlayError("no inning has begun")
        if self.finished:
            raise PlayError("the game is over")
        if self.outs == 3:
            raise PlayError("three are out, the side must change")

    def plate_appearance(self, batter, result, moves):
        self.check_running()
        team = self.batting
        expected = team.lineup[team.next_batter]
        if batter != expected:
            raise PlayError(f"{expected} is at bat, not {batter}")
        if result == "DP" and self.outs == 2:
            raise PlayError("no double play with two out")
        if result in ("SF", "SH") and self.outs == 2:
            raise PlayError("no sacrifice with two out")
        if result == "SF" and "H" not in moves.values():
            raise PlayError("a sacrifice fly must bring a runner home")

        moves = self.complete_moves(result, moves)
        batter_base = HIT_BASES.get(result, 1 if result in WALKS | REACHES else 0)
        outs, bases, scorers = self.work_out(moves)
        if result in OUTS:
            outs += 1
        if result == "DP" and outs != 2:
            raise PlayError("a double play needs one runner marked X")
        if result == "FC" and outs == 0:
            raise PlayError("a fielder's choice needs a runner marked X")
        if self.outs + outs > 3:
            raise PlayError("that would be more than three out")
        if batter_base in bases:
            raise PlayError(f"{bases[batter_base][0]} is still on base {batter_base}")

        # Nothing was changed until here, so a refused play leaves no trace.
        pitcher = self.fielding.pitcher
        if batter_base == HOME_PLATE:
            scorers.append((batter, pitcher))
        elif batter_base:
            bases[batter_base] = (batter, pitcher)
        self.record_batter(batter, pitcher, result, len(scorers))
        team.next_batter = (team.next_batter + 1) % 9
        self.settle(outs, bases, scorers)

    def complete_moves(self, result, moves):
        """Add the movements that follow from the result itself."""
        moves = dict(moves)
        if result == "HR":
            return {base: "H" for base in self.bases}
        if result in WALKS:
            base = 1
            while base in self.bases:
                moves.setdefault(base, "H" if base == 3 else base + 1)
                base += 1
        return moves

    def work_out(self, moves):
        """Return the outs, the bases and the scorers after the movements."""
        for base in moves:
            if base not in self.bases:
                raise PlayError(f"nobody is on base {base}")
        bases = {base: who for base, who in self.bases.items() if base not in moves}
        outs, scorers = 0, []
        for base in sorted(moves, reverse=True):
            target = moves[base]
            if target == "X":
                outs += 1
            elif target == "H":
                scorers.append(self.bases[base])
            elif target <= base:
                raise PlayError(f"a runner cannot go from {base} to {target}")
            elif target in bases:
                raise PlayError(f"two runners on base {target}")
            else:
                bases[target] = self.bases[base]
        return outs, bases, scorers

    def record_batter(self, batter, pitcher, result, runs):
        batting = self.batting.batting[batter]
        pitching = self.fielding.pitching[pitcher]
        batting["PA"] += 1
        batting["AB"] += result not in NOT_AT_BAT
        if result in HIT_BASES:
            batting["H"] += 1
            pitching["H"] += 1
            if result != "1B":
                self.extra_base_hits[result][batter] += 1
            pitching["HR"] += result == "HR"
        if result in ("BB", "IBB"):
            batting["BB"] += 1
            pitching["BB"] += 1
        elif result == "K":
            batting["K"] += 1
            pitching["K"] += 1
        elif result == "E":
            self.fielding.errors += 1
        if result not in NO_RBI:
            batting["RBI"] += runs

    def settle(self, outs, bases, scorers):
        """Put the outcome of a play into effect."""
        for runner, pitcher in scorers:
            self.batting.batting[runner]["R"] += 1
            self.fielding.pitching[pitcher]["R"] += 1
        self.batting.runs_by_inning[-1] += len(scorers)
        self.fielding.pitching[self.fielding.pitcher]["OUTS"] += outs
        self.outs += outs
        self.bases = bases
        if self.outs == 3 or self.finished:
            self.batting.left_on_base += len(bases)
        if scorers:
            names = ", ".join(runner for runner, _ in scorers)
            away, home = self.teams["away"].runs, self.teams["home"].runs
            self.log.append(f"{self.half[0]} {self.half[1]}: {names} ({away}-{home})")

    def running_play(self, runner, kind, target):
        self.check_running()
        base = next((b for b, (name, _) in self.bases.items() if name == runner), None)
        if base is None:
            raise PlayError(f"{runner} is not on base")
        if kind in ("CS", "PO"):
            target = "X"
        elif target is None:
            raise PlayError(f"{kind} needs the base that was reached")
        outcome = self.work_out({base: target})
        if kind == "SB":
            self.batting.batting[runner]["SB"] += 1
        self.settle(*outcome)

    def substitute(self, side, new, old):
        self.team(side).substitute(new, old)
        # A pinch runner takes over the base as well.
        for base, (runner, pitcher) in self.bases.items():
            if runner == old and self.batting.side == side:
                self.bases[base] = (new, pitcher)


# ------------------------------------------------------------- reading


def parse_base(text):
    if text in ("H", "X"):
        return text
    if text in ("1", "2", "3"):
        return int(text)
    raise PlayError(f"no such base {text!r}")


def parse_moves(game, text):
    """Read 'Reed 1-2, Stone 2-H' into {1: 2, 2: 'H'}."""
    moves = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        match = re.fullmatch(r"(\w+) ([123])-(\w)", part)
        if not match:
            raise PlayError(f"cannot read the movement {part!r}")
        base = int(match[2])
        if game.bases.get(base, ("nobody",))[0] != match[1]:
            raise PlayError(f"{match[1]} is not on base {base}")
        moves[base] = parse_base(match[3])
    return moves


def enter(game, line):
    if match := re.fullmatch(r"(away|home) ([^:]+):(.*)", line):
        side, name, players = match.groups()
        game.add_team(side, name.strip(), [p.strip() for p in players.split(",")])
        return
    play, _, movements = line.partition(";")
    match play.split():
        case ["pitcher", ("away" | "home") as side, name]:
            game.team(side).set_pitcher(name)
        case ["sub", ("away" | "home") as side, new, "for", old]:
            game.substitute(side, new, old)
        case [("top" | "bottom") as part, inning] if inning.isdecimal():
            game.start_half(part, int(inning))
        case ["run", runner, kind, *target] if kind in RUNNING and len(target) < 2:
            game.running_play(runner, kind, parse_base(target[0]) if target else None)
        case [batter, result, *_] if result in HIT_BASES.keys() | WALKS | OUTS | REACHES:
            game.plate_appearance(batter, result, parse_moves(game, movements))
        case _:
            raise PlayError(f"cannot understand {line!r}")


# ------------------------------------------------------------- reports


def print_line_score(game):
    away, home = game.teams["away"], game.teams["home"]
    innings = max(len(away.runs_by_inning), INNINGS)
    print(" " * 12 + "".join(f"{i:3}" for i in range(1, innings + 1)) + "    R  H  E")
    for team in (away, home):
        cells = [str(r) for r in team.runs_by_inning]
        # The home team does not bat in the last inning when it is ahead.
        if game.finished and len(cells) < len(away.runs_by_inning):
            cells.append("x")
        cells += [""] * (innings - len(cells))
        row = "".join(f"{cell:>3}" for cell in cells)
        print(f"{team.name:<12}{row}  {team.runs:3}{team.hits:3}{team.errors:3}")


def print_batting(team):
    print(f"\n{team.name:<14}" + "".join(f"{c:>5}" for c in BATTING_COLUMNS))
    total = Counter()
    for name in team.batters:
        line = team.batting[name]
        total += line
        shown = name if name in team.lineup else f"{name} (out)"
        print(f"{shown:<14}" + "".join(f"{line[c]:5}" for c in BATTING_COLUMNS))
    print(f"{'total':<14}" + "".join(f"{total[c]:5}" for c in BATTING_COLUMNS))
    average = f"{total['H'] / total['AB']:.3f}" if total["AB"] else "-"
    print(f"average {average}, left on base {team.left_on_base}")


def print_pitching(team):
    print(f"\n{team.name + ' pitching':<18}{'IP':>5}" + "".join(f"{c:>5}" for c in PITCHING_COLUMNS))
    for name in team.pitchers:
        line = team.pitching[name]
        innings = f"{line['OUTS'] // 3}.{line['OUTS'] % 3}"
        print(f"{name:<18}{innings:>5}" + "".join(f"{line[c]:5}" for c in PITCHING_COLUMNS))


def print_notes(game):
    print()
    for kind in ("2B", "3B", "HR"):
        counts = game.extra_base_hits[kind]
        if counts:
            names = (n if c == 1 else f"{n} {c}" for n, c in sorted(counts.items()))
            print(f"{kind}: {', '.join(names)}")
    stealers = [
        f"{name} {line['SB']}"
        for team in game.teams.values()
        for name, line in team.batting.items()
        if line["SB"]
    ]
    if stealers:
        print(f"SB: {', '.join(stealers)}")
    if game.log:
        print("scoring")
    for entry in game.log:
        print(f"  {entry}")


def print_result(game):
    away, home = game.teams["away"], game.teams["home"]
    if not game.finished:
        part, inning = game.half
        print(f"not finished: {part} of inning {inning}, {game.outs} out")
        return
    winner, loser = (home, away) if home.runs > away.runs else (away, home)
    ending = " in the last at bat" if winner is home and game.half[0] == "bottom" else ""
    print(f"the {winner.name} win {winner.runs}-{loser.runs}{ending}")


def main():
    game = Game()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            enter(game, line)
        except PlayError as error:
            print(f"line {number}: {error}")
    if game.half is None:
        print("no game was played")
        return

    print_line_score(game)
    for team in game.teams.values():
        print_batting(team)
    for team in game.teams.values():
        print_pitching(team)
    print_notes(game)
    print_result(game)


if __name__ == "__main__":
    main()
