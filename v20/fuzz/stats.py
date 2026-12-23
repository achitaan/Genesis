import sys, statistics, math
for line in sys.stdin:
    xs = [float(x) for x in line.split()]
    ys = [int(x) for x in xs if abs(x) < 1e300]
    try:
        for d in (xs,):
            print(statistics.mean(d), statistics.fmean(d), statistics.median(d), statistics.median_low(d), statistics.median_high(d), statistics.pstdev(d), statistics.stdev(d), statistics.pvariance(d), statistics.variance(d), statistics.mode(d), sum(d), sum(d, 0.0), math.fsum(d))
        print(statistics.mean(ys), statistics.median(ys), statistics.pstdev(ys), statistics.stdev(ys), statistics.variance(ys), statistics.mode(ys), sum(ys), math.prod(ys), f"{statistics.mean(ys):.3f}")
        print(math.sin(xs[0]), math.atan2(xs[0], xs[1]), math.hypot(xs[0], xs[1]), math.gcd(ys[0], ys[1]), math.lcm(ys[0], ys[1]), math.isfinite(xs[0]), sum(x for x in xs if x > 1e9))
    except statistics.StatisticsError as e:
        print("stats", e)
    except OverflowError:
        print("over")
print(math.factorial(25), math.comb(50, 7), math.perm(9, 3), (12345).bit_length(), (2.0).is_integer())
