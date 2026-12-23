xs = [5, 3, 5, 1]
print(xs.index(5, 1), xs.index(1, 2, 4), xs.pop(-1), xs.pop(0), xs.sort() , xs)
xs.insert(-1, 9); xs.extend((1, 2)); xs += (7,); print(xs, xs.count(9), xs.copy() is xs)
try: xs.index(5, 3)
except ValueError as e: print("no")
d = {"a": 1}
print(d.get("b"), d.get("a", 0), d.pop("zz", None), d.setdefault("q"), d.popitem(), list(d))
s = {1, 2}; s.update({3}, [4]); s |= {5}; s -= {1}; s ^= {2, 9}; s &= {3, 4, 5, 9}
print(sorted(s), s.union([1], (2,)) == {1, 2, 3, 4, 5, 9}, s.intersection([3], {3, 4}), s.difference([3], [4]), s.issuperset([3]), sorted(s.symmetric_difference([3])), s.isdisjoint([1]))
s.intersection_update({3, 4}); s.symmetric_difference_update({4, 8}); print(sorted(s), max(s, default=0), min([], default="none"))
