"""Unpacking a value of unknown type, and match groups chosen by name."""
import re
def f(v):
    a, b = v
    return a, b
print(f((1, "x")), f([2, 3]))
for v in ([1], (1, 2, 3), "ab", "abc", {4: 5, 6: 7}, None):
    try:
        print(f(v))
    except (ValueError, TypeError) as e:
        print(type(e).__name__)
m = re.match(r"(?P<a>x)|(?P<b>y)", "y")
print(m.group(m.lastgroup), m.lastgroup)
for k in ("a", "b", "c"):
    try:
        print(m.group(k), m[k])
    except IndexError as e:
        print("no", e)
own = str.upper if m else str.lower
print(own("p"))
