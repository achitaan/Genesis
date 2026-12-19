from collections import Counter


def solve(s: str) -> str:
    counts = Counter(s.split())
    freq = max(counts.values())
    word = min(w for w, count in counts.items() if count == freq)
    return f"{word} {freq}"
