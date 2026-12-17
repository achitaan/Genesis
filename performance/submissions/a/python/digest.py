def solve(input: str) -> str:
    n, x = map(int, input.split())
    mask = 0xFFFFFFFF
    for _ in range(n):
        x ^= (x << 13) & mask
        x ^= x >> 17
        x ^= (x << 5) & mask
    return str(x)
