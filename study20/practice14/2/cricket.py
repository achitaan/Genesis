"""Cricket scorer: turns ball-by-ball notation into full scorecards.

    match OVERS [TITLE ...]             limited-overs match, must come first
    team NAME: PLAYER, PLAYER, ...      batting order; two teams are needed
    innings TEAM                        TEAM comes in to bat
    over BOWLER: BALL BALL ...          deliveries, may be split over many lines
    batter PLAYER                       choose the next batter out of order
    score                               one-line summary of the innings so far
    card                                scorecard of the current innings
    result                              who won, and by how much

A BALL is one of
    .            no run                 1 .. 6      runs off the bat
    wd, wd2      wide (total extras)    nb, nb4     no ball (plus runs off the bat)
    b2, lb1      byes, leg byes
    Wb  Wl  Wh           bowled, leg before wicket, hit wicket
    Wc:FIELDER  Ws:KEEPER   caught, stumped
    Wr:FIELDER  Wr1:FIELDER run out (after completing some runs); the striker goes
"""

import re
import sys
from dataclasses import dataclass, field

BALLS_PER_OVER = 6


class ScoringError(Exception):
    """The scorer wrote something that cannot have happened."""


# --- deliveries ------------------------------------------------------------


@dataclass(frozen=True)
class Delivery:
    """What one ball was worth, already broken down by who is credited."""

    symbol: str
    bat_runs: int = 0
    extra_kind: str | None = None
    extra_runs: int = 0
    runs_ran: int = 0  # decides whether the batters changed ends
    wicket: str | None = None
    fielder: str | None = None

    @property
    def legal(self) -> bool:
        return self.extra_kind not in ("wd", "nb")

    @property
    def total(self) -> int:
        return self.bat_runs + self.extra_runs

    @property
    def charged_to_bowler(self) -> int:
        return self.bat_runs + (0 if self.legal else self.extra_runs)


WICKETS = {
    "b": "bowled",
    "l": "lbw",
    "h": "hit wicket",
    "c": "caught",
    "s": "stumped",
    "r": "run out",
}
WICKETS_NEEDING_FIELDER = {"c", "s", "r"}
BALL_PATTERN = re.compile(
    r"(?P<dot>\.)|(?P<runs>[1-6])|(?P<kind>wd|nb|lb|b)(?P<extra>\d?)"
    r"|W(?P<out>[blhcsr])(?P<ran>[123]?)(?::(?P<fielder>\w+))?"
)


def parse_ball(symbol: str) -> Delivery:
    match = BALL_PATTERN.fullmatch(symbol)
    if match is None:
        raise ScoringError(f"cannot read ball '{symbol}'")
    if match["dot"]:
        return Delivery(symbol)
    if match["runs"]:
        runs = int(match["runs"])
        return Delivery(symbol, bat_runs=runs, runs_ran=runs)
    if match["kind"]:
        return _parse_extra(symbol, match["kind"], int(match["extra"] or 0))
    return _parse_wicket(symbol, match["out"], int(match["ran"] or 0), match["fielder"])


def _parse_extra(symbol: str, kind: str, amount: int) -> Delivery:
    if kind == "wd":
        total = amount or 1
        return Delivery(symbol, extra_kind=kind, extra_runs=total, runs_ran=total - 1)
    if kind == "nb":
        return Delivery(symbol, bat_runs=amount, extra_kind=kind, extra_runs=1, runs_ran=amount)
    if amount == 0:
        raise ScoringError(f"'{symbol}' needs a number of runs")
    return Delivery(symbol, extra_kind=kind, extra_runs=amount, runs_ran=amount)


def _parse_wicket(symbol: str, letter: str, ran: int, fielder: str | None) -> Delivery:
    if ran and letter != "r":
        raise ScoringError(f"no runs can be completed when a batter is {WICKETS[letter]}")
    if (fielder is not None) != (letter in WICKETS_NEEDING_FIELDER):
        verb = "needs" if fielder is None else "does not take"
        raise ScoringError(f"'{symbol}' {verb} a fielder")
    return Delivery(symbol, bat_runs=ran, runs_ran=ran, wicket=WICKETS[letter], fielder=fielder)


# --- people ----------------------------------------------------------------


@dataclass
class Team:
    name: str
    players: list[str]


@dataclass
class Batter:
    name: str
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    dismissal: str = "not out"

    @property
    def is_out(self) -> bool:
        return self.dismissal != "not out"

    @property
    def strike_rate(self) -> float:
        return 100 * self.runs / self.balls if self.balls else 0.0

    def face(self, ball: Delivery) -> None:
        if ball.extra_kind != "wd":
            self.balls += 1
        self.runs += ball.bat_runs
        self.fours += ball.bat_runs == 4
        self.sixes += ball.bat_runs == 6


@dataclass
class Bowler:
    name: str
    balls: int = 0
    runs: int = 0
    wickets: int = 0
    maidens: int = 0
    wides: int = 0
    no_balls: int = 0

    @property
    def economy(self) -> float:
        return BALLS_PER_OVER * self.runs / self.balls if self.balls else 0.0

    def bowl(self, ball: Delivery) -> None:
        self.balls += ball.legal
        self.runs += ball.charged_to_bowler
        self.wides += ball.extra_runs if ball.extra_kind == "wd" else 0
        self.no_balls += ball.extra_kind == "nb"
        if ball.wicket not in (None, "run out"):
            self.wickets += 1


def format_overs(balls: int) -> str:
    whole, rest = divmod(balls, BALLS_PER_OVER)
    return f"{whole}.{rest}" if rest else str(whole)


# --- innings ---------------------------------------------------------------


@dataclass
class Partnership:
    wicket: int
    names: tuple[str, str]
    runs: int = 0
    balls: int = 0


@dataclass
class OverInProgress:
    bowler: Bowler
    legal_balls: int = 0
    conceded: int = 0
    symbols: list[str] = field(default_factory=list)


class Innings:
    def __init__(self, batting: Team, bowling: Team, max_overs: int, target: int | None) -> None:
        self.batting = batting
        self.bowling = bowling
        self.max_balls = max_overs * BALLS_PER_OVER
        self.bowler_limit = max(1, -(-max_overs // 5))  # one fifth of the overs
        self.target = target
        self.total = 0
        self.legal_balls = 0
        self.extras = dict.fromkeys(("b", "lb", "wd", "nb"), 0)
        self.batters = {name: Batter(name) for name in batting.players[:2]}
        self.bowlers: dict[str, Bowler] = {}
        self.striker, self.partner = self.batters.values()
        self.partnerships = [Partnership(1, (self.striker.name, self.partner.name))]
        self.falls: list[str] = []
        self.over: OverInProgress | None = None
        self.previous_bowler: Bowler | None = None

    @property
    def wickets(self) -> int:
        return len(self.falls)

    @property
    def all_out(self) -> bool:
        return self.wickets == len(self.batting.players) - 1

    @property
    def finished(self) -> bool:
        chased = self.target is not None and self.total >= self.target
        return self.all_out or chased or self.legal_balls == self.max_balls

    def start_or_continue_over(self, name: str) -> None:
        if self.finished:
            raise ScoringError("the innings is over")
        if name not in self.bowling.players:
            raise ScoringError(f"{name} does not play for {self.bowling.name}")
        if self.over is not None:
            if self.over.bowler.name != name:
                raise ScoringError(f"{self.over.bowler.name} has not finished the over")
            return
        bowler = self.bowlers.get(name, Bowler(name))
        if bowler is self.previous_bowler:
            raise ScoringError(f"{name} cannot bowl two overs in a row")
        if bowler.balls >= self.bowler_limit * BALLS_PER_OVER:
            raise ScoringError(f"{name} has already bowled {self.bowler_limit} overs")
        self.bowlers[name] = bowler
        self.over = OverInProgress(bowler)

    def play(self, ball: Delivery) -> None:
        if self.finished:
            raise ScoringError(f"ball '{ball.symbol}' comes after the end of the innings")
        if self.over is None:
            raise ScoringError(f"ball '{ball.symbol}' is one too many for the over")
        if ball.fielder is not None and ball.fielder not in self.bowling.players:
            raise ScoringError(f"{ball.fielder} is not fielding for {self.bowling.name}")

        self.total += ball.total
        self.legal_balls += ball.legal
        if ball.extra_kind:
            self.extras[ball.extra_kind] += ball.extra_runs
        self.striker.face(ball)
        self.over.bowler.bowl(ball)
        self.over.symbols.append(ball.symbol)
        self.over.legal_balls += ball.legal
        self.over.conceded += ball.charged_to_bowler
        self.partnerships[-1].runs += ball.total
        self.partnerships[-1].balls += ball.legal

        if ball.wicket:
            self._dismiss(ball)
        if ball.runs_ran % 2:
            self._change_ends()
        if self.over.legal_balls == BALLS_PER_OVER:
            self._end_over()

    def send_in(self, name: str) -> None:
        """Replace the batter who has just come in by another one."""
        newest = list(self.batters.values())[-1]
        if self.wickets == 0 or newest.balls or newest.is_out:
            raise ScoringError("no new batter is due")
        if name not in self.batting.players:
            raise ScoringError(f"{name} does not play for {self.batting.name}")
        if name in self.batters:
            raise ScoringError(f"{name} has already batted")
        del self.batters[newest.name]
        replacement = self.batters[name] = Batter(name)
        if self.striker is newest:
            self.striker = replacement
        else:
            self.partner = replacement
        self.partnerships[-1].names = (self.partnerships[-1].names[0], name)

    def _dismiss(self, ball: Delivery) -> None:
        bowler = self.over.bowler.name
        self.striker.dismissal = {
            "caught": f"c {ball.fielder} b {bowler}",
            "stumped": f"st {ball.fielder} b {bowler}",
            "run out": f"run out ({ball.fielder})",
            "bowled": f"b {bowler}",
        }.get(ball.wicket, f"{ball.wicket} b {bowler}")
        if ball.fielder == bowler and ball.wicket == "caught":
            self.striker.dismissal = f"c & b {bowler}"
        overs = format_overs(self.legal_balls)
        self.falls.append(f"{self.wickets + 1}-{self.total} ({self.striker.name}, {overs} ov)")
        if self.all_out:
            return
        name = next(player for player in self.batting.players if player not in self.batters)
        self.striker = self.batters[name] = Batter(name)
        self.partnerships.append(Partnership(self.wickets + 1, (self.partner.name, name)))

    def _change_ends(self) -> None:
        self.striker, self.partner = self.partner, self.striker

    def _end_over(self) -> None:
        over = self.over
        over.bowler.maidens += over.conceded == 0
        number = self.legal_balls // BALLS_PER_OVER
        print(f"  over {number:2} {over.bowler.name:10} {' '.join(over.symbols):28} {self.score()}")
        self.previous_bowler = over.bowler
        self.over = None
        self._change_ends()

    def score(self) -> str:
        return f"{self.total}/{self.wickets}"


# --- output ----------------------------------------------------------------


def summary(innings: Innings) -> str:
    text = f"{innings.batting.name} {innings.score()} after {format_overs(innings.legal_balls)} overs"
    if innings.legal_balls:
        text += f", run rate {BALLS_PER_OVER * innings.total / innings.legal_balls:.2f}"
    if innings.target is not None and not innings.finished:
        needed = innings.target - innings.total
        left = innings.max_balls - innings.legal_balls
        text += f", need {needed} from {left} balls ({BALLS_PER_OVER * needed / left:.2f} an over)"
    return text


def print_card(innings: Innings) -> None:
    print(f"--- {innings.batting.name} innings ---")
    print(f"{'batting':10} {'':24} {'R':>4}{'B':>4}{'4s':>4}{'6s':>4}{'SR':>8}")
    for batter in innings.batters.values():
        print(f"{batter.name:10} {batter.dismissal:24} {batter.runs:4}{batter.balls:4}"
              f"{batter.fours:4}{batter.sixes:4}{batter.strike_rate:8.1f}")
    extras = innings.extras
    detail = ", ".join(f"{kind} {runs}" for kind, runs in extras.items() if runs)
    print(f"{'extras':10} {f'({detail})' if detail else '':24} {sum(extras.values()):4}")
    print(f"{'total':10} {format_overs(innings.legal_balls) + ' overs':24} {innings.score():>4}")
    waiting = [name for name in innings.batting.players if name not in innings.batters]
    if waiting:
        print(f"yet to bat: {', '.join(waiting)}")
    if innings.falls:
        print(f"fall of wickets: {', '.join(innings.falls)}")
    print(f"{'bowling':10} {'O':>5}{'M':>4}{'R':>4}{'W':>4}{'Econ':>7}")
    for bowler in innings.bowlers.values():
        notes = [f"{count} {kind}" for count, kind in
                 ((bowler.wides, "wd"), (bowler.no_balls, "nb")) if count]
        line = (f"{bowler.name:10} {format_overs(bowler.balls):>5}{bowler.maidens:4}{bowler.runs:4}"
                f"{bowler.wickets:4}{bowler.economy:7.2f}  {' '.join(notes)}")
        print(line.rstrip())
    best = max(innings.partnerships, key=lambda pair: pair.runs)
    print(f"best partnership: {best.runs} from {best.balls} balls "
          f"for wicket {best.wicket} ({' and '.join(best.names)})")


# --- the match -------------------------------------------------------------


class Match:
    def __init__(self) -> None:
        self.overs = 0
        self.teams: dict[str, Team] = {}
        self.innings: list[Innings] = []

    def execute(self, line: str) -> None:
        head, _, tail = line.partition(":")
        verb, *args = head.split()
        match verb, args:
            case "match", [overs, *title]:
                self.begin(overs, " ".join(title))
            case "team", [name]:
                self.add_team(name, [player.strip() for player in tail.split(",")])
            case "innings", [name]:
                self.start_innings(name)
            case "over", [bowler]:
                self.bowl(bowler, tail.split())
            case "batter", [name]:
                self.current().send_in(name)
            case "score", []:
                print(summary(self.current()))
            case "card", []:
                print_card(self.current())
            case "result", []:
                print(f"result: {self.result()}")
            case _:
                raise ScoringError(f"cannot understand '{line}'")

    def begin(self, overs: str, title: str) -> None:
        if self.overs:
            raise ScoringError("the match has already been set up")
        if not overs.isdecimal() or int(overs) == 0:
            raise ScoringError(f"bad number of overs '{overs}'")
        self.overs = int(overs)
        print(f"=== {title or 'Match'} ({self.overs} overs a side) ===")

    def add_team(self, name: str, players: list[str]) -> None:
        if name in self.teams or len(self.teams) == 2:
            raise ScoringError(f"no room for team {name}")
        if len(players) < 3 or not all(re.fullmatch(r"\w+", player) for player in players):
            raise ScoringError("a team needs at least three one-word player names")
        if len(set(players)) != len(players):
            raise ScoringError(f"a player is listed twice in {name}")
        self.teams[name] = Team(name, players)

    def start_innings(self, name: str) -> None:
        if not self.overs or len(self.teams) < 2:
            raise ScoringError("set up the match and both teams first")
        if name not in self.teams:
            raise ScoringError(f"unknown team {name}")
        if len(self.innings) == 2:
            raise ScoringError("both innings have been played")
        target = None
        if self.innings:
            first = self.innings[0]
            if not first.finished:
                raise ScoringError(f"the {first.batting.name} innings is not finished")
            if first.batting.name == name:
                raise ScoringError(f"{name} has already batted")
            target = first.total + 1
        [bowling] = [team for team in self.teams.values() if team.name != name]
        self.innings.append(Innings(self.teams[name], bowling, self.overs, target))
        print(f"{name} to bat" + (f", target {target}" if target else ""))

    def bowl(self, bowler: str, symbols: list[str]) -> None:
        innings = self.current()
        balls = [parse_ball(symbol) for symbol in symbols]
        innings.start_or_continue_over(bowler)
        for ball in balls:
            innings.play(ball)

    def current(self) -> Innings:
        if not self.innings:
            raise ScoringError("no innings has started")
        return self.innings[-1]

    def result(self) -> str:
        if len(self.innings) < 2 or not self.innings[1].finished:
            return "match in progress"
        first, second = self.innings
        if second.total > first.total:
            wickets = len(second.batting.players) - 1 - second.wickets
            balls = second.max_balls - second.legal_balls
            return (f"{second.batting.name} won by {wickets} wicket{'s' * (wickets != 1)} "
                    f"with {balls} ball{'s' * (balls != 1)} left")
        if second.total == first.total:
            return "match tied"
        margin = first.total - second.total
        return f"{first.batting.name} won by {margin} run{'s' * (margin != 1)}"


def main() -> None:
    match = Match()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            match.execute(line)
        except ScoringError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
