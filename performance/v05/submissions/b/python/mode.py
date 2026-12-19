from collections import Counter


def solve(s: str) -> str:
    counts = Counter(s.split())
    frequency = max(counts.values())
    word = min(w for w, count in counts.items() if count == frequency)
    return f"{word} {frequency}"
