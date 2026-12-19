from collections import Counter

def solve(s: str) -> str:
    counts = Counter(map(int, s.split()))
    return ' '.join(' '.join([str(x)] * counts[x]) for x in sorted(counts))
