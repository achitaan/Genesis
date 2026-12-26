"""Referee and scorer for two-handed cribbage.

Input, one command per line ('#' starts a comment). Cards are a rank from
A 2-9 T J Q K followed by a suit from C D H S.

    game NAME NAME [TARGET]     start a game; the first player deals first
    deal NAME CARD*6            give a player six cards
    hint NAME                   suggest the discard with the best average hand
    discard NAME CARD CARD      lay two cards away in the crib
    cut CARD                    turn up the starter card
    play CARD...                the pegging; turns and "go" are worked out
    show                        count the hands and crib, then pass the deal
    board                       print the scores
    score CARD*4 CARD [crib]    count any hand, starter last
"""

import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum, auto
from itertools import combinations
from math import prod
from typing import NamedTuple

RANKS = "A23456789TJQK"
SUITS = "CDHS"
HAND_SIZE = 6
LIMIT = 31


class RuleError(Exception):
    """A command that is badly formed or against the rules."""


class Card(NamedTuple):
    rank: int
    suit: str

    @classmethod
    def parse(cls, text: str) -> "Card":
        if len(text) != 2 or text[0].upper() not in RANKS or text[1].upper() not in SUITS:
            raise RuleError(f"'{text}' is not a card")
        return cls(RANKS.index(text[0].upper()) + 1, text[1].upper())

    @property
    def value(self) -> int:
        return min(self.rank, 10)

    def __str__(self) -> str:
        return RANKS[self.rank - 1] + self.suit


JACK = RANKS.index("J") + 1
DECK = [Card(rank, suit) for rank in range(1, 14) for suit in SUITS]


def parse_cards(words: Iterable[str]) -> list[Card]:
    cards = [Card.parse(word) for word in words]
    for card, count in Counter(cards).items():
        if count > 1:
            raise RuleError(f"{card} appears more than once")
    return cards


def listed(cards: Iterable[Card]) -> str:
    return " ".join(str(card) for card in cards)


# --- counting a hand ---------------------------------------------------------


class Points(NamedTuple):
    reason: str
    amount: int


def count_fifteens(cards: Sequence[Card]) -> int:
    return 2 * sum(
        1
        for size in range(2, len(cards) + 1)
        for group in combinations(cards, size)
        if sum(card.value for card in group) == 15
    )


def count_pairs(cards: Sequence[Card]) -> int:
    return 2 * sum(1 for a, b in combinations(cards, 2) if a.rank == b.rank)


def count_runs(cards: Sequence[Card]) -> int:
    """Longest run times the number of ways duplicated ranks can form it."""
    ranks = Counter(card.rank for card in cards)
    total = 0
    run: list[int] = []
    for rank in range(1, 15):  # one past the king closes a final run
        if rank in ranks:
            run.append(ranks[rank])
        else:
            if len(run) >= 3:
                total += len(run) * prod(run)
            run = []
    return total


def count_flush(hand: Sequence[Card], starter: Card, crib: bool) -> int:
    if len({card.suit for card in hand}) > 1:
        return 0
    if starter.suit == hand[0].suit:
        return 5
    return 0 if crib else 4


def count_hand(hand: Sequence[Card], starter: Card, crib: bool = False) -> list[Points]:
    everything = [*hand, starter]
    nobs = any(card.rank == JACK and card.suit == starter.suit for card in hand)
    scored = [
        Points("fifteens", count_fifteens(everything)),
        Points("pairs", count_pairs(everything)),
        Points("runs", count_runs(everything)),
        Points("flush", count_flush(hand, starter, crib)),
        Points("nobs", int(nobs)),
    ]
    return [points for points in scored if points.amount]


def describe_count(points: Sequence[Points]) -> str:
    total = sum(item.amount for item in points)
    if not points:
        return "0"
    return f"{total} ({', '.join(f'{reason} {amount}' for reason, amount in points)})"


def best_discard(cards: Sequence[Card]) -> tuple[list[Card], float]:
    """Average each four-card holding over all 46 possible starters."""
    unseen = [card for card in DECK if card not in cards]

    def average(kept: Sequence[Card]) -> float:
        totals = (sum(p.amount for p in count_hand(kept, cut)) for cut in unseen)
        return sum(totals) / len(unseen)

    kept = max(combinations(cards, 4), key=average)
    return [card for card in cards if card not in kept], average(kept)


# --- pegging -----------------------------------------------------------------


def peg_points(pile: Sequence[Card]) -> list[Points]:
    """Points earned by the last card laid on the pile."""
    earned = []
    count = sum(card.value for card in pile)
    if count == 15:
        earned.append(Points("fifteen", 2))
    if count == LIMIT:
        earned.append(Points("thirty-one", 2))

    same = 0
    for card in reversed(pile):
        if card.rank != pile[-1].rank:
            break
        same += 1
    if same >= 2:
        name = {2: "pair", 3: "pair royal", 4: "double pair royal"}[same]
        earned.append(Points(name, same * (same - 1)))

    for length in range(len(pile), 2, -1):
        ranks = sorted(card.rank for card in pile[-length:])
        if all(b - a == 1 for a, b in zip(ranks, ranks[1:])):
            earned.append(Points(f"run of {length}", length))
            break
    return earned


# --- the game ----------------------------------------------------------------


class Phase(Enum):
    DEAL = auto()
    CUT = auto()
    PLAY = auto()
    SHOW = auto()
    OVER = auto()


class GameWon(Exception):
    """Raised as soon as a player reaches the target, ending the command."""


@dataclass
class Player:
    name: str
    score: int = 0
    dealt: list[Card] = field(default_factory=list)
    hand: list[Card] = field(default_factory=list)
    to_play: list[Card] = field(default_factory=list)

    def clear(self) -> None:
        self.dealt, self.hand, self.to_play = [], [], []


class Game:
    def __init__(self, first: str, second: str, target: int) -> None:
        self.players = [Player(first), Player(second)]
        self.target = target
        self.dealer = 0
        self.turn = 1
        self.round = 1
        self.phase = Phase.DEAL
        self.crib: list[Card] = []
        self.pile: list[Card] = []
        self.starter: Card | None = None

    def find(self, name: str) -> Player:
        for player in self.players:
            if player.name == name:
                return player
        raise RuleError(f"no player called '{name}'")

    def require(self, phase: Phase, action: str) -> None:
        if self.phase is not phase:
            raise RuleError(f"cannot {action} during the {self.phase.name.lower()} stage")

    def award(self, player: Player, points: Iterable[Points]) -> None:
        for reason, amount in points:
            player.score = min(player.score + amount, self.target)
            print(f"  {player.name} scores {amount} for {reason}: {player.score}")
            if player.score == self.target:
                raise GameWon(player.name)

    def deal(self, name: str, cards: list[Card]) -> None:
        self.require(Phase.DEAL, "deal")
        player = self.find(name)
        if player.dealt:
            raise RuleError(f"{name} already has cards")
        if len(cards) != HAND_SIZE:
            raise RuleError(f"a deal is {HAND_SIZE} cards, not {len(cards)}")
        for other in self.players:
            if clash := set(other.dealt) & set(cards):
                raise RuleError(f"{min(clash)} was already dealt to {other.name}")
        player.dealt = cards
        player.hand = sorted(cards)

    def undiscarded(self, name: str) -> Player:
        player = self.find(name)
        if len(player.hand) != HAND_SIZE:
            raise RuleError(f"{name} does not hold {HAND_SIZE} cards")
        return player

    def hint(self, name: str) -> None:
        discard, average = best_discard(self.undiscarded(name).hand)
        print(f"  {name} should discard {listed(discard)}, keeping {average:.2f} on average")

    def discard(self, name: str, cards: list[Card]) -> None:
        self.require(Phase.DEAL, "discard")
        player = self.undiscarded(name)
        if len(cards) != 2:
            raise RuleError("discard exactly two cards")
        for card in cards:
            if card not in player.hand:
                raise RuleError(f"{name} does not hold {card}")
        player.hand = [card for card in player.hand if card not in cards]
        player.to_play = list(player.hand)
        self.crib += cards
        if len(self.crib) == 4:
            self.phase = Phase.CUT

    def cut(self, card: Card) -> None:
        self.require(Phase.CUT, "cut")
        if any(card in player.dealt for player in self.players):
            raise RuleError(f"{card} was already dealt")
        self.starter = card
        self.phase = Phase.PLAY
        self.turn = 1 - self.dealer
        print(f"  starter {card}, {self.players[self.turn].name} leads")
        if card.rank == JACK:
            self.award(self.players[self.dealer], [Points("his heels", 2)])

    def play(self, card: Card) -> None:
        self.require(Phase.PLAY, "play")
        player = self.players[self.turn]
        if card not in player.to_play:
            raise RuleError(f"it is {player.name}'s turn and they cannot play {card}")
        if not self.fits(card):
            raise RuleError(f"{card} would take the count past {LIMIT}")
        player.to_play.remove(card)
        self.pile.append(card)
        print(f"  {player.name} plays {card}, count {self.count}")
        self.award(player, peg_points(self.pile))
        self.pass_turn()

    @property
    def count(self) -> int:
        return sum(card.value for card in self.pile)

    def fits(self, card: Card) -> bool:
        return self.count + card.value <= LIMIT

    def pass_turn(self) -> None:
        """Decide who plays next, handling 'go' and the end of the pegging."""
        last = self.turn
        for seat in (1 - last, last):
            if any(self.fits(card) for card in self.players[seat].to_play):
                self.turn = seat
                return
        if self.count != LIMIT:
            finished = not any(player.to_play for player in self.players)
            reason = "last card" if finished else "go"
            self.award(self.players[last], [Points(reason, 1)])
        self.pile = []
        if self.players[1 - last].to_play:
            self.turn = 1 - last
        elif not self.players[last].to_play:
            self.phase = Phase.SHOW

    def show(self) -> None:
        self.require(Phase.SHOW, "show")
        assert self.starter is not None
        dealer, pone = self.players[self.dealer], self.players[1 - self.dealer]
        for player, cards, label in (
            (pone, pone.hand, "hand"),
            (dealer, dealer.hand, "hand"),
            (dealer, sorted(self.crib), "crib"),
        ):
            counted = count_hand(cards, self.starter, crib=label == "crib")
            print(f"  {player.name}'s {label} {listed(cards)}: {describe_count(counted)}")
            if total := sum(item.amount for item in counted):
                self.award(player, [Points(label, total)])
        self.next_round()

    def next_round(self) -> None:
        for player in self.players:
            player.clear()
        self.crib, self.pile, self.starter = [], [], None
        self.dealer = 1 - self.dealer
        self.round += 1
        self.phase = Phase.DEAL

    def finish(self) -> None:
        self.phase = Phase.OVER
        loser, winner = sorted(self.players, key=lambda player: player.score)
        margin = winner.score - loser.score
        skunk = self.target // 4
        extra = ", a double skunk" if margin > 2 * skunk else ", a skunk" if margin > skunk else ""
        print(f"  {winner.name} wins {winner.score} to {loser.score}{extra}")

    def board(self) -> None:
        width = max(len(player.name) for player in self.players)
        print(f"  round {self.round}, {self.phase.name.lower()} stage, to {self.target}")
        for seat, player in enumerate(self.players):
            track = "=" * (40 * player.score // self.target)
            mark = " (dealer)" if seat == self.dealer else ""
            print(f"  {player.name:<{width}} {player.score:>3} |{track:<40}|{mark}")


# --- commands ----------------------------------------------------------------


class Table:
    """Reads commands and passes them to the game in progress."""

    def __init__(self) -> None:
        self.current: Game | None = None
        self.commands: dict[str, Callable[[list[str]], None]] = {
            "game": self.do_game,
            "deal": lambda args: self.game.deal(*self.named_cards(args)),
            "hint": lambda args: self.game.hint(self.single(args, "a player")),
            "discard": lambda args: self.game.discard(*self.named_cards(args)),
            "cut": lambda args: self.game.cut(Card.parse(self.single(args, "a card"))),
            "play": self.do_play,
            "show": lambda args: self.game.show(),
            "board": lambda args: self.game.board(),
            "score": self.do_score,
        }

    @property
    def game(self) -> Game:
        if self.current is None:
            raise RuleError("no game has been started")
        return self.current

    @staticmethod
    def named_cards(args: list[str]) -> tuple[str, list[Card]]:
        if not args:
            raise RuleError("expected a player and cards")
        return args[0], parse_cards(args[1:])

    @staticmethod
    def single(args: list[str], what: str) -> str:
        if len(args) != 1:
            raise RuleError(f"expected {what}")
        return args[0]

    def do_game(self, args: list[str]) -> None:
        match args:
            case [first, second]:
                target = 121
            case [first, second, number] if number.isdecimal() and int(number) >= 31:
                target = int(number)
            case _:
                raise RuleError("expected 'game NAME NAME [TARGET]', target at least 31")
        if first == second:
            raise RuleError("the players need different names")
        self.current = Game(first, second, target)
        print(f"  {first} deals first")

    def do_play(self, args: list[str]) -> None:
        if not args:
            raise RuleError("expected one or more cards")
        for card in parse_cards(args):
            self.game.play(card)

    def do_score(self, args: list[str]) -> None:
        crib = args[-1:] == ["crib"]
        cards = parse_cards(args[:-1] if crib else args)
        if len(cards) != 5:
            raise RuleError("expected four cards and the starter")
        *hand, starter = cards
        print(f"  {listed(hand)} + {starter}: {describe_count(count_hand(hand, starter, crib))}")

    def run(self, line: str) -> None:
        name, *args = line.split()
        command = self.commands.get(name)
        if command is None:
            raise RuleError(f"unknown command '{name}'")
        print(line)
        try:
            command(args)
        except GameWon:
            self.game.finish()


def main() -> None:
    table = Table()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        try:
            table.run(line)
        except RuleError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
