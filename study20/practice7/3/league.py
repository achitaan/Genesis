"""Run small tournaments: fixtures for a league, or a Swiss event round by round.

Commands, one per line ('#' starts a comment):

    league NAME [double]        begin a round-robin event
    swiss NAME                  begin a Swiss event
    players A B C ...           add players (or teams) in seeding order
    points WIN DRAW LOSS        change the scoring before the first result
    fixtures                    print the round-robin calendar
    round                       pair the next Swiss round
    result A 2-1 B              record a game
    withdraw A                  a Swiss player leaves the event
    table                       print the standings
"""
import sys
from collections import namedtuple
from functools import cmp_to_key
from textwrap import wrap

Game = namedtuple("Game", "home away home_goals away_goals")
BYE = "(bye)"


class CommandError(Exception):
    pass


class Event:
    """What both kinds of tournament have in common."""

    kind = "event"

    def __init__(self, name):
        self.name = name
        self.players = []
        self.games = []
        self.win, self.draw, self.loss = 3, 1, 0

    # -- setting up

    def add_players(self, names):
        for name in names:
            if name in self.players:
                raise CommandError(f"{name} already plays in {self.name}")
            self.players.append(name)

    def set_points(self, words):
        if self.games:
            raise CommandError("the scoring cannot change after the first result")
        try:
            win, draw, loss = map(int, words)
        except ValueError:
            raise CommandError("points needs three whole numbers") from None
        if not win > draw >= loss:
            raise CommandError("a win must be worth most and a loss least")
        self.win, self.draw, self.loss = win, draw, loss

    # -- playing

    def record(self, home, score, away):
        for name in (home, away):
            if name not in self.players:
                raise CommandError(f"unknown player {name}")
        if home == away:
            raise CommandError(f"{home} cannot play against itself")
        goals = score.split("-")
        if len(goals) != 2 or not all(g.isdigit() for g in goals):
            raise CommandError(f"bad score {score!r}")
        self.check_fixture(home, away)
        self.games.append(Game(home, away, int(goals[0]), int(goals[1])))

    def check_fixture(self, home, away):
        raise NotImplementedError

    def games_of(self, name):
        """Yield (opponent, scored, conceded) for each game of a player."""
        for game in self.games:
            if game.home == name:
                yield game.away, game.home_goals, game.away_goals
            elif game.away == name:
                yield game.home, game.away_goals, game.home_goals

    def worth(self, scored, conceded):
        if scored > conceded:
            return self.win
        return self.draw if scored == conceded else self.loss

    def points_of(self, name, among=None):
        return sum(self.worth(scored, conceded)
                   for other, scored, conceded in self.games_of(name)
                   if among is None or other in among)

    def goal_difference(self, name):
        return sum(scored - conceded for _, scored, conceded in self.games_of(name))

    def record_line(self, name):
        wins = draws = losses = scored_total = conceded_total = 0
        for _, scored, conceded in self.games_of(name):
            wins += scored > conceded
            draws += scored == conceded
            losses += scored < conceded
            scored_total += scored
            conceded_total += conceded
        return wins, draws, losses, scored_total, conceded_total


class League(Event):
    """Everybody meets everybody, once or twice."""

    kind = "league"

    def __init__(self, name, double=False):
        super().__init__(name)
        self.double = double

    def check_fixture(self, home, away):
        met = [g for g in self.games if {g.home, g.away} == {home, away}]
        if self.double:
            if any(g.home == home for g in met):
                raise CommandError(f"{home} has already hosted {away}")
        elif met:
            raise CommandError(f"{home} and {away} have already met")

    def calendar(self):
        """Circle method: the first player stays put while the others turn.

        Yields one list of (home, away) for each round; BYE marks a free day.
        """
        ring = list(self.players)
        if len(ring) % 2:
            ring.append(BYE)
        half = len(ring) // 2
        rounds = []
        for number in range(len(ring) - 1):
            pairs = list(zip(ring[:half], reversed(ring[half:])))
            if number % 2:
                pairs[0] = pairs[0][::-1]
            pairs = [pair if i == 0 or i % 2 == 0 else pair[::-1]
                     for i, pair in enumerate(pairs)]
            rounds.append(pairs)
            ring.insert(1, ring.pop())
        yield from rounds
        if self.double:
            for pairs in rounds:
                yield [(away, home) for home, away in pairs]

    def show_fixtures(self):
        if len(self.players) < 2:
            raise CommandError("a league needs at least two players")
        for number, pairs in enumerate(self.calendar(), 1):
            free = [a if b == BYE else b for a, b in pairs if BYE in (a, b)]
            text = ", ".join(f"{a} v {b}" for a, b in pairs if BYE not in (a, b))
            if free:
                text += f" (free: {free[0]})"
            lines = wrap(text, 66)
            print(f"  {number:>2}. {lines[0]}")
            for line in lines[1:]:
                print("     ", line)

    def standings(self):
        """Points, then the games among the tied players, then goals."""
        by_points = {}
        for name in self.players:
            by_points.setdefault(self.points_of(name), []).append(name)
        order = []
        for points in sorted(by_points, reverse=True):
            tied = by_points[points]

            def compare(a, b):
                head = self.points_of(b, tied) - self.points_of(a, tied)
                if head:
                    return head
                goals = self.goal_difference(b) - self.goal_difference(a)
                return goals or (a > b) - (a < b)

            order.extend(sorted(tied, key=cmp_to_key(compare)))
        return order

    def show_table(self):
        print(f"  {'':12} P  W  D  L   goals  pts")
        for name in self.standings():
            wins, draws, losses, scored, conceded = self.record_line(name)
            print(f"  {name:<12}{wins + draws + losses:>2} {wins:>2} {draws:>2} {losses:>2}"
                  f"  {scored:>3}:{conceded:<3}{self.points_of(name):>4}")
        n = len(self.players)
        due = n * (n - 1) // (1 if self.double else 2)
        if len(self.games) < due:
            print(f"  {due - len(self.games)} of {due} games still to play")
        elif self.games:
            print(f"  champion: {self.standings()[0]}")


class Swiss(Event):
    """Players meet opponents with a like score, never the same one twice."""

    kind = "swiss"

    def __init__(self, name):
        super().__init__(name)
        self.win, self.draw, self.loss = 2, 1, 0
        self.round_number = 0
        self.open_pairs = []
        self.byes = []
        self.gone = set()

    def add_players(self, names):
        if self.round_number:
            raise CommandError("players cannot join after round 1 is paired")
        super().add_players(names)

    def points_of(self, name, among=None):
        return super().points_of(name, among) + self.win * self.byes.count(name)

    def buchholz(self, name):
        return sum(self.points_of(other) for other, _, _ in self.games_of(name))

    def standings(self):
        return sorted(self.players,
                      key=lambda p: (-self.points_of(p), -self.buchholz(p),
                                     -self.goal_difference(p), self.players.index(p)))

    def check_fixture(self, home, away):
        for pair in self.open_pairs:
            if set(pair) == {home, away}:
                self.open_pairs.remove(pair)
                return
        raise CommandError(f"{home} and {away} are not paired in this round")

    def withdraw(self, name):
        if name not in self.players or name in self.gone:
            raise CommandError(f"{name} is not in the event")
        if any(name in pair for pair in self.open_pairs):
            raise CommandError(f"{name} still has a game to finish")
        self.gone.add(name)

    def next_round(self):
        if self.open_pairs:
            waiting = ", ".join(f"{a} v {b}" for a, b in self.open_pairs)
            raise CommandError(f"round {self.round_number} is not finished: {waiting}")
        active = [p for p in self.standings() if p not in self.gone]
        if len(active) < 2:
            raise CommandError("not enough players for a round")
        met = {frozenset((g.home, g.away)) for g in self.games}

        if len(active) % 2 == 0:
            pairs, bye = self.pair_up(active, met), None
        else:
            # The lowest player without a bye sits out, if the rest can be paired.
            pairs = bye = None
            for candidate in reversed(active):
                if candidate in self.byes:
                    continue
                rest = [p for p in active if p != candidate]
                pairs = self.pair_up(rest, met)
                if pairs is not None:
                    bye = candidate
                    break
        if pairs is None:
            raise CommandError("no pairing is left without repeating a game")

        self.round_number += 1
        self.open_pairs = [self.balance(pair) for pair in pairs]
        print(f"  round {self.round_number}")
        for board, (a, b) in enumerate(self.open_pairs, 1):
            print(f"   {board}. {a} ({self.points_of(a)}) v {b} ({self.points_of(b)})")
        if bye:
            print(f"   bye: {bye}")
            self.byes.append(bye)

    def pair_up(self, names, met):
        """Pair the names from the top by backtracking; None when impossible.

        In round 1 the top half meets the bottom half, later neighbours meet."""
        if not names:
            return []
        first, others = names[0], names[1:]
        if self.round_number == 0:
            half = len(names) // 2
            return list(zip(names[:half], names[half:]))
        for other in others:
            if frozenset((first, other)) in met:
                continue
            rest = self.pair_up([p for p in others if p != other], met)
            if rest is not None:
                return [(first, other)] + rest
        return None

    def balance(self, pair):
        """Whoever has been at home less often gets the home side."""
        home_games = [sum(g.home == p for g in self.games) for p in pair]
        return pair if home_games[0] <= home_games[1] else pair[::-1]

    def show_table(self):
        print(f"  {'':3} {'':12}pts  buch  diff")
        for place, name in enumerate(self.standings(), 1):
            mark = " withdrawn" if name in self.gone else ""
            print(f"  {place:>2}. {name:<12}{self.points_of(name):>3}"
                  f"{self.buchholz(name):>6}{self.goal_difference(name):>+6}{mark}")


class Desk:
    """Turns command lines into calls on the current event."""

    def __init__(self):
        self.event = None

    def need(self, kind=Event):
        if self.event is None:
            raise CommandError("no event has begun")
        if not isinstance(self.event, kind):
            raise CommandError(f"this does not work in a {self.event.kind} event")
        return self.event

    def do_league(self, words):
        if not words or words[1:] not in ([], ["double"]):
            raise CommandError("usage: league NAME [double]")
        self.event = League(words[0], double=len(words) == 2)
        print(f"League {words[0]}")

    def do_swiss(self, words):
        if len(words) != 1:
            raise CommandError("usage: swiss NAME")
        self.event = Swiss(words[0])
        print(f"Swiss {words[0]}")

    def do_players(self, words):
        self.need().add_players(words)

    def do_points(self, words):
        self.need().set_points(words)

    def do_fixtures(self, words):
        self.need(League).show_fixtures()

    def do_round(self, words):
        self.need(Swiss).next_round()

    def do_result(self, words):
        if len(words) != 3:
            raise CommandError("usage: result A 2-1 B")
        self.need().record(*words)

    def do_withdraw(self, words):
        if len(words) != 1:
            raise CommandError("usage: withdraw A")
        self.need(Swiss).withdraw(words[0])

    def do_table(self, words):
        self.need().show_table()

    def run(self, lines):
        errors = 0
        for number, line in enumerate(lines, 1):
            command, *words = line.partition("#")[0].split() or [""]
            if not command:
                continue
            action = getattr(self, "do_" + command, None)
            try:
                if action is None:
                    raise CommandError(f"unknown command {command!r}")
                action(words)
            except CommandError as error:
                errors += 1
                print(f"  ! line {number}: {error}")
        return errors


if __name__ == "__main__":
    mistakes = Desk().run(sys.stdin)
    if mistakes:
        print(f"{mistakes} line(s) had problems")
