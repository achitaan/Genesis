"""Referee of a trick-taking card game for four players.

Reads commands from standard input. A card is an int 0..51: suit * 13 + rank,
where suits are in the order S, H, D, C and rank 0 is the ace. Sorting cards
therefore gives the printing order.
"""

import re
import sys
from functools import lru_cache

SUITS = "SHDC"
RANKS = "AKQJT98765432"
SEATS = 4
MAX_SEARCH_CARDS = 4


class CommandError(Exception):
    """A command failed; the message is printed after the line number."""


# --- Cards ------------------------------------------------------------------

def suit_of(card):
    return card // len(RANKS)


def card_name(card):
    return SUITS[suit_of(card)] + RANKS[card % len(RANKS)]


def parse_card(word):
    if len(word) == 2 and word[0] in SUITS and word[1] in RANKS:
        return SUITS.index(word[0]) * len(RANKS) + RANKS.index(word[1])
    return None


def parse_hand(word):
    """The cards of a hand in the order typed, or None if it is not one."""
    parts = word.split(".")
    if len(parts) != len(SUITS):
        return None
    cards = []
    for suit, ranks in zip(SUITS, parts):
        if len(set(ranks)) != len(ranks) or not set(ranks) <= set(RANKS):
            return None
        cards.extend(parse_card(suit + rank) for rank in ranks)
    return cards if 1 <= len(cards) <= len(RANKS) else None


def format_hand(cards):
    return ".".join(
        "".join(card_name(c)[1] for c in sorted(cards) if suit_of(c) == suit)
        for suit in range(len(SUITS)))


def legal_cards(hand, trick):
    """The cards that may be played to a trick, in printing order."""
    if trick:
        following = [c for c in hand if suit_of(c) == suit_of(trick[0])]
        if following:
            return following
    return list(hand)


def winning_index(trick, trump):
    """Position within the trick of the winning card."""
    def strength(index):
        card = trick[index]
        suit = suit_of(card)
        kind = 2 if suit == trump else 1 if suit == suit_of(trick[0]) else 0
        return kind, -card
    return max(range(len(trick)), key=strength)


# --- Looking ahead ----------------------------------------------------------

def after_card(hands, trick, turn, card, trump):
    """Play a card; return (hands, trick, turn, winner or None)."""
    hands = tuple(tuple(c for c in hand if c != card) if seat == turn
                  else hand for seat, hand in enumerate(hands))
    trick = trick + (card,)
    if len(trick) < SEATS:
        return hands, trick, (turn + 1) % SEATS, None
    winner = (turn + 1 + winning_index(trick, trump)) % SEATS
    return hands, (), winner, winner


def value_of_card(hands, trick, turn, card, trump):
    """Tricks the first side still takes if `card` is played now."""
    hands, trick, turn, winner = after_card(hands, trick, turn, card, trump)
    won = 1 if winner is not None and winner % 2 == 0 else 0
    return won + best_value(hands, trick, turn, trump)


@lru_cache(maxsize=None)
def best_value(hands, trick, turn, trump):
    """Tricks the first side (seats 0 and 2) takes with best play by all."""
    if not hands[turn]:
        return 0
    choose = max if turn % 2 == 0 else min
    return choose(value_of_card(hands, trick, turn, card, trump)
                  for card in legal_cards(hands[turn], trick))


# --- A deal -----------------------------------------------------------------

class Deal:
    """One deal, stored as its history so that undo is simple.

    Everything else (hands, tricks, whose turn it is) is derived by `replay`.
    """

    def __init__(self, trump, starter, hands):
        self.trump = trump  # suit index, or None for no trump
        self.starter = starter
        self.dealt = [tuple(sorted(hand)) for hand in hands]
        self.calls = []  # None for pass, else the number bid
        self.plays = []  # cards in the order played
        self.replay()

    def replay(self):
        self.hands = tuple(self.dealt)
        self.trick = ()
        self.leader = None
        self.tricks = []  # (leader, cards, winner) of complete tricks
        if self.auction_open or self.declarer is None:
            return
        turn = self.leader = (self.declarer + 1) % SEATS
        for card in self.plays:
            self.hands, trick, turn, winner = after_card(
                self.hands, self.trick, turn, card, self.trump)
            if winner is not None:
                self.tricks.append(
                    (self.leader, self.trick + (card,), winner))
                self.leader = winner
            self.trick = trick

    @property
    def auction_open(self):
        return len(self.calls) < 4 or self.calls[-3:] != [None] * 3

    @property
    def highest_bid(self):
        return max((c for c in self.calls if c is not None), default=None)

    @property
    def declarer(self):
        """Seat of the highest bidder, or None if nobody has bid."""
        if self.highest_bid is None:
            return None
        return (self.starter + self.calls.index(self.highest_bid)) % SEATS

    @property
    def passed_out(self):
        return not self.auction_open and self.declarer is None

    @property
    def over(self):
        return self.passed_out or (not self.auction_open
                                   and not any(self.hands)
                                   and not self.trick)

    @property
    def playing(self):
        return not self.auction_open and not self.over

    @property
    def turn(self):
        if self.auction_open:
            return (self.starter + len(self.calls)) % SEATS
        return (self.leader + len(self.trick)) % SEATS

    def tricks_of(self, side):
        return sum(winner % 2 == side for _, _, winner in self.tricks)


def trick_text(names, leader, cards):
    return ", ".join(f"{names[(leader + i) % SEATS]} {card_name(card)}"
                     for i, card in enumerate(cards))


# --- A match ----------------------------------------------------------------

class Match:
    """The players, their scores and the current deal."""

    def __init__(self, names):
        self.names = names
        self.scores = [0, 0]
        self.played = self.made = self.passed = 0
        self.deal = None

    def side_name(self, side):
        return f"{self.names[side]} and {self.names[side + 2]}"

    def seat(self, name):
        if name not in self.names:
            raise CommandError(f"unknown player {name}")
        return self.names.index(name)

    def require_turn(self, seat):
        if seat != self.deal.turn:
            raise CommandError(f"it is {self.names[self.deal.turn]}'s turn")

    def require_deal(self):
        if self.deal is None:
            raise CommandError("no deal")
        return self.deal

    def start_deal(self, trump, name, *hands):
        starter = self.seat(name)
        if self.deal and not self.deal.over:
            raise CommandError("the last deal is not over")
        if len({len(hand) for hand in hands}) > 1:
            raise CommandError("hands differ in size")
        seen = set()
        for card in (card for hand in hands for card in hand):
            if card in seen:
                raise CommandError(f"{card_name(card)} is dealt twice")
            seen.add(card)
        self.deal = Deal(trump, starter, hands)
        best_value.cache_clear()
        return []

    def bid(self, name, call):
        seat = self.seat(name)
        deal = self.deal
        if deal is None or not deal.auction_open:
            raise CommandError("no auction")
        self.require_turn(seat)
        if call is not None:
            highest = deal.highest_bid
            if highest is not None and call <= highest:
                raise CommandError(f"the bid must be above {highest}")
            if call > len(deal.dealt[0]):
                raise CommandError(
                    f"the bid must be at most {len(deal.dealt[0])}")
        deal.calls.append(call)
        if deal.auction_open:
            return []
        deal.replay()
        if deal.passed_out:
            self.passed += 1
            return ["passed out"]
        return [f"{self.names[deal.declarer]} needs {deal.highest_bid} "
                f"tricks, {self.names[deal.leader]} leads"]

    def play(self, name, card):
        seat = self.seat(name)
        deal = self.deal
        if deal is None or not deal.playing:
            raise CommandError("no play")
        self.require_turn(seat)
        hand = deal.hands[seat]
        if card not in hand:
            raise CommandError(f"{name} does not hold {card_name(card)}")
        if card not in legal_cards(hand, deal.trick):
            raise CommandError(f"{name} must follow suit")
        completed = len(deal.tricks)
        deal.plays.append(card)
        deal.replay()
        if len(deal.tricks) == completed:
            return []
        _, cards, winner = deal.tricks[-1]
        winning_card = cards[winning_index(cards, deal.trump)]
        lines = [f"trick {len(deal.tricks)}: {self.names[winner]} wins with "
                 f"{card_name(winning_card)}"]
        if deal.over:
            lines.append(self.score())
        return lines

    def score(self):
        deal = self.deal
        side = deal.declarer % 2
        bid, taken = deal.highest_bid, deal.tricks_of(side)
        self.played += 1
        if taken >= bid:
            self.made += 1
            winner, points = side, 10 * bid + taken - bid
        else:
            winner, points = 1 - side, 10 * (bid - taken)
        self.scores[winner] += points
        return (f"{self.side_name(side)} took {taken} of {bid}: "
                f"{points} points for {self.side_name(winner)}")

    def undo(self):
        deal = self.deal
        if deal is None or deal.over or not deal.calls:
            raise CommandError("nothing to undo")
        (deal.plays or deal.calls).pop()
        deal.replay()
        return []

    def hand(self, name):
        seat = self.seat(name)
        deal = self.require_deal()
        return [f"{name}: {format_hand(deal.hands[seat])}"]

    def table(self):
        deal = self.require_deal()
        lines = ["no trump" if deal.trump is None
                 else f"trump {SUITS[deal.trump]}"]
        lines += [f"  {name}: {format_hand(hand)}"
                  for name, hand in zip(self.names, deal.hands)]
        calls = ", ".join(
            f"{self.names[(deal.starter + i) % SEATS]} "
            f"{'pass' if call is None else call}"
            for i, call in enumerate(deal.calls))
        lines.append(f"auction: {calls or 'empty'}")
        if not deal.auction_open and deal.declarer is not None:
            lines.append("tricks: " + ", ".join(
                f"{self.side_name(s)} {deal.tricks_of(s)}" for s in (0, 1)))
        if deal.trick:
            lines.append(f"trick {len(deal.tricks) + 1}: "
                         f"{trick_text(self.names, deal.leader, deal.trick)}")
        if deal.over:
            lines.append("deal over")
        else:
            action = "bid" if deal.auction_open else "play"
            lines.append(f"{self.names[deal.turn]} to {action}")
        return lines

    def tricks(self):
        deal = self.require_deal()
        return [
            f"trick {number}: {trick_text(self.names, leader, cards)}"
            f" - {self.names[winner]}"
            for number, (leader, cards, winner)
            in enumerate(deal.tricks, start=1)
        ] or ["no tricks"]

    def score_table(self):
        return [f"{self.side_name(s)}: {self.scores[s]}" for s in (0, 1)] + [
            f"{self.played} deals played, {self.made} made, "
            f"{self.passed} passed out"]

    # --- looking ahead ------------------------------------------------------

    def searchable_deal(self):
        deal = self.deal
        if deal is None or not deal.playing:
            raise CommandError("no play")
        if any(len(hand) > MAX_SEARCH_CARDS for hand in deal.hands):
            raise CommandError("too many cards left")
        return deal

    def solve(self):
        deal = self.searchable_deal()
        first = best_value(deal.hands, deal.trick, deal.turn, deal.trump)
        remaining = (sum(map(len, deal.hands)) + len(deal.trick)) // SEATS
        return [f"{self.side_name(0)} take {first} more, "
                f"{self.side_name(1)} take {remaining - first} more"]

    def card_values(self):
        """(card, tricks for the mover's side) for every legal card."""
        deal = self.searchable_deal()
        turn = deal.turn
        remaining = (sum(map(len, deal.hands)) + len(deal.trick)) // SEATS
        values = []
        for card in legal_cards(deal.hands[turn], deal.trick):
            first = value_of_card(deal.hands, deal.trick, turn, card,
                                  deal.trump)
            values.append(
                (card, first if turn % 2 == 0 else remaining - first))
        return values

    def hint(self):
        values = self.card_values()
        choices = ", ".join(f"{card_name(c)} {n}" for c, n in values)
        return [f"{self.names[self.deal.turn]}: {choices}"]

    def finish(self):
        deal = self.searchable_deal()
        lines = []
        while not deal.over:
            card, _ = max(self.card_values(), key=lambda pair: pair[1])
            name = self.names[deal.turn]
            lines.append(f"{name} plays {card_name(card)}")
            lines += self.play(name, card)
        return lines


# --- Commands ---------------------------------------------------------------

# Each field parser returns a (valid, value) pair.

def name_field(word):
    return bool(re.fullmatch(r"[a-z]+", word)), word


def trump_field(word):
    if word == "N":
        return True, None
    if len(word) == 1 and word in SUITS:
        return True, SUITS.index(word)
    return False, None


def call_field(word):
    if word == "pass":
        return True, None
    if re.fullmatch(r"[0-9]+", word) and 1 <= int(word) <= 13:
        return True, int(word)
    return False, None


def card_field(word):
    card = parse_card(word)
    return card is not None, card


def hand_field(word):
    hand = parse_hand(word)
    return hand is not None, hand


# command -> (field parsers, Match method)
COMMANDS = {
    "players": ((name_field,) * 4, None),
    "deal": ((trump_field, name_field) + (hand_field,) * 4, Match.start_deal),
    "bid": ((name_field, call_field), Match.bid),
    "play": ((name_field, card_field), Match.play),
    "undo": ((), Match.undo),
    "hand": ((name_field,), Match.hand),
    "table": ((), Match.table),
    "tricks": ((), Match.tricks),
    "scores": ((), Match.score_table),
    "solve": ((), Match.solve),
    "hint": ((), Match.hint),
    "finish": ((), Match.finish),
}


class Referee:
    def __init__(self):
        self.match = None

    def execute(self, words):
        """Check and run one command; return the lines it prints."""
        command, *fields = words
        if command not in COMMANDS:
            raise CommandError(f"unknown command {command}")
        parsers, method = COMMANDS[command]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for word, parser in zip(fields, parsers):
            valid, value = parser(word)
            if not valid:
                raise CommandError(f"bad field {word}")
            values.append(value)
        if command == "players":
            if len(set(values)) != SEATS:
                raise CommandError("names must differ")
            self.match = Match(values)
            return []
        if self.match is None:
            raise CommandError("no players")
        return method(self.match, *values)


def main():
    sys.set_int_max_str_digits(0)
    referee = Referee()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in referee.execute(words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
