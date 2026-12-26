"""Be the referee of a trick-taking card game for four players.

Reads commands from stdin. Players are represented by their seats 0 to 3 and
sides by 0 (first and third seat) and 1 (second and fourth seat).

The parts are: cards and hands, Deal (auction and play of one deal), Solver
(looks ahead to the end of a deal) and Match (players, scores and commands).
"""

import re
import sys
from dataclasses import dataclass, field
from typing import NamedTuple

SUITS = "SHDC"
RANKS = "AKQJT98765432"  # from high to low
SEATS = range(4)
MAX_HAND = 13
MAX_CARDS_TO_SOLVE = 4


class CommandError(Exception):
    """A command failed; the text is the message to print."""


def next_seat(seat):
    return (seat + 1) % 4


def side_of(seat):
    return seat % 2


# ----------------------------------------------------------------- cards


class Card(NamedTuple):
    """A card; cards sort in the order of output: by suit, then high to low."""

    suit: int  # index in SUITS
    rank: int  # index in RANKS, so a lower number is a higher card

    def __str__(self):
        return SUITS[self.suit] + RANKS[self.rank]


def format_hand(cards):
    return ".".join(
        "".join(RANKS[card.rank] for card in sorted(cards) if card.suit == suit)
        for suit in range(len(SUITS))
    )


def beats(card, best, trump):
    """Whether a card wins against the best one of the trick so far."""
    if card.suit == best.suit:
        return card.rank < best.rank
    return card.suit == trump


def playable_cards(hand, led_suit):
    """The cards of a hand that may be played, in the order of output."""
    following = [card for card in hand if card.suit == led_suit]
    return sorted(following or hand)


# ------------------------------------------------------------------ deal


@dataclass
class Trick:
    leader: int
    cards: list = field(default_factory=list)

    @property
    def is_complete(self):
        return len(self.cards) == len(SEATS)

    @property
    def led_suit(self):
        return self.cards[0].suit if self.cards else None

    @property
    def next_player(self):
        return (self.leader + len(self.cards)) % 4

    def plays(self):
        """Pairs of a seat and the card it played."""
        return [((self.leader + i) % 4, card) for i, card in enumerate(self.cards)]

    def best(self, trump):
        """Seat and card of the best play so far."""
        plays = self.plays()
        best = plays[0]
        for play in plays[1:]:
            if beats(play[1], best[1], trump):
                best = play
        return best


class Call(NamedTuple):
    seat: int
    bid: int | None  # None for a pass


class Deal:
    """The auction and the play of one deal.

    The methods that change it expect a legal call or card.
    """

    def __init__(self, trump, first_caller, hands):
        self.trump = trump  # index in SUITS, or None
        self.hands = [set(hand) for hand in hands]
        self.size = len(hands[0])
        self.calls = []
        self.tricks = []  # the complete ones
        self.current_trick = None  # only during the play
        self._first_caller = first_caller
        self._solver = Solver(trump)

    # -- state

    @property
    def highest_call(self):
        """The call with the highest bid so far, or None."""
        bids = [call for call in self.calls if call.bid is not None]
        return bids[-1] if bids else None

    @property
    def in_auction(self):
        return len(self.calls) < 4 or any(
            call.bid is not None for call in self.calls[-3:]
        )

    @property
    def in_play(self):
        return self.current_trick is not None

    @property
    def is_over(self):
        return not self.in_auction and not self.in_play

    @property
    def contract(self):
        """The call of the declarer once the auction has ended, or None."""
        return None if self.in_auction else self.highest_call

    @property
    def player_in_turn(self):
        if self.in_auction:
            return (self._first_caller + len(self.calls)) % 4
        return self.current_trick.next_player

    def tricks_taken(self):
        """The number of complete tricks taken by each side."""
        taken = [0, 0]
        for trick in self.tricks:
            winner, _ = trick.best(self.trump)
            taken[side_of(winner)] += 1
        return taken

    # -- changes

    def call(self, bid):
        self.calls.append(Call(self.player_in_turn, bid))
        if self.contract:
            self.current_trick = Trick(next_seat(self.contract.seat))

    def play(self, card):
        """Play a card for the player in turn; returns the trick if it is
        complete then, otherwise None."""
        self.hands[self.player_in_turn].remove(card)
        trick = self.current_trick
        trick.cards.append(card)
        if not trick.is_complete:
            return None
        self.tricks.append(trick)
        winner, _ = trick.best(self.trump)
        self.current_trick = Trick(winner) if self.hands[winner] else None
        return trick

    def undo(self):
        """Take back the last card or, if there is none, the last call."""
        if self.in_play and not self.current_trick.cards and self.tricks:
            self.current_trick = self.tricks.pop()
        if self.in_play and self.current_trick.cards:
            card = self.current_trick.cards.pop()
            self.hands[self.current_trick.next_player].add(card)
        else:
            self.current_trick = None
            self.calls.pop()

    # -- looking ahead

    def position(self):
        trick = self.current_trick
        winner, best = trick.best(self.trump) if trick.cards else (None, None)
        hands = tuple(frozenset(hand) for hand in self.hands)
        return Position(hands, trick.next_player, trick.led_suit, winner, best)

    def remaining_tricks(self):
        """The tricks that each side takes from now on with the best play."""
        return self._solver.solve(self.position())

    def options(self):
        """Pairs of each card that may be played and the number of remaining
        tricks that the side of the player takes after it."""
        position = self.position()
        side = side_of(position.player)
        return [
            (card, self._solver.solve_after(position, card)[side])
            for card in position.playable()
        ]


# ---------------------------------------------------------------- solver


class Position(NamedTuple):
    """All that matters for the tricks that are still to be taken."""

    hands: tuple
    player: int  # the seat whose turn it is
    led_suit: int | None  # None if the player leads
    winner: int | None  # the seat that has played the best card so far
    best: Card | None

    def playable(self):
        return playable_cards(self.hands[self.player], self.led_suit)


class Solver:
    """Finds the result of the best play, with all cards known to all."""

    def __init__(self, trump):
        self._trump = trump
        self._results = {}

    def solve(self, position):
        """The pair of tricks that the two sides take from here on."""
        if not position.hands[position.player]:
            return (0, 0)
        result = self._results.get(position)
        if result is None:
            side = side_of(position.player)
            result = max(
                (self.solve_after(position, card) for card in position.playable()),
                key=lambda taken: taken[side],
            )
            self._results[position] = result
        return result

    def solve_after(self, position, card):
        """The same after the player in turn has played a card."""
        hands, player, led_suit, winner, best = position
        hands = (*hands[:player], hands[player] - {card}, *hands[player + 1 :])
        if led_suit is None:
            led_suit = card.suit
        if best is None or beats(card, best, self._trump):
            winner, best = player, card
        following = next_seat(player)
        # Those who have played to the trick hold fewer cards than the others.
        if len(hands[following]) > len(hands[player]):
            return self.solve(Position(hands, following, led_suit, winner, best))
        first, second = self.solve(Position(hands, winner, None, None, None))
        if side_of(winner) == 0:
            return (first + 1, second)
        return (first, second + 1)


# ---------------------------------------------------------------- fields


def parse_name(text):
    return text if re.fullmatch(r"[a-z]+", text) else None


def parse_trump(text):
    return text if text in ("S", "H", "D", "C", "N") else None


def parse_call(text):
    """The text "pass" or a number."""
    if text == "pass":
        return text
    if re.fullmatch(r"[0-9]+", text) and 1 <= int(text) <= MAX_HAND:
        return int(text)
    return None


def parse_card(text):
    if re.fullmatch(f"[{SUITS}][{RANKS}]", text):
        return Card(SUITS.index(text[0]), RANKS.index(text[1]))
    return None


def parse_hand(text):
    """The cards of the hand, in the order typed."""
    if not re.fullmatch(rf"[{RANKS}]*(\.[{RANKS}]*){{3}}", text):
        return None
    cards = [
        Card(suit, RANKS.index(rank))
        for suit, ranks in enumerate(text.split("."))
        for rank in ranks
    ]
    if not 1 <= len(cards) <= MAX_HAND or len(set(cards)) < len(cards):
        return None
    return cards


# ----------------------------------------------------------------- match


class Match:
    """Four players with their scores and the current or last deal."""

    def __init__(self, names):
        self.names = names
        self.deal = None
        self.scores = [0, 0]
        self.played = 0
        self.made = 0
        self.passed_out = 0

    # -- helpers

    def _side_name(self, side):
        return f"{self.names[side]} and {self.names[side + 2]}"

    def _seat(self, name):
        if name not in self.names:
            raise CommandError(f"unknown player {name}")
        return self.names.index(name)

    def _format_plays(self, trick):
        return ", ".join(f"{self.names[seat]} {card}" for seat, card in trick.plays())

    def _check_turn(self, seat):
        if seat != self.deal.player_in_turn:
            raise CommandError(f"it is {self.names[self.deal.player_in_turn]}'s turn")

    def _check_deal(self):
        if self.deal is None:
            raise CommandError("no deal")

    def _check_play(self):
        if self.deal is None or not self.deal.in_play:
            raise CommandError("no play")

    def _check_solvable(self):
        self._check_play()
        if max(map(len, self.deal.hands)) > MAX_CARDS_TO_SOLVE:
            raise CommandError("too many cards left")

    # -- commands that change something

    def start_deal(self, trump, name, *hands):
        first_caller = self._seat(name)
        if self.deal is not None and not self.deal.is_over:
            raise CommandError("the last deal is not over")
        if len(set(map(len, hands))) > 1:
            raise CommandError("hands differ in size")
        seen = set()
        for card in (card for hand in hands for card in hand):
            if card in seen:
                raise CommandError(f"{card} is dealt twice")
            seen.add(card)
        trump_suit = None if trump == "N" else SUITS.index(trump)
        self.deal = Deal(trump_suit, first_caller, hands)
        return []

    def bid(self, name, call):
        seat = self._seat(name)
        if self.deal is None or not self.deal.in_auction:
            raise CommandError("no auction")
        self._check_turn(seat)
        bid = None if call == "pass" else call
        if bid is not None:
            highest = self.deal.highest_call
            if highest and bid <= highest.bid:
                raise CommandError(f"the bid must be above {highest.bid}")
            if bid > self.deal.size:
                raise CommandError(f"the bid must be at most {self.deal.size}")
        self.deal.call(bid)
        if self.deal.in_auction:
            return []
        contract = self.deal.contract
        if contract is None:
            self.passed_out += 1
            return ["passed out"]
        leader = self.names[self.deal.player_in_turn]
        declarer = self.names[contract.seat]
        return [f"{declarer} needs {contract.bid} tricks, {leader} leads"]

    def play(self, name, card):
        seat = self._seat(name)
        self._check_play()
        self._check_turn(seat)
        hand = self.deal.hands[seat]
        if card not in hand:
            raise CommandError(f"{name} does not hold {card}")
        if card not in playable_cards(hand, self.deal.current_trick.led_suit):
            raise CommandError(f"{name} must follow suit")
        return self._play_card(card)

    def _play_card(self, card):
        """Play a legal card for the player in turn."""
        trick = self.deal.play(card)
        if trick is None:
            return []
        winner, best = trick.best(self.deal.trump)
        lines = [
            f"trick {len(self.deal.tricks)}: {self.names[winner]} wins with {best}"
        ]
        if self.deal.is_over:
            lines.append(self._score_deal())
        return lines

    def _score_deal(self):
        contract = self.deal.contract
        side = side_of(contract.seat)
        taken = self.deal.tricks_taken()[side]
        self.played += 1
        if taken >= contract.bid:
            self.made += 1
            receiver = side
            points = 10 * contract.bid + taken - contract.bid
        else:
            receiver = 1 - side
            points = 10 * (contract.bid - taken)
        self.scores[receiver] += points
        return (
            f"{self._side_name(side)} took {taken} of {contract.bid}: "
            f"{points} points for {self._side_name(receiver)}"
        )

    def undo(self):
        if self.deal is None or self.deal.is_over or not self.deal.calls:
            raise CommandError("nothing to undo")
        self.deal.undo()
        return []

    # -- commands that show something

    def hand(self, name):
        seat = self._seat(name)
        self._check_deal()
        return [f"{name}: {format_hand(self.deal.hands[seat])}"]

    def table(self):
        self._check_deal()
        deal = self.deal
        lines = ["no trump" if deal.trump is None else f"trump {SUITS[deal.trump]}"]
        for name, hand in zip(self.names, deal.hands):
            lines.append(f"  {name}: {format_hand(hand)}")
        calls = [
            f"{self.names[seat]} {'pass' if bid is None else bid}"
            for seat, bid in deal.calls
        ]
        lines.append(f"auction: {', '.join(calls) or 'empty'}")
        if deal.contract:
            first, second = deal.tricks_taken()
            lines.append(
                f"tricks: {self._side_name(0)} {first}, {self._side_name(1)} {second}"
            )
        if deal.in_play and deal.current_trick.cards:
            plays = self._format_plays(deal.current_trick)
            lines.append(f"trick {len(deal.tricks) + 1}: {plays}")
        if deal.is_over:
            lines.append("deal over")
        else:
            action = "bid" if deal.in_auction else "play"
            lines.append(f"{self.names[deal.player_in_turn]} to {action}")
        return lines

    def tricks(self):
        self._check_deal()
        lines = []
        for number, trick in enumerate(self.deal.tricks, start=1):
            winner, _ = trick.best(self.deal.trump)
            plays = self._format_plays(trick)
            lines.append(f"trick {number}: {plays} - {self.names[winner]}")
        return lines or ["no tricks"]

    def show_scores(self):
        return [
            f"{self._side_name(0)}: {self.scores[0]}",
            f"{self._side_name(1)}: {self.scores[1]}",
            f"{self.played} deals played, {self.made} made, "
            f"{self.passed_out} passed out",
        ]

    # -- commands that look ahead

    def solve(self):
        self._check_solvable()
        first, second = self.deal.remaining_tricks()
        return [
            f"{self._side_name(0)} take {first} more, "
            f"{self._side_name(1)} take {second} more"
        ]

    def hint(self):
        self._check_solvable()
        options = [f"{card} {number}" for card, number in self.deal.options()]
        return [f"{self.names[self.deal.player_in_turn]}: {', '.join(options)}"]

    def finish(self):
        self._check_solvable()
        lines = []
        while self.deal.in_play:
            name = self.names[self.deal.player_in_turn]
            # max returns the first one among equal cards.
            card, _ = max(self.deal.options(), key=lambda option: option[1])
            lines.append(f"{name} plays {card}")
            lines.extend(self._play_card(card))
        return lines


# -------------------------------------------------------------- commands


def start_match(*names):
    if len(set(names)) < len(names):
        raise CommandError("names must differ")
    return Match(names)


# For each command a function of the match and the fields, and the parsers of
# the fields; these return None for a wrong form.
COMMANDS = {
    "deal": (Match.start_deal, [parse_trump, parse_name, *[parse_hand] * 4]),
    "bid": (Match.bid, [parse_name, parse_call]),
    "play": (Match.play, [parse_name, parse_card]),
    "undo": (Match.undo, []),
    "hand": (Match.hand, [parse_name]),
    "table": (Match.table, []),
    "tricks": (Match.tricks, []),
    "scores": (Match.show_scores, []),
    "solve": (Match.solve, []),
    "hint": (Match.hint, []),
    "finish": (Match.finish, []),
}


def parse_fields(texts, parsers):
    if len(texts) != len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for text, parse in zip(texts, parsers):
        value = parse(text)
        if value is None:
            raise CommandError(f"bad field {text}")
        values.append(value)
    return values


class Referee:
    def __init__(self):
        self._match = None

    def execute(self, words):
        """Run a command; returns the lines to print."""
        word, *texts = words
        if word == "players":
            self._match = start_match(*parse_fields(texts, [parse_name] * 4))
            return []
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        run, parsers = COMMANDS[word]
        fields = parse_fields(texts, parsers)
        if self._match is None:
            raise CommandError("no players")
        return run(self._match, *fields)


def main():
    sys.set_int_max_str_digits(0)  # numbers of any length may be typed
    referee = Referee()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            output = referee.execute(words)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
