import shlex, calendar, copy, heapq, sys, csv, io, bisect, math, datetime
from functools import cmp_to_key, partial
from itertools import starmap, zip_longest, compress
print(shlex.split("a 'b c' \"d \\\" e\" f\\ g ''"), shlex.quote("a b"), shlex.quote("ab"), shlex.join(["a", "b c"]))
for t in ["'a", 'a\\', '"x']:
    try: shlex.split(t)
    except ValueError as e: print(e)
print(calendar.monthrange(2024, 2)[1], calendar.isleap(1900), calendar.month_name[3], calendar.day_abbr[0], [m for m in calendar.month_abbr if m][:2])
a = {"x": [1, [2]], "y": []}
b = copy.deepcopy(a); c = copy.copy(a); a["x"].append([9]); print(a, b, c)
print(list(heapq.merge([1, 4, 9], [2, 3], [0])), list(heapq.merge(*[[3, 1], [2]], key=lambda x: -x)), heapq.nlargest(2, [(1, "a"), (3, "b")], key=lambda t: t[0]), heapq.nsmallest(2, [4, 2, 8]))
w = csv.writer(sys.stdout, lineterminator="\n")
w.writerow(["a,b", 1, 'q"', None, 2.5, True, "x\ny", ""]); w.writerows([[1, 2.5], [""], ["z", ""]]); w.writerow((1, "a")); w.writerow([None]); w.writerow([])
o = io.StringIO()
d = csv.DictWriter(o, fieldnames=["a", "b"], restval="-"); d.writeheader(); d.writerow({"a": 1, "b": 2}); d.writerow({"b": 3})
print("end", 5, sep="|", file=o); o.write("tail"); print(repr(o.getvalue()))
print(bisect.bisect_left([(1, "a"), (3, "b")], 2, key=lambda t: t[0]), bisect.bisect([1, 2, 2], 2, key=lambda x: x), math.gcd(12, 18, 27), math.lcm(2, 3, 4))
xs = [(1, 3)]; bisect.insort(xs, (0, 5), key=lambda t: t[1]); print(xs)
def cmp(a, b): return (a > b) - (a < b)
ws = ["b", "a", "c"]; ws.sort(key=cmp_to_key(cmp)); print(ws, sorted([3, 1, 2], key=cmp_to_key(lambda a, b: b - a)))
def area(w, h, unit="m"): return f"{w * h}{unit}"
f = partial(area, 3); print(f(4), partial(area, h=2)(5), list(starmap(area, [(1, 2), (3, 4)])), list(map(partial(int, base=2), ["101", "11"])))
print(list(zip_longest([1, 2], "a", [3], fillvalue="-")), list(compress("abc", [1, 0, 1])))
print("Hello World".swapcase(), "a\tb".expandtabs(4), "héllo wörld".translate(str.maketrans("öl", "o1", "h")), "abc".translate(str.maketrans({"a": "x", "b": None})), "a\nb\r\nc".splitlines(True), "ab1".isidentifier(), len("héé".encode()), len("é".encode("utf-8")))
x = datetime.date(2020, 12, 31); print(x.isocalendar()[1], x.replace(year=2021, month=1), x.isocalendar().week)
print(sorted(set().union([1], [2, 3])), sorted(set.union({1}, {5})), set.intersection({1, 2}, {2, 3}), sorted(set().union(*[[1], [4]])))
