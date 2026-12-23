import sys, math, statistics
from fractions import Fraction
for line in sys.stdin:
    p = line.split()
    try:
        a, b, n = Fraction(p[0]), Fraction(p[1]), int(p[2])
    except (ValueError, ZeroDivisionError) as e:
        print("bad", e)
        continue
    print(a, repr(b), a + b, a - b, a * b, -a, abs(a), a == b, a < b, a <= n, n == b, int(a), float(a), round(a), round(a, 2), math.floor(a), math.ceil(b))
    print(a + n, n - a, a * n, max(a, b), sum([a, b]), f"{a:.3f} {b:.0f} {a:>12} {a:+,.2f}", a.numerator, b.denominator, bool(a), {a: 1, b: 2, Fraction(n): 0})
    try:
        print(a / b, a // b, a % b, n / b, a // n, Fraction(n, b.numerator))
    except ZeroDivisionError as e:
        print("zero", e)
    xs = [a, b, a * b, Fraction(n)]
    print(statistics.mean(xs), statistics.median(xs), statistics.pstdev(xs), statistics.stdev(xs), statistics.pvariance(xs), statistics.variance(xs))
