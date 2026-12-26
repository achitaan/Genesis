#!/usr/bin/env python3
"""Referee of a trick-taking card game for four players.

A card is a number 0..51: suit * 13 + rank, with suits in the order S H D C
and rank 0 being the ace.  Increasing numbers are therefore the order used in
all output (by suit, from high to low).  Seats are numbered 0..3.
"""

import re
import sys
from functools import lru_cache


class CommandError(Exception):
    """An error message to be printed for an input line."""


SUITS = "SHDC"
RANKS = "AKQJT98765432"
MAX_LOOKAHEAD = 4


def card_name(card):
    suit, rank = divmod(card, 13)
    return SUITS[suit] + RANKS[rank]


def suit_of(card):
    return card // 13


def hand_text(cards):
    return ".".join(
        "".join(RANKS[c % 13] for c in sorted(cards) if suit_of(c) == suit)
        for suit in range(4))


def next_seat(seat, steps=1):
    return (seat + steps) % 4


def trick_winner(leader, cards, trump):
    """The seat winning a complete trick; trump is a suit or None."""
    def strength(card):
        suit = suit_of(card)
        rank_value = 13 - card % 13
        if suit == trump:
            return 2, rank_value
        return (1 if suit == suit_of(cards[0]) else 0), rank_value

    best = max(range(4), key=lambda i: strength(cards[i]))
    return next_seat(leader, best)


def legal_cards(hand, trick):
    """The cards of hand that may be played to the trick, in output order."""
    cards = sorted(hand)
    if trick:
        following = [c for c in cards if suit_of(c) == suit_of(trick[0])]
        return following or cards
    return cards


# ------------------------------------------------------------ look-ahead

def value_after(hands, trump, leader, trick, card):
    """Tricks the side of seat 0 still takes if `card` is played next."""
    turn = next_seat(leader, len(trick))
    hands = hands[:turn] + (hands[turn] - {card},) + hands[turn + 1:]
    trick = trick + (card,)
    if len(trick) < 4:
        return best_value(hands, trump, leader, trick)
    winner = trick_winner(leader, trick, trump)
    return (winner % 2 == 0) + best_value(hands, trump, winner, ())


@lru_cache(maxsize=None)
def best_value(hands, trump, leader, trick):
    """Tricks the side of seat 0 takes with best play by both sides."""
    turn = next_seat(leader, len(trick))
    if not hands[turn]:
        return 0
    choose = max if turn % 2 == 0 else min
    return choose(value_after(hands, trump, leader, trick, card)
                  for card in legal_cards(hands[turn], trick))


# ------------------------------------------------------------ one deal

class Deal:
    """A deal, fully determined by the hands, the calls and the cards played.

    Everything else is derived by replaying that history, which makes undo
    a matter of removing the last entry.
    """

    def __init__(self, trump, first_caller, hands):
        self.trump = trump                  # suit number or None
        self.first_caller = first_caller
        self.dealt = [frozenset(hand) for hand in hands]
        self.size = len(self.dealt[0])
        self.calls = []                     # numbers, or None for a pass
        self.cards = []                     # in the order played
        self._replay()

    def add_call(self, call):
        self.calls.append(call)
        self._replay()

    def add_card(self, card):
        self.cards.append(card)
        self._replay()

    def undo(self):
        (self.cards or self.calls).pop()
        self._replay()

    def _replay(self):
        self.auction_over = (len(self.calls) >= 4
                             and self.calls[-3:] == [None] * 3)
        bids = [(call, i) for i, call in enumerate(self.calls)
                if call is not None]
        self.highest_bid = bids[-1][0] if bids else 0
        self.declarer = None
        if self.auction_over and bids:
            self.declarer = next_seat(self.first_caller, bids[-1][1])

        self.hands = list(self.dealt)
        self.tricks = []                    # (leader, cards, winner)
        self.leader = None if self.declarer is None else next_seat(self.declarer)
        self.trick = []
        for card in self.cards:
            self.hands[self.turn] = self.hands[self.turn] - {card}
            self.trick.append(card)
            if len(self.trick) == 4:
                winner = trick_winner(self.leader, self.trick, self.trump)
                self.tricks.append((self.leader, self.trick, winner))
                self.leader, self.trick = winner, []

    @property
    def over(self):
        if self.auction_over and self.declarer is None:
            return True
        return len(self.tricks) == self.size

    @property
    def in_play(self):
        return self.declarer is not None and not self.over

    @property
    def turn(self):
        """The seat that has to call or to play."""
        if self.leader is None:
            return next_seat(self.first_caller, len(self.calls))
        return next_seat(self.leader, len(self.trick))

    def tricks_of_side(self, side):
        return sum(winner % 2 == side for _, _, winner in self.tricks)

    def position(self):
        """The arguments of the look-ahead functions."""
        return tuple(self.hands), self.trump, self.leader, tuple(self.trick)

    def hint(self):
        """(card, tricks for the side to play) for every playable card."""
        hands, trump, leader, trick = self.position()
        turn = self.turn
        remaining = len(hands[turn])
        result = []
        for card in legal_cards(hands[turn], trick):
            value = value_after(hands, trump, leader, trick, card)
            result.append(
                (card, value if turn % 2 == 0 else remaining - value))
        return result


# ------------------------------------------------------------ the match

class Match:
    def __init__(self, names):
        self.names = names
        self.points = [0, 0]
        self.played = self.made = self.passed_out = 0
        self.deal = None

    def seat(self, name):
        if name not in self.names:
            raise CommandError(f"unknown player {name}")
        return self.names.index(name)

    def side_name(self, side):
        return f"{self.names[side]} and {self.names[side + 2]}"

    def _current_deal(self):
        if self.deal is None:
            raise CommandError("no deal")
        return self.deal

    def _check_turn(self, seat):
        if seat != self.deal.turn:
            raise CommandError(f"it is {self.names[self.deal.turn]}'s turn")

    # -- commands; each returns its output lines

    def start_deal(self, trump, name, hands):
        caller = self.seat(name)
        if self.deal and not self.deal.over:
            raise CommandError("the last deal is not over")
        if len({len(hand) for hand in hands}) > 1:
            raise CommandError("hands differ in size")
        seen = set()
        for hand in hands:
            for card in hand:
                if card in seen:
                    raise CommandError(f"{card_name(card)} is dealt twice")
                seen.add(card)
        self.deal = Deal(trump, caller, hands)
        return []

    def bid(self, name, call):
        seat = self.seat(name)
        deal = self.deal
        if deal is None or deal.auction_over:
            raise CommandError("no auction")
        self._check_turn(seat)
        if call is not None:
            if call <= deal.highest_bid:
                raise CommandError(
                    f"the bid must be above {deal.highest_bid}")
            if call > deal.size:
                raise CommandError(f"the bid must be at most {deal.size}")
        deal.add_call(call)
        if not deal.auction_over:
            return []
        if deal.declarer is None:
            self.passed_out += 1
            return ["passed out"]
        return [f"{self.names[deal.declarer]} needs {deal.highest_bid} tricks, "
                f"{self.names[deal.leader]} leads"]

    def play(self, name, card):
        seat = self.seat(name)
        deal = self.deal
        if deal is None or not deal.in_play:
            raise CommandError("no play")
        self._check_turn(seat)
        if card not in deal.hands[seat]:
            raise CommandError(f"{name} does not hold {card_name(card)}")
        if card not in legal_cards(deal.hands[seat], deal.trick):
            raise CommandError(f"{name} must follow suit")
        return self._play_card(card)

    def _play_card(self, card):
        deal = self.deal
        deal.add_card(card)
        if deal.trick:
            return []
        _, cards, winner = deal.tricks[-1]
        winning_card = cards[(winner - deal.tricks[-1][0]) % 4]
        lines = [f"trick {len(deal.tricks)}: {self.names[winner]} wins with "
                 f"{card_name(winning_card)}"]
        if deal.over:
            lines.append(self._score())
        return lines

    def _score(self):
        deal = self.deal
        side = deal.declarer % 2
        bid, taken = deal.highest_bid, deal.tricks_of_side(side)
        self.played += 1
        if taken >= bid:
            self.made += 1
            winner, points = side, 10 * bid + taken - bid
        else:
            winner, points = 1 - side, 10 * (bid - taken)
        self.points[winner] += points
        return (f"{self.side_name(side)} took {taken} of {bid}: "
                f"{points} points for {self.side_name(winner)}")

    def undo(self):
        deal = self.deal
        if deal is None or deal.over or not deal.calls:
            raise CommandError("nothing to undo")
        deal.undo()
        return []

    def hand(self, name):
        seat = self.seat(name)
        deal = self._current_deal()
        return [f"{name}: {hand_text(deal.hands[seat])}"]

    def table(self):
        deal = self._current_deal()
        lines = ["no trump" if deal.trump is None
                 else f"trump {SUITS[deal.trump]}"]
        lines += [f"  {name}: {hand_text(hand)}"
                  for name, hand in zip(self.names, deal.hands)]
        calls = ", ".join(
            f"{self.names[next_seat(deal.first_caller, i)]} "
            f"{'pass' if call is None else call}"
            for i, call in enumerate(deal.calls))
        lines.append(f"auction: {calls or 'empty'}")
        if deal.declarer is not None:
            lines.append("tricks: " + ", ".join(
                f"{self.side_name(s)} {deal.tricks_of_side(s)}"
                for s in (0, 1)))
        if deal.trick:
            lines.append(f"trick {len(deal.tricks) + 1}: "
                         f"{self._trick_text(deal.leader, deal.trick)}")
        if deal.over:
            lines.append("deal over")
        else:
            action = "play" if deal.in_play else "bid"
            lines.append(f"{self.names[deal.turn]} to {action}")
        return lines

    def _trick_text(self, leader, cards):
        return ", ".join(
            f"{self.names[next_seat(leader, i)]} {card_name(card)}"
            for i, card in enumerate(cards))

    def tricks(self):
        deal = self._current_deal()
        return [
            f"trick {number}: {self._trick_text(leader, cards)} - "
            f"{self.names[winner]}"
            for number, (leader, cards, winner) in enumerate(deal.tricks, 1)
        ] or ["no tricks"]

    def scores(self):
        return [f"{self.side_name(s)}: {self.points[s]}" for s in (0, 1)] + [
            f"{self.played} deals played, {self.made} made, "
            f"{self.passed_out} passed out"]

    def _lookahead_deal(self):
        deal = self.deal
        if deal is None or not deal.in_play:
            raise CommandError("no play")
        if any(len(hand) > MAX_LOOKAHEAD for hand in deal.hands):
            raise CommandError("too many cards left")
        return deal

    def solve(self):
        deal = self._lookahead_deal()
        remaining = len(deal.hands[deal.turn])
        first = best_value(*deal.position())
        return [f"{self.side_name(0)} take {first} more, "
                f"{self.side_name(1)} take {remaining - first} more"]

    def hint(self):
        deal = self._lookahead_deal()
        choices = ", ".join(f"{card_name(c)} {n}" for c, n in deal.hint())
        return [f"{self.names[deal.turn]}: {choices}"]

    def finish(self):
        deal = self._lookahead_deal()
        lines = []
        while not deal.over:
            # max() keeps the first of equally good cards
            card, _ = max(deal.hint(), key=lambda choice: choice[1])
            lines.append(f"{self.names[deal.turn]} plays {card_name(card)}")
            lines += self._play_card(card)
        return lines


# ------------------------------------------------------------ input fields
# Each parser returns the value of a field or raises ValueError.

def parse_name(word):
    if not re.fullmatch(r"[a-z]+", word):
        raise ValueError
    return word


def parse_trump(word):
    if word == "N":
        return None
    if len(word) != 1 or word not in SUITS:
        raise ValueError
    return SUITS.index(word)


def parse_hand(word):
    """The cards of a hand, in the order typed."""
    parts = word.split(".")
    if len(parts) != 4:
        raise ValueError
    cards = []
    for suit, ranks in enumerate(parts):
        if len(set(ranks)) != len(ranks):
            raise ValueError
        cards += [suit * 13 + RANKS.index(rank) for rank in ranks]
    if not 1 <= len(cards) <= 13:
        raise ValueError
    return cards


def parse_call(word):
    if word == "pass":
        return None
    if not word.isdigit() or not 1 <= int(word) <= 13:
        raise ValueError
    return int(word)


def parse_card(word):
    if len(word) != 2 or word[0] not in SUITS or word[1] not in RANKS:
        raise ValueError
    return SUITS.index(word[0]) * 13 + RANKS.index(word[1])


COMMANDS = {
    "players": (parse_name,) * 4,
    "deal": (parse_trump, parse_name) + (parse_hand,) * 4,
    "bid": (parse_name, parse_call),
    "play": (parse_name, parse_card),
    "undo": (),
    "hand": (parse_name,),
    "table": (),
    "tricks": (),
    "scores": (),
    "solve": (),
    "hint": (),
    "finish": (),
}


class Referee:
    def __init__(self):
        self.match = None

    def execute(self, words):
        command, fields = words[0], words[1:]
        if command not in COMMANDS:
            raise CommandError(f"unknown command {command}")
        parsers = COMMANDS[command]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for parse, word in zip(parsers, fields):
            try:
                values.append(parse(word))
            except ValueError:
                raise CommandError(f"bad field {word}") from None

        if command == "players":
            if len(set(values)) != 4:
                raise CommandError("names must differ")
            self.match = Match(values)
            return []
        if self.match is None:
            raise CommandError("no players")
        if command == "deal":
            trump, name, *hands = values
            return self.match.start_deal(trump, name, hands)
        return getattr(self.match, command)(*values)


def main():
    sys.set_int_max_str_digits(0)
    referee = Referee()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        words = [w for w in line.split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in referee.execute(words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
