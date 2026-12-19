from itertools import accumulate

def solve(s: str) -> str:
    return ' '.join(map(str, accumulate(map(int, s.split()))))
