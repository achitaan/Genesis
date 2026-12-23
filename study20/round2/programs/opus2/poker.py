import sys
from collections import Counter

RANKS = "23456789TJQKA"
NAMES = [
    "high card",
    "pair",
    "two pairs",
    "three of a kind",
    "straight",
    "flush",
    "full house",
    "four of a kind",
    "straight flush",
]
CATEGORY_BY_COUNTS = {
    (1, 1, 1, 1, 1): "high card",
    (2, 1, 1, 1): "pair",
    (2, 2, 1): "two pairs",
    (3, 1, 1): "three of a kind",
    (3, 2): "full house",
    (4, 1): "four of a kind",
}


def evaluate(cards):
    """Return (category, ranks) so that better hands compare greater."""
    counts = Counter(RANKS.index(card[0]) + 2 for card in cards)
    # Most frequent ranks first, higher ranks first among equals.
    ranks = sorted(counts, key=lambda rank: (counts[rank], rank), reverse=True)
    pattern = tuple(counts[rank] for rank in ranks)

    if ranks == [14, 5, 4, 3, 2]:
        ranks = [5, 4, 3, 2, 1]
    is_straight = len(ranks) == 5 and ranks[0] - ranks[4] == 4
    is_flush = len({card[1] for card in cards}) == 1

    if is_straight and is_flush:
        name = "straight flush"
    elif is_flush:
        name = "flush"
    elif is_straight:
        name = "straight"
    else:
        name = CATEGORY_BY_COUNTS[pattern]
    return NAMES.index(name), ranks


def main():
    first_wins = second_wins = 0
    for line in sys.stdin:
        cards = line.split()
        if not cards:
            continue
        first = evaluate(cards[:5])
        second = evaluate(cards[5:])
        if first > second:
            first_wins += 1
            result = "first"
        elif second > first:
            second_wins += 1
            result = "second"
        else:
            result = "tie"
        print(result, NAMES[max(first, second)[0]])
    print(f"{first_wins}:{second_wins}")


if __name__ == "__main__":
    main()
