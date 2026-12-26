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
    """Return (category index, tie-breaking ranks); larger is better."""
    counts = Counter(RANKS.index(card[0]) + 2 for card in cards)
    # Ranks ordered by how often they occur, then by value.
    ranks = sorted(counts, key=lambda rank: (counts[rank], rank), reverse=True)
    if ranks == [14, 5, 4, 3, 2]:
        ranks = [5, 4, 3, 2, 1]

    flush = len({card[1] for card in cards}) == 1
    straight = len(ranks) == 5 and ranks[0] - ranks[4] == 4
    if straight and flush:
        name = "straight flush"
    elif flush:
        name = "flush"
    elif straight:
        name = "straight"
    else:
        name = CATEGORY_BY_COUNTS[tuple(sorted(counts.values(), reverse=True))]
    return NAMES.index(name), ranks


def main():
    wins = {"first": 0, "second": 0, "tie": 0}
    for line in sys.stdin:
        cards = line.split()
        if not cards:
            continue
        first = evaluate(cards[:5])
        second = evaluate(cards[5:])
        if first > second:
            result = "first"
        elif second > first:
            result = "second"
        else:
            result = "tie"
        wins[result] += 1
        print(result, NAMES[max(first, second)[0]])
    print(f"{wins['first']}:{wins['second']}")


if __name__ == "__main__":
    main()
