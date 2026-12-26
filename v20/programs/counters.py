from collections import Counter, deque
a, b = Counter("aabbbc"), Counter("abd")
print(a + b, a - b, a | b, a & b, a.total(), list(a.elements()), Counter({"x": 2, "y": 0}))
a += b
print(a); a -= Counter("aaaa"); print(a); a |= b; print(a); a &= b; print(a)
a.subtract("ad"); print(a, a["zz"], a == b); a.subtract({"q": 3}); print(a, sorted(a.items()))
d = deque([1, 2, 3, 4], maxlen=5)
d.rotate(1); print(d); d.rotate(-2); print(d); d.extendleft([7, 8]); print(d, d.count(7), d.index(7)); d.reverse(); print(d); d.rotate(); print(d)
