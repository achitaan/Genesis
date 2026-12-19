def solve(s: str) -> str:
    a = sorted(map(int, s.split()))
    n = len(a)
    return f"{a[0]} {a[n // 2]} {a[95 * (n - 1) // 100]} {a[-1]}"
