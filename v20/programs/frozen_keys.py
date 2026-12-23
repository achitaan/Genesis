c = {}
a = frozenset({1, 2, 3}); b = frozenset({3, 2, 1}); 
s = set(); s.add(9); s.add(1); s.discard(9); s.add(3); s.add(2)
for k in (a, b, frozenset(s)): c[(k, "x")] = 1
print(len(c), (a, "x") == (b, "x"), len({a, b, frozenset(s)}))
def close(xs):
    todo, seen = list(xs), set(xs)
    while todo:
        x = todo.pop()
        for t in {5: [1, 2], 2: [3], 1: [2]}.get(x, []):
            if t not in seen: seen.add(t); todo.append(t)
    return frozenset(seen)
d = {}
for q in ({5}, {5, 1}, {2, 5}, {3, 5, 2, 1}): d[(close(q), "a")] = 1; d[(close(q), "b")] = 2
print(len(d), len({close({5}), close({5, 3})}))
