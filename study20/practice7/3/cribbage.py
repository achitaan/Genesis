"""Cribbage: score hands, choose a discard, and replay the pegging.

Lines of input:

    show HAND STARTER [crib]     score four cards with the starter
    keep SIX-CARDS [mine|yours]  which two cards to throw, and into whose crib
    peg  FOUR FOUR               play two hands out with a simple strategy
    race N SEED                  a match of N deals between the same players

Cards look like 5H, 10S or TS; hands are written with commas or dashes.
"""

from __future__ import annotations

import enum
import functools
import itertools
import sys
from collections import Counter
from typing import Iterable, NamedTuple, Sequence


class Suit(enum.Enum):
    CLUBS = "C"
    DIAMONDS = "D"
    HEARTS = "H"
    SPADES = "S"


class Rank(enum.IntEnum):
    ACE = 1
    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13

    @property
    def pips(self) -> int:
        return min(self.value, 10)

    @property
    def letter(self) -> str:
        return " A23456789TJQK"[self.value]


LETTERS = {rank.letter: rank for rank in Rank} | {"10": Rank.TEN, "1": Rank.ACE}


class CardError(ValueError):
    pass


@functools.total_ordering
class Card:
    __slots__ = ("rank", "suit")

    def __init__(self, rank: Rank, suit: Suit) -> None:
        self.rank = rank
        self.suit = suit

    @classmethod
    def parse(cls, text: str) -> Card:
        rank = LETTERS.get(text[:-1].upper())
        try:
            suit = Suit(text[-1:].upper())
        except ValueError:
            suit = None
        if rank is None or suit is None:
            raise CardError(f"{text!r} is not a card")
        return cls(rank, suit)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Card) and (self.rank, self.suit) == (other.rank, other.suit)

    def __lt__(self, other: Card) -> bool:
        return (self.rank, self.suit.value) < (other.rank, other.suit.value)

    def __hash__(self) -> int:
        return self.rank * 4 + "CDHS".index(self.suit.value)

    def __repr__(self) -> str:
        return self.rank.letter + self.suit.value


DECK = tuple(Card(rank, suit) for rank in Rank for suit in Suit)


class Score(NamedTuple):
    fifteens: int = 0
    pairs: int = 0
    runs: int = 0
    flush: int = 0
    nobs: int = 0

    @property
    def total(self) -> int:
        return sum(self)

    def __str__(self) -> str:
        parts = [f"{name} {value}" for name, value in self._asdict().items() if value]
        return f"{self.total} ({', '.join(parts)})" if parts else "nothing"


@functools.cache
def rank_points(ranks: tuple[int, ...]) -> tuple[int, int, int]:
    """Fifteens, pairs and runs of sorted ranks; suits do not matter for these."""
    ways = [1] + [0] * 15
    for rank in ranks:
        pips = min(rank, 10)
        for total in range(15, pips - 1, -1):
            ways[total] += ways[total - pips]
    counts = Counter(ranks)
    pairs = sum(n * (n - 1) for n in counts.values())

    runs = 0
    for start in counts:
        if start - 1 in counts:
            continue
        length, copies = 0, 1
        while start + length in counts:
            copies *= counts[start + length]
            length += 1
        if length >= 3:
            runs += length * copies
    return 2 * ways[15], pairs, runs


def score_hand(hand: Sequence[Card], starter: Card, crib: bool = False) -> Score:
    ranks = tuple(sorted(int(card.rank) for card in (*hand, starter)))
    flush = 0
    if len({card.suit for card in hand}) == 1:
        if starter.suit is hand[0].suit:
            flush = 5
        elif not crib:
            flush = 4
    nobs = int(any(card.rank is Rank.JACK and card.suit is starter.suit for card in hand))
    return Score(*rank_points(ranks), flush, nobs)


# ------------------------------------------------------------------ discards

@functools.cache
def crib_worth(low: int, high: int) -> float:
    """Average rank points of two thrown cards with three unknown ranks.

    The unknown cards are taken as an even mix of all ranks, which is close
    enough to compare one throw with another.
    """
    total = 0
    for others in itertools.combinations_with_replacement(range(1, 14), 3):
        distinct = len(set(others))
        weight = {1: 1, 2: 3, 3: 6}[distinct]
        total += weight * sum(rank_points(tuple(sorted((low, high, *others)))))
    return total / 13 ** 3


class Choice(NamedTuple):
    kept: tuple[Card, ...]
    thrown: tuple[Card, ...]
    average: float
    least: int
    most: int
    crib: float

    @property
    def value(self) -> float:
        return self.average + self.crib


def discards(six: Sequence[Card], own_crib: bool) -> list[Choice]:
    starters = [card for card in DECK if card not in six]
    choices = []
    for kept in itertools.combinations(sorted(six), 4):
        thrown = tuple(card for card in sorted(six) if card not in kept)
        totals = [score_hand(kept, starter).total for starter in starters]
        worth = crib_worth(*sorted(int(card.rank) for card in thrown))
        choices.append(Choice(kept, thrown, sum(totals) / len(totals),
                              min(totals), max(totals), worth if own_crib else -worth))
    choices.sort(key=lambda c: (-c.value, c.thrown))
    return choices


# ------------------------------------------------------------------- pegging

def peg_points(pile: Sequence[Card]) -> int:
    """Points for the card just laid on the pile, without go or last card."""
    count = sum(card.rank.pips for card in pile)
    points = 2 if count in (15, 31) else 0
    same = len(list(itertools.takewhile(lambda c: c.rank == pile[-1].rank, reversed(pile))))
    points += same * (same - 1)
    for length in range(len(pile), 2, -1):
        ranks = sorted(card.rank for card in pile[-length:])
        if all(b - a == 1 for a, b in itertools.pairwise(ranks)):
            return points + length
    return points


def choose_card(hand: Sequence[Card], pile: Sequence[Card]) -> Card | None:
    """Take the most points; otherwise play high but avoid leaving 5 or 21."""
    count = sum(card.rank.pips for card in pile)
    legal = [card for card in hand if count + card.rank.pips <= 31]
    if not legal:
        return None
    return max(legal, key=lambda card: (peg_points([*pile, card]),
                                        count + card.rank.pips not in (5, 21),
                                        card.rank.pips, card))


def play_out(first: Iterable[Card], second: Iterable[Card],
             trace: list[str] | None = None) -> list[int]:
    """Play both hands; the first player leads. Returns the points of each."""
    hands = [list(first), list(second)]
    scores = [0, 0]
    pile: list[Card] = []
    turn = last = 0
    while hands[0] or hands[1]:
        card = choose_card(hands[turn], pile)
        if card is None:
            turn = 1 - turn
            if choose_card(hands[turn], pile) is None:
                scores[last] += 1                       # a go
                if trace is not None:
                    trace.append(f"go to {'AB'[last]}")
                pile.clear()
                turn = 1 - last
            continue
        hands[turn].remove(card)
        pile.append(card)
        points = peg_points(pile)
        scores[turn] += points
        count = sum(c.rank.pips for c in pile)
        if trace is not None:
            trace.append(f"{'AB'[turn]} {card} {count}" + (f" +{points}" if points else ""))
        last = turn
        turn = 1 - turn
        if count == 31:
            pile.clear()
    if pile:
        scores[last] += 1
        if trace is not None:
            trace.append(f"last card to {'AB'[last]}")
    return scores


# --------------------------------------------------------------------- match

def shuffled(seed: int) -> Iterable[list[Card]]:
    """Endless decks from a small linear congruential generator."""
    state = seed & 0x7FFFFFFF
    while True:
        deck = list(DECK)
        for i in range(len(deck) - 1, 0, -1):
            state = (1103515245 * state + 12345) & 0x7FFFFFFF
            j = (state >> 8) % (i + 1)
            deck[i], deck[j] = deck[j], deck[i]
        yield deck


def play_deal(deck: Sequence[Card], dealer: int) -> tuple[list[int], str]:
    pone = 1 - dealer
    sixes = {pone: deck[0:12:2], dealer: deck[1:12:2]}
    starter = deck[12]
    picks = {who: discards(six, who == dealer)[0] for who, six in sixes.items()}
    points = [0, 0]
    if starter.rank is Rank.JACK:
        points[dealer] += 2
    pegged = play_out(picks[pone].kept, picks[dealer].kept)
    points[pone] += pegged[0]
    points[dealer] += pegged[1]
    for who, pick in picks.items():
        points[who] += score_hand(pick.kept, starter).total
    crib = picks[0].thrown + picks[1].thrown
    crib_score = score_hand(crib, starter, crib=True).total
    points[dealer] += crib_score
    return points, f"starter {starter}, crib {crib_score}"


# ------------------------------------------------------------------ commands

def parse_cards(text: str, count: int) -> list[Card]:
    cards = [Card.parse(part) for part in text.replace("-", ",").split(",")]
    if len(cards) != count:
        raise CardError(f"expected {count} cards but found {len(cards)}")
    return cards


def refuse_repeats(cards: Iterable[Card]) -> None:
    for card, times in Counter(cards).items():
        if times > 1:
            raise CardError(f"{card} is there {times} times")


def do_show(hand_text: str, starter_text: str, crib: str = "") -> None:
    hand, starter = parse_cards(hand_text, 4), Card.parse(starter_text)
    refuse_repeats([*hand, starter])
    if crib not in ("", "crib"):
        raise CardError(f"what does {crib!r} mean?")
    score = score_hand(hand, starter, crib == "crib")
    print(*sorted(hand), "+", starter, "=", score)


def do_keep(six_text: str, whose: str = "mine") -> None:
    six = parse_cards(six_text, 6)
    refuse_repeats(six)
    if whose not in ("mine", "yours"):
        raise CardError("the crib is either mine or yours")
    print("from", *sorted(six), f"({whose[:-1] if whose == 'yours' else 'my'} crib)")
    for choice in discards(six, whose == "mine")[:3]:
        print("  throw", *choice.thrown, "keep", *choice.kept,
              f" hand {choice.average:.2f} [{choice.least}-{choice.most}]"
              f" crib {choice.crib:+.2f} = {choice.value:.2f}")


def do_peg(first_text: str, second_text: str) -> None:
    first, second = parse_cards(first_text, 4), parse_cards(second_text, 4)
    refuse_repeats(first + second)
    trace: list[str] = []
    a, b = play_out(first, second, trace)
    print("; ".join(trace))
    print(f"  A pegs {a}, B pegs {b}")


def do_race(deals_text: str, seed_text: str) -> None:
    deals, seed = int(deals_text), int(seed_text)
    if not 1 <= deals <= 50:
        raise CardError("between 1 and 50 deals, please")
    totals = [0, 0]
    for number, deck in zip(range(deals), shuffled(seed)):
        points, note = play_deal(deck, dealer=number % 2)
        totals = [t + p for t, p in zip(totals, points)]
        print(f"  deal {number + 1}: {points[0]:>2} {points[1]:>2}   {note}")
        if max(totals) >= 121:
            print(f"  player {'AB'[totals[1] > totals[0]]} passes 121")
            break
    print("  score {}:{}".format(*totals))


COMMANDS = {"show": do_show, "keep": do_keep, "peg": do_peg, "race": do_race}


def main() -> None:
    for number, line in enumerate(sys.stdin, start=1):
        words = line.split("#")[0].split()
        if not words:
            continue
        command = COMMANDS.get(words[0])
        if command is None:
            print(f"line {number}: unknown command {words[0]}")
            continue
        try:
            command(*words[1:])
        except CardError as error:
            print(f"line {number}: {error}")
        except (TypeError, ValueError):
            print(f"line {number}: bad arguments for {words[0]}")


if __name__ == "__main__":
    main()
