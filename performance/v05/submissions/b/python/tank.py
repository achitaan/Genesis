def solve(s: str) -> str:
    n, x = map(int, s.split())
    level = zeros = 0
    for _ in range(n):
        x = x * 48271 % 2147483647
        level += x % 101 - 50
        if level <= 0:
            level = 0
            zeros += 1
        elif level > 500:
            level = 500
    return f"{level} {zeros}"
