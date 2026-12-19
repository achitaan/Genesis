def solve(s: str) -> str:
    items = s.split()
    return f'{sum(map(int, items))} {len(items)}'
