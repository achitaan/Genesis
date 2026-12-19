def solve(s: str) -> str:
    values = sorted(map(int, s.split()))
    n = len(values)
    return f"{values[0]} {values[n // 2]} {values[95 * (n - 1) // 100]} {values[-1]}"
