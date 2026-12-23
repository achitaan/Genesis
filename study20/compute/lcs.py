"""Longest common subsequence of two generated strings."""


def text(seed, n):
    out = []
    for _ in range(n):
        seed = (seed * 1103515245 + 12345) % 2147483648
        out.append("abcd"[seed // 65536 % 4])
    return "".join(out)


def lcs(a, b):
    prev = [0] * (len(b) + 1)
    for x in a:
        row = [0]
        for j, y in enumerate(b):
            row.append(prev[j] + 1 if x == y else max(prev[j + 1], row[j]))
        prev = row
    return prev[-1]


print(lcs(text(1, 2000), text(2, 2000)))
