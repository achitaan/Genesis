from operator import sub

def solve(s: str) -> str:
    values = list(map(int, s.split()))
    return ' '.join(map(str, map(sub, values[1:], values)))
