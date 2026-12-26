from fractions import Fraction
from decimal import Decimal
a, b = Fraction(7, 3), 1; print(divmod(a, b))
a, b = Fraction(-7, 3), Fraction(1, 2); print(divmod(a, b))
d1 = Decimal("7.5")
print(divmod(7.5, 2), divmod(-7.5, 2.0), divmod(d1, 2), divmod(7, 2))
x = Fraction(5, 2)
try: print(divmod(x, 0))
except ZeroDivisionError as e: print(e)
import re
xs = [1, 2]
try: print(xs.index(5))
except ValueError as e: print(e)
try: print(["a"].index("q"))
except ValueError as e: print(e)
for t in ("a1", "b"):
    m = re.match(r"a(\d)", t)
    try: print(m.group(1))
    except AttributeError as e: print(e)
d = {"a": [1]}
try:
    for q in d.get("b"): print(q)
except TypeError as e: print(e)
try: print(d.get("b")[0])
except TypeError as e: print(e)
