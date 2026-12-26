import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_DOWN, ROUND_FLOOR, ROUND_CEILING, DivisionByZero
for line in sys.stdin:
    p = line.split(" ")
    try:
        a, b, n = Decimal(p[0]), Decimal(p[1]), int(p[2])
    except InvalidOperation as e:
        print("bad", e)
        continue
    print(a, b, a + b, a - b, a * b, -a, abs(a), repr(a), a == b, a < b, a <= n, a == n, n > b, int(a), float(a), round(a), bool(a))
    print(a + n, n - a, a * n, max(a, b), min(a, n), sum([a, b, a]), sum([a, b], Decimal("0.00")), f"{a:.2f} {a:,.1f} {a:>12} {a:+.0f} {a:%}", str(a))
    try:
        print(a / b, a // b, a % b)
    except DivisionByZero:
        print("div0")
    except InvalidOperation as e:
        print("inv", e)
    try:
        print(a.quantize(Decimal("0.01")), a.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), a.quantize(Decimal(1), ROUND_FLOOR), a.quantize(Decimal("0.1"), rounding=ROUND_CEILING), a.quantize(Decimal("1.000"), ROUND_DOWN), round(a, 1), a.normalize(), a.to_integral_value())
    except InvalidOperation as e:
        print("inv", e)
    print({a: 1, b: 2, Decimal(n): 3})
