"""Ranges compared by value, and equality of containers whose items have different number types."""
from dataclasses import dataclass
from collections import deque
@dataclass(frozen=True)
class A:
    r: range
print(A(range(0, 3)) == A(range(0, 3)), A(range(0, 3)) == A(range(0, 4)))
print((1, range(0, 0)) == (1, range(5, 5)), range(3) == range(0, 3), range(0, 4, 2) == range(0, 3, 2))
s = {A(range(3)), A(range(0, 3)), A(range(1, 1))}
print(len(s), range(5, 0, -2) == range(5, 0, -2), range(3) != range(3))
d = deque([1, 2]); e = deque([1.0, 2.0]); print(d == e, deque() == d, deque([1]) == deque(["a"]))
print([1, 2] == [1.0, 2.0], {1, 2} == {1.0, 2.0}, {1: 2} == {1.0: 2.0}, frozenset([1]) == {1}, (1, 2) == [1, 2])
print({1: [1]} == {1: [1.0]}, None == 0, "" == 0, [None] == [0], [range(2)] == [range(0, 2)], range(2) in [range(0, 2)])
