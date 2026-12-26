"""Referee of a trick-taking card game for four players.

Seats are numbered 0 to 3 clockwise; seats 0 and 2 are side 0, seats 1 and 3
are side 1. A card is a number from 0 to 51 in the order S, H, D, C and from
high to low in each suit, so a lower number of the same suit is a higher card.
"""

import re
import sys
from dataclasses import dataclass, field

SUITS = "SHDC"
RANKS = "AKQJT98765432"
SEATS = range(4)
MAX_BID = 13
MAX_CARDS_TO_SOLVE = 4
PASS = None  # as a call; all other calls are numbers


class CommandError(Exception):
    """A user-visible error; the command that raised it changes nothing."""


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------


def make_card(suit, rank):
    return SUITS.index(suit) * len(RANKS) + RANKS.index(rank)


def suit_of(card):
    return card // len(RANKS)


def card_name(card):
    suit, rank = divmod(card, len(RANKS))
    return SUITS[suit] + RANKS[rank]


def hand_name(cards):
    suits = [""] * len(SUITS)
    for card in sorted(cards):
        suits[suit_of(card)] += RANKS[card % len(RANKS)]
    return ".".join(suits)


def beats(card, best, trump):
    """Does a card played later beat the best card of the trick so far?"""
    if suit_of(card) == suit_of(best):
        return card < best
    return suit_of(card) == trump


def playable_cards(hand, led_suit):
    """The cards of a hand that may be played, in order; led_suit may be None."""
    following = [card for card in hand if suit_of(card) == led_suit]
    return sorted(following or hand)


def next_seat(seat):
    return (seat + 1) % 4


def side_of(seat):
    return seat % 2


# --------------------------------------------------------------------------
# One deal
# --------------------------------------------------------------------------


@dataclass
class Trick:
    leader: int
    cards: list = field(default_factory=list)

    def plays(self):
        """(seat, card) for all cards so far."""
        return [((self.leader + i) % 4, card) for i, card in enumerate(self.cards)]

    @property
    def is_complete(self):
        return len(self.cards) == 4

    @property
    def led_suit(self):
        return suit_of(self.cards[0]) if self.cards else None

    def best_play(self, trump):
        """The (seat, card) that wins so far; there must be a card."""
        best_seat, best = self.leader, self.cards[0]
        for seat, card in self.plays():
            if beats(card, best, trump):
                best_seat, best = seat, card
        return best_seat, best


class Deal:
    """The state of a deal.

    Only the calls, the hands and the tricks are stored; everything else is
    worked out from them, which keeps undo simple.
    """

    def __init__(self, trump, first_caller, hands):
        self.trump = trump  # a suit, or None
        self.hands = [set(hand) for hand in hands]
        self.size = len(hands[0])
        self.calls = []
        self.tricks = []  # the last one may be incomplete, but is never empty
        self.solver = Solver(trump)
        self._first_caller = first_caller

    # The auction

    @property
    def call_list(self):
        """(seat, call) for all calls so far."""
        return [((self._first_caller + i) % 4, call) for i, call in enumerate(self.calls)]

    @property
    def highest_bid(self):
        """The highest bid so far, or None."""
        return max((call for call in self.calls if call is not PASS), default=None)

    @property
    def in_auction(self):
        return len(self.calls) < 4 or any(call is not PASS for call in self.calls[-3:])

    @property
    def is_passed_out(self):
        return not self.in_auction and self.highest_bid is None

    @property
    def declarer(self):
        """The seat with the highest bid."""
        return next(seat for seat, call in self.call_list if call == self.highest_bid)

    # The play

    @property
    def in_play(self):
        return not self.in_auction and not self.is_passed_out and any(self.hands)

    @property
    def is_over(self):
        return not self.in_auction and not self.in_play

    @property
    def complete_tricks(self):
        return [trick for trick in self.tricks if trick.is_complete]

    @property
    def current_trick(self):
        """The trick to which the next card belongs; it may be empty."""
        if not self.tricks:
            return Trick(next_seat(self.declarer))
        last = self.tricks[-1]
        if last.is_complete:
            return Trick(self.winner(last))
        return last

    @property
    def turn(self):
        """The seat that has to call or to play."""
        if self.in_auction:
            return (self._first_caller + len(self.calls)) % 4
        trick = self.current_trick
        return (trick.leader + len(trick.cards)) % 4

    def winner(self, trick):
        return trick.best_play(self.trump)[0]

    def tricks_taken(self):
        """The number of tricks taken by side 0 and by side 1."""
        taken = [0, 0]
        for trick in self.complete_tricks:
            taken[side_of(self.winner(trick))] += 1
        return taken

    def playable(self):
        """The cards that may be played now."""
        return playable_cards(self.hands[self.turn], self.current_trick.led_suit)

    # Moves; they must have been checked

    def call(self, call):
        self.calls.append(call)

    def play(self, card):
        """Play a card and return the trick it belongs to."""
        self.hands[self.turn].remove(card)
        trick = self.current_trick
        if not trick.cards:
            self.tricks.append(trick)
        trick.cards.append(card)
        return trick

    def undo(self):
        if self.is_over or not self.calls:
            raise CommandError("nothing to undo")
        if not self.tricks:
            self.calls.pop()
            return
        trick = self.tricks[-1]
        seat, card = trick.plays()[-1]
        trick.cards.pop()
        self.hands[seat].add(card)
        if not trick.cards:
            self.tricks.pop()

    # Looking ahead

    def look_ahead(self):
        """(card, tricks) for each playable card.

        tricks are the remaining tricks that side 0 and side 1 then take.
        """
        trick = self.current_trick
        best_seat, best = trick.best_play(self.trump) if trick.cards else (None, None)
        position = Position(
            tuple(sum(1 << card for card in hand) for hand in self.hands),
            trick.leader,
            self.turn,
            trick.led_suit,
            best,
            best_seat,
        )
        remaining = len(self.hands[self.turn])
        result = []
        for card in self.playable():
            tricks = self.solver.tricks_after(position, card)
            result.append((card, (tricks, remaining - tricks)))
        return result

    def best_play(self):
        """The best (card, tricks) of look_ahead for the player whose turn it is."""
        side = side_of(self.turn)
        return max(self.look_ahead(), key=lambda choice: choice[1][side])


# --------------------------------------------------------------------------
# The search
# --------------------------------------------------------------------------

SUIT_BITS = [((1 << len(RANKS)) - 1) << (suit * len(RANKS)) for suit in range(len(SUITS))]


@dataclass(frozen=True, slots=True)
class Position:
    """All that matters for the rest of the play.

    Of the current trick only the suit led and the best card count; they are
    None between tricks. A hand is a number with one bit set for each card.
    """

    hands: tuple
    leader: int
    turn: int
    led_suit: int | None
    best: int | None
    best_seat: int | None


class Solver:
    """Finds the best play with all cards seen, for one trump suit.

    Results are remembered, also from one command to the next.
    """

    def __init__(self, trump):
        self._trump = trump
        self._known = {}

    def tricks_after(self, position, card):
        """The remaining tricks for side 0 if this card is played now."""
        turn = position.turn
        hands = position.hands
        hands = (*hands[:turn], hands[turn] ^ (1 << card), *hands[turn + 1 :])
        led_suit, best, best_seat = position.led_suit, position.best, position.best_seat
        if best is None:
            led_suit = suit_of(card)
        if best is None or beats(card, best, self._trump):
            best, best_seat = card, turn

        following = next_seat(turn)
        if following != position.leader:
            return self._tricks(
                (hands, position.leader, following, led_suit, best, best_seat)
            )
        won = 1 if side_of(best_seat) == 0 else 0
        if not any(hands):
            return won
        return won + self._tricks((hands, best_seat, best_seat, None, None, None))

    def _tricks(self, key):
        """The remaining tricks for side 0 in the position with these fields."""
        result = self._known.get(key)
        if result is None:
            position = Position(*key)
            choose = max if side_of(position.turn) == 0 else min
            result = choose(
                self.tricks_after(position, card) for card in self._playable(position)
            )
            self._known[key] = result
        return result

    @staticmethod
    def _playable(position):
        cards = position.hands[position.turn]
        if position.led_suit is not None:
            cards = cards & SUIT_BITS[position.led_suit] or cards
        while cards:
            lowest = cards & -cards
            yield lowest.bit_length() - 1
            cards ^= lowest


# --------------------------------------------------------------------------
# A match
# --------------------------------------------------------------------------


class Match:
    """Four players, their scores and their current or last deal.

    The methods named like commands return the lines to print.
    """

    def __init__(self, names):
        self._names = names
        self._scores = [0, 0]
        self._played = 0
        self._made = 0
        self._passed_out = 0
        self._deal = None

    # Helpers

    def seat(self, name):
        if name not in self._names:
            raise CommandError(f"unknown player {name}")
        return self._names.index(name)

    def _side_name(self, side):
        return f"{self._names[side]} and {self._names[side + 2]}"

    def _format_plays(self, trick):
        return ", ".join(f"{self._names[seat]} {card_name(card)}" for seat, card in trick.plays())

    def _any_deal(self):
        if self._deal is None:
            raise CommandError("no deal")
        return self._deal

    def _deal_in_play(self):
        if self._deal is None or not self._deal.in_play:
            raise CommandError("no play")
        return self._deal

    def _solvable_deal(self):
        deal = self._deal_in_play()
        if max(map(len, deal.hands)) > MAX_CARDS_TO_SOLVE:
            raise CommandError("too many cards left")
        return deal

    def _check_turn(self, seat):
        if seat != self._deal.turn:
            raise CommandError(f"it is {self._names[self._deal.turn]}'s turn")

    # Moves

    def deal(self, trump, first_caller, hands):
        if self._deal is not None and not self._deal.is_over:
            raise CommandError("the last deal is not over")
        if len(set(map(len, hands))) > 1:
            raise CommandError("hands differ in size")
        seen = set()
        for hand in hands:
            for card in hand:
                if card in seen:
                    raise CommandError(f"{card_name(card)} is dealt twice")
                seen.add(card)
        self._deal = Deal(trump, first_caller, hands)
        return []

    def bid(self, seat, call):
        deal = self._deal
        if deal is None or not deal.in_auction:
            raise CommandError("no auction")
        self._check_turn(seat)
        if call is not PASS:
            if deal.highest_bid is not None and call <= deal.highest_bid:
                raise CommandError(f"the bid must be above {deal.highest_bid}")
            if call > deal.size:
                raise CommandError(f"the bid must be at most {deal.size}")
        deal.call(call)
        if deal.in_auction:
            return []
        if deal.is_passed_out:
            self._passed_out += 1
            return ["passed out"]
        return [
            f"{self._names[deal.declarer]} needs {deal.highest_bid} tricks, "
            f"{self._names[deal.turn]} leads"
        ]

    def play(self, seat, card):
        deal = self._deal_in_play()
        self._check_turn(seat)
        if card not in deal.hands[seat]:
            raise CommandError(f"{self._names[seat]} does not hold {card_name(card)}")
        if card not in deal.playable():
            raise CommandError(f"{self._names[seat]} must follow suit")
        return self._play_card(card)

    def _play_card(self, card):
        deal = self._deal
        trick = deal.play(card)
        if not trick.is_complete:
            return []
        winner, best = trick.best_play(deal.trump)
        lines = [f"trick {len(deal.tricks)}: {self._names[winner]} wins with {card_name(best)}"]
        if deal.is_over:
            lines.append(self._score_deal())
        return lines

    def _score_deal(self):
        deal = self._deal
        bid = deal.highest_bid
        side = side_of(deal.declarer)
        taken = deal.tricks_taken()[side]
        self._played += 1
        if taken >= bid:
            self._made += 1
            scorer, points = side, 10 * bid + taken - bid
        else:
            scorer, points = 1 - side, 10 * (bid - taken)
        self._scores[scorer] += points
        return (
            f"{self._side_name(side)} took {taken} of {bid}: "
            f"{points} points for {self._side_name(scorer)}"
        )

    def undo(self):
        if self._deal is None:
            raise CommandError("nothing to undo")
        self._deal.undo()
        return []

    # Reports

    def hand(self, seat):
        return [f"{self._names[seat]}: {hand_name(self._any_deal().hands[seat])}"]

    def table(self):
        deal = self._any_deal()
        lines = ["no trump" if deal.trump is None else f"trump {SUITS[deal.trump]}"]
        for seat in SEATS:
            lines.append(f"  {self._names[seat]}: {hand_name(deal.hands[seat])}")
        calls = [
            f"{self._names[seat]} {'pass' if call is PASS else call}"
            for seat, call in deal.call_list
        ]
        lines.append(f"auction: {', '.join(calls) or 'empty'}")
        if not deal.in_auction and not deal.is_passed_out:
            taken = deal.tricks_taken()
            sides = ", ".join(f"{self._side_name(side)} {taken[side]}" for side in (0, 1))
            lines.append(f"tricks: {sides}")
            if deal.tricks and not deal.tricks[-1].is_complete:
                lines.append(f"trick {len(deal.tricks)}: {self._format_plays(deal.tricks[-1])}")
        if deal.is_over:
            lines.append("deal over")
        else:
            action = "bid" if deal.in_auction else "play"
            lines.append(f"{self._names[deal.turn]} to {action}")
        return lines

    def tricks(self):
        deal = self._any_deal()
        lines = [
            f"trick {number}: {self._format_plays(trick)} - {self._names[deal.winner(trick)]}"
            for number, trick in enumerate(deal.complete_tricks, start=1)
        ]
        return lines or ["no tricks"]

    def scores(self):
        return [
            *(f"{self._side_name(side)}: {self._scores[side]}" for side in (0, 1)),
            f"{self._played} deals played, {self._made} made, {self._passed_out} passed out",
        ]

    # Looking ahead

    def solve(self):
        _, tricks = self._solvable_deal().best_play()
        return [", ".join(f"{self._side_name(side)} take {tricks[side]} more" for side in (0, 1))]

    def hint(self):
        deal = self._solvable_deal()
        side = side_of(deal.turn)
        choices = [f"{card_name(card)} {tricks[side]}" for card, tricks in deal.look_ahead()]
        return [f"{self._names[deal.turn]}: {', '.join(choices)}"]

    def finish(self):
        deal = self._solvable_deal()
        lines = []
        while deal.in_play:
            card, _ = deal.best_play()
            lines.append(f"{self._names[deal.turn]} plays {card_name(card)}")
            lines += self._play_card(card)
        return lines


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

# Each field parser returns the value of a field or raises ValueError.


def parse_name(word):
    if not re.fullmatch("[a-z]+", word):
        raise ValueError
    return word


def parse_trump(word):
    if word == "N":
        return None
    if len(word) != 1:
        raise ValueError
    return SUITS.index(word)


def parse_card(word):
    if len(word) != 2:
        raise ValueError
    return make_card(*word)


def parse_hand(word):
    """The cards of a hand in the order typed."""
    suits = word.split(".")
    if len(suits) != len(SUITS):
        raise ValueError
    cards = [make_card(suit, rank) for suit, ranks in zip(SUITS, suits) for rank in ranks]
    if not 1 <= len(cards) <= len(RANKS) or len(set(cards)) != len(cards):
        raise ValueError
    return cards


def parse_call(word):
    if word == "pass":
        return PASS
    if not re.fullmatch("0*[0-9]{1,2}", word) or not 1 <= int(word[-2:]) <= MAX_BID:
        raise ValueError
    return int(word[-2:])


FIELD_PARSERS = {
    "players": [parse_name] * 4,
    "deal": [parse_trump, parse_name] + [parse_hand] * 4,
    "bid": [parse_name, parse_call],
    "play": [parse_name, parse_card],
    "undo": [],
    "hand": [parse_name],
    "table": [],
    "tricks": [],
    "scores": [],
    "solve": [],
    "hint": [],
    "finish": [],
}


class Session:
    """Reads commands and passes them on to the current match."""

    def __init__(self):
        self._match = None

    def execute(self, line):
        """Run one command and return the lines to print."""
        word, *words = line.split()
        if word not in FIELD_PARSERS:
            raise CommandError(f"unknown command {word}")
        fields = self._parse_fields(FIELD_PARSERS[word], words)
        if word == "players":
            if len(set(fields)) < len(fields):
                raise CommandError("names must differ")
            self._match = Match(fields)
            return []

        match = self._match
        if match is None:
            raise CommandError("no players")
        if word == "deal":
            trump, name, *hands = fields
            return match.deal(trump, match.seat(name), hands)
        if word in ("bid", "play", "hand"):
            name, *rest = fields
            return getattr(match, word)(match.seat(name), *rest)
        return getattr(match, word)()

    @staticmethod
    def _parse_fields(parsers, words):
        if len(words) != len(parsers):
            raise CommandError("wrong number of fields")
        fields = []
        for parse, word in zip(parsers, words):
            try:
                fields.append(parse(word))
            except ValueError:
                raise CommandError(f"bad field {word}") from None
        return fields


def main():
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = session.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
