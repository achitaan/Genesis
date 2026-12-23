import csv
import io
import itertools
import os.path
import sys
from collections import OrderedDict
from datetime import date, datetime, timedelta

for t in ["2021-02-28", "2024-02-29", "2023-02-29", "20240131", "2021-W01-1", "2020-W53-7", "2021-W53-1", "0000-01-01", "2021-1-1", "x", "9999-12-31", "0001-01-01", "2021-W01", "9999-W52-7", "2021-W01-9", "0000-W01-1", "2021W011"]:
    try:
        d = date.fromisoformat(t)
        print(d, repr(d), d.year, d.month, d.day, d.weekday(), d.isoweekday(), d.toordinal(), d.strftime("%A %d %B %Y, %a %b %j %y"), f"{d:%d.%m.%Y}")
        print(d + timedelta(days=30), d - timedelta(weeks=2), (d - date(2000, 1, 1)).days, d < date(2022, 1, 1), max(d, date(2022, 5, 5)))
    except ValueError as e:
        print("value", e)
    except OverflowError as e:
        print("overflow", e)
for t in ["2021-02-28 23:59", "2021-2-3 4:05", "2021-02-30 10:00", "2021-02-03 24:00", "2021-02-03 10:00x", "2021-02-0310:00"]:
    try:
        a = datetime.strptime(t, "%Y-%m-%d %H:%M")
        b = a + timedelta(minutes=90, seconds=5)
        print(a, b, repr(b), b - a, (b - a).total_seconds(), b.date(), b.hour, b.minute, a.isoformat(), a.strftime("%H:%M:%S %p %I"), a < b)
    except ValueError as e:
        print("value", e)
w = timedelta(hours=50, minutes=3)
print(w, repr(w), -w, abs(-w), w * 3, w // 7, w / 2, w / timedelta(hours=1), w // timedelta(hours=7), w % timedelta(hours=7), divmod(w, timedelta(days=1)), w.days, w.seconds, bool(timedelta()), sum([w, w], timedelta()))
print({date(2020, 1, 1): 1}[date.fromordinal(737425)], sorted([date(2021, 1, 1), date(2020, 5, 5)])[0])
text = 'a,b,c\n1,"x, y","he said ""hi"""\n\n2,"multi\nline",\n3\n"q"z,"",w\r\n'
for row in csv.reader(io.StringIO(text, newline="")):
    print(row)
for row in csv.DictReader(io.StringIO(text)):
    print(row["a"], row["c"], row)
rows = csv.reader(["h;i", "1;2"], delimiter=";")
head = next(rows)
print(head, list(rows))
o = OrderedDict()
for k in "abcd":
    o[k] = ord(k)
o.move_to_end("a")
print(o.popitem(last=False), list(o), o, "b" in o, OrderedDict(), len(o))
print(repr(os.path.commonprefix(["flower", "flow", "flight"])), repr(os.path.commonprefix([w for w in ["a"] if w > "b"])), repr(os.path.commonprefix(("a", "b"))))
print(list(itertools.chain.from_iterable([[1], [2, 3]])))
