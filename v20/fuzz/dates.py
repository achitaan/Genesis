import sys
from datetime import date, datetime, timedelta

for line in sys.stdin:
    kind, a, b, n = line.rstrip("\n").split("|")
    try:
        if kind == "iso":
            d = date.fromisoformat(a)
            print(d, d.weekday(), d.toordinal(), d.strftime("%a %d %b %Y %j"), d + timedelta(days=int(n)))
            print((d - date.fromisoformat(b)).days, d < date.fromisoformat(b))
        elif kind == "time":
            t = datetime.strptime(a, "%Y-%m-%d %H:%M:%S")
            u = datetime.strptime(b, "%d/%m/%y %H:%M")
            print(t, u, t - u, repr(t - u), (t - u).total_seconds(), max(t, u), t + (t - u))
        else:
            x = timedelta(days=int(a), seconds=int(b))
            k = int(n)
            print(x, repr(x), x * k, -x, abs(x), x / timedelta(minutes=7), x % timedelta(hours=5))
            print(x // k, x / k)
    except ValueError as e:
        print("ValueError", e)
    except OverflowError:
        print("OverflowError")
    except ZeroDivisionError:
        print("ZeroDivisionError")
