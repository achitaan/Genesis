def part(n):
    if n == 0:
        return None
    return [n] * n


xs = [1, 2, 3]
xs[1:2] = part(3)
print(xs)
try:
    xs[:1] = part(0)
except TypeError:
    print("not a list")
rows = {"a": range(4), "b": [9, 8]}
for k in "ab":
    print(rows[k][1], rows[k][-1], len(rows[k]))
