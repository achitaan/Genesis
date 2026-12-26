import sys
from collections import Counter

RANKS = "23456789TJQKA"
NAMES = [
    "high card", "pair", "two pairs", "three of a kind", "straight",
    "flush", "full house", "four of a kind", "straight flush",
]


def evaluate(cards):
    """Return a comparable (category, tiebreak ranks) tuple for five cards."""
    values = [RANKS.index(card[0]) + 2 for card in cards]
    counts = Counter(values)
    # Order by multiplicity, then rank, so ties compare correctly.
    ordered = sorted(counts, key=lambda v: (counts[v], v), reverse=True)
    shape = sorted(counts.values(), reverse=True)

    flush = len({card[1] for card in cards}) == 1
    straight = len(counts) == 5 and max(values) - min(values) == 4
    if set(values) == {14, 2, 3, 4, 5}:
        straight = True
        ordered = [5, 4, 3, 2, 1]

    if straight and flush:
        category = 8
    elif shape == [4, 1]:
        category = 7
    elif shape == [3, 2]:
        category = 6
    elif flush:
        category = 5
    elif straight:
        category = 4
    elif shape == [3, 1, 1]:
        category = 3
    elif shape == [2, 2, 1]:
        category = 2
    elif shape == [2, 1, 1, 1]:
        category = 1
    else:
        category = 0
    return category, ordered


def main():
    first_wins = second_wins = 0
    for line in sys.stdin.read().splitlines():
        cards = line.split()
        if not cards:
            continue
        first = evaluate(cards[:5])
        second = evaluate(cards[5:])
        if first > second:
            first_wins += 1
            print("first", NAMES[first[0]])
        elif second > first:
            second_wins += 1
            print("second", NAMES[second[0]])
        else:
            print("tie", NAMES[first[0]])
    print(f"{first_wins}:{second_wins}")


if __name__ == "__main__":
    main()
