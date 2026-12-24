"""Score cribbage hands, pick discards, and keep a league table.

Each input line is one of:
    hand PLAYER C C C C | STARTER [crib]
    discard PLAYER C C C C C C [own|theirs]
    peg C C C ...           (alternating players, A leads)
    table
Cards are written rank then suit, e.g. 5H TD JS AC.
"""

import sys
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median

RANKS = "A23456789TJQK"
SUITS = "CDHS"
SYMBOL = dict(zip(SUITS, "\u2663\u2666\u2665\u2660"))


def parse_card(token):
    token = token.upper().replace("10", "T")
    if len(token) != 2 or token[0] not in RANKS or token[1] not in SUITS:
        raise ValueError(f"'{token}' is not a card")
    return token


def parse_cards(tokens, expected=None):
    cards = [parse_card(t) for t in tokens]
    if expected is not None and len(cards) != expected:
        raise ValueError(f"expected {expected} cards, got {len(cards)}")
    repeated = [card for card, n in Counter(cards).items() if n > 1]
    if repeated:
        raise ValueError(f"card {repeated[0]} appears twice")
    return cards


def order(card):
    return RANKS.index(card[0]) + 1


def value(card):
    return min(order(card), 10)


def pretty(cards):
    return " ".join(c[0] + SYMBOL[c[1]] for c in cards)


def fifteens(cards):
    count = sum(
        1
        for size in range(2, len(cards) + 1)
        for group in combinations(cards, size)
        if sum(map(value, group)) == 15
    )
    return 2 * count


def pairs(cards):
    return sum(n * (n - 1) for n in Counter(c[0] for c in cards).values())


def runs(cards):
    """Points for runs: length times the number of ways to form the longest."""
    counts = Counter(order(c) for c in cards)
    total = 0
    length = 0
    ways = 1
    for rank in range(1, 15):
        if counts[rank]:
            length += 1
            ways *= counts[rank]
            continue
        if length >= 3:
            total += length * ways
        length, ways = 0, 1
    return total


def flush(hand, starter, is_crib):
    suits = {c[1] for c in hand}
    if len(suits) != 1:
        return 0
    if starter[1] in suits:
        return 5
    return 0 if is_crib else 4


def nobs(hand, starter):
    return 1 if "J" + starter[1] in hand else 0


def score_hand(hand, starter, is_crib=False):
    five = hand + [starter]
    parts = {
        "fifteens": fifteens(five),
        "pairs": pairs(five),
        "runs": runs(five),
        "flush": flush(hand, starter, is_crib),
        "nobs": nobs(hand, starter),
    }
    return {name: points for name, points in parts.items() if points}


def full_deck():
    return [rank + suit for suit in SUITS for rank in RANKS]


def expected_hand(keep, seen):
    rest = [c for c in full_deck() if c not in seen]
    scores = [sum(score_hand(keep, s).values()) for s in rest]
    return mean(scores), min(scores), max(scores)


def toss_value(toss):
    """A cheap estimate of what two cards are worth to whoever gets the crib."""
    first, second = toss
    worth = 0.0
    if first[0] == second[0]:
        worth += 3.0
    if value(first) + value(second) == 15:
        worth += 2.5
    gap = abs(order(first) - order(second))
    if gap in (1, 2):
        worth += 1.5 / gap
    worth += 1.2 * sum(c[0] == "5" for c in toss)
    if first[1] == second[1]:
        worth += 0.2
    return worth


def best_discards(six, own_crib):
    sign = 1 if own_crib else -1
    choices = []
    for toss in combinations(six, 2):
        keep = [c for c in six if c not in toss]
        average, low, high = expected_hand(keep, set(six))
        total = average + sign * toss_value(toss)
        choices.append((total, average, low, high, list(toss), keep))
    choices.sort(key=lambda ch: (-ch[0], ch[4]))
    return choices[:3]


def peg_points(pile, total):
    points = []
    if total == 15:
        points.append(("fifteen", 2))
    if total == 31:
        points.append(("thirty-one", 2))
    same = 1
    while same < len(pile) and pile[-same - 1][0] == pile[-1][0]:
        same += 1
    if same > 1:
        name = {2: "pair", 3: "pair royal", 4: "double pair royal"}[same]
        points.append((name, same * (same - 1)))
    for size in range(len(pile), 2, -1):
        tail = sorted(order(c) for c in pile[-size:])
        if all(b - a == 1 for a, b in zip(tail, tail[1:])):
            points.append((f"run of {size}", size))
            break
    return points


def replay_pegging(cards):
    """Cards are given in the order played. A new count starts when a card
    would take the total over 31; the previous player scores for last card."""
    scores = [0, 0]
    events = []
    pile, total, turn, last = [], 0, 0, None
    for card in cards:
        if total + value(card) > 31:
            if total != 31:
                scores[last] += 1
                events.append(f"{'AB'[last]} gets 1 for the go at {total}")
            pile, total = [], 0
        pile.append(card)
        total += value(card)
        got = peg_points(pile, total)
        for reason, points in got:
            scores[turn] += points
        note = ", ".join(f"{reason} {points}" for reason, points in got)
        events.append(f"{'AB'[turn]} plays {pretty([card])} ({total}) {note}".rstrip())
        last, turn = turn, 1 - turn
    if last is not None and total != 31:
        scores[last] += 1
        events.append(f"{'AB'[last]} gets 1 for last card")
    return events, scores


class League:
    def __init__(self):
        self.hands = defaultdict(list)
        self.best = None

    def record(self, player, points, cards):
        self.hands[player].append(points)
        if self.best is None or points > self.best[0]:
            self.best = (points, player, cards)

    def table(self):
        if not self.hands:
            return ["no hands scored yet"]
        rows = sorted(
            self.hands.items(), key=lambda item: (-sum(item[1]), item[0].lower())
        )
        lines = [f"{'player':<10}{'hands':>6}{'total':>7}{'median':>8}{'top':>5}"]
        for player, scores in rows:
            lines.append(
                f"{player:<10}{len(scores):>6}{sum(scores):>7}"
                f"{median(scores):>8.1f}{max(scores):>5}"
            )
        points, player, cards = self.best
        lines.append(f"best hand: {points} by {player} with {cards}")
        return lines


def cmd_hand(league, args):
    is_crib = bool(args) and args[-1].lower() == "crib"
    if is_crib:
        args = args[:-1]
    if len(args) != 7 or args[5] != "|":
        raise ValueError("usage: hand PLAYER C C C C | STARTER [crib]")
    player = args[0]
    cards = parse_cards(args[1:5] + args[6:], 5)
    hand, starter = cards[:4], cards[4]
    parts = score_hand(hand, starter, is_crib)
    points = sum(parts.values())
    detail = ", ".join(f"{k} {v}" for k, v in parts.items()) or "nothing"
    label = "crib" if is_crib else "hand"
    shown = f"{pretty(hand)} + {pretty([starter])}"
    league.record(player, points, shown)
    return [f"{player}'s {label} {shown}: {points} ({detail})"]


def cmd_discard(league, args):
    own = True
    if args and args[-1].lower() in ("own", "theirs"):
        own = args[-1].lower() == "own"
        args = args[:-1]
    if not args:
        raise ValueError("discard needs a player and six cards")
    six = parse_cards(args[1:], 6)
    lines = [f"{args[0]} holds {pretty(six)} ({'own' if own else 'their'} crib)"]
    for rank, choice in enumerate(best_discards(six, own), 1):
        total, average, low, high, toss, keep = choice
        lines.append(
            f"  {rank}. keep {pretty(keep)} throw {pretty(toss)}: "
            f"avg {average:.2f} [{low}-{high}], rating {total:.2f}"
        )
    return lines


def cmd_peg(league, args):
    cards = parse_cards(args)
    if not cards or len(cards) > 8:
        raise ValueError("pegging takes between 1 and 8 cards")
    events, (a, b) = replay_pegging(cards)
    return ["pegging:"] + [f"  {e}" for e in events] + [f"  A {a}, B {b}"]


COMMANDS = {
    "hand": cmd_hand,
    "discard": cmd_discard,
    "peg": cmd_peg,
    "table": lambda league, args: league.table(),
}


def main():
    league = League()
    rejected = 0
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        command = COMMANDS.get(words[0].lower())
        try:
            if command is None:
                raise ValueError(f"unknown command '{words[0]}'")
            print("\n".join(command(league, words[1:])))
        except ValueError as error:
            rejected += 1
            print(f"!! line {number}: {error}")
    print(f"done, {rejected} line(s) rejected")


if __name__ == "__main__":
    main()
