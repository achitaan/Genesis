"""Radiocarbon dating worksheet.

Reads laboratory measurements and calibrates them against a small,
piecewise-linear calibration table.

Records (whitespace separated, # for comments):

    curve  CAL_BP  C14_AGE  SIGMA        add a calibration point
    sample ID CONTEXT AGE SIGMA          conventional age in 14C years BP
    fmc    ID CONTEXT FRACTION SIGMA     fraction modern carbon
    offset CONTEXT YEARS SIGMA           reservoir correction
    order  EARLIER LATER                 stratigraphic claim between contexts
"""
import math
import sys
from bisect import bisect_right
from collections import namedtuple

LIBBY_MEAN_LIFE = 8033
PRESENT = 1950

Point = namedtuple("Point", "cal c14 sigma")
Sample = namedtuple("Sample", "ident context age sigma")
Result = namedtuple("Result", "sample age sigma median mean intervals")


def age_from_fraction(fraction, sigma):
    """Return (age, error) in radiocarbon years for a fraction modern value."""
    age = -LIBBY_MEAN_LIFE * math.log(fraction)
    return age, LIBBY_MEAN_LIFE * sigma / fraction


def parse(lines):
    curve, samples, offsets, order, errors = {}, {}, {}, [], []

    def add_sample(ident, context, age, sigma):
        if ident in samples:
            raise ValueError(f"duplicate sample {ident}")
        if sigma <= 0:
            raise ValueError("sigma must be positive")
        samples[ident] = Sample(ident, context, age, sigma)

    for number, line in enumerate(lines, 1):
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        try:
            match fields:
                case ["curve", cal, c14, sigma]:
                    point = Point(int(cal), float(c14), float(sigma))
                    if point.sigma < 0:
                        raise ValueError("negative curve sigma")
                    curve[point.cal] = point
                case ["sample", ident, context, age, sigma]:
                    add_sample(ident, context, float(age), float(sigma))
                case ["fmc", ident, context, fraction, sigma]:
                    value = float(fraction)
                    if not 0 < value < 1.5:
                        raise ValueError(f"fraction {value} is implausible")
                    add_sample(ident, context,
                               *age_from_fraction(value, float(sigma)))
                case ["offset", context, years, sigma]:
                    offsets[context] = (float(years), float(sigma))
                case ["order", earlier, later]:
                    if earlier == later:
                        raise ValueError("a context cannot precede itself")
                    order.append((earlier, later))
                case [keyword, *_]:
                    raise ValueError(f"cannot read '{keyword}' record")
        except ValueError as exc:
            errors.append(f"line {number}: {exc}")

    points = [curve[cal] for cal in sorted(curve)]
    return points, list(samples.values()), offsets, order, errors


def interpolate(curve, cals, year):
    """Curve age and sigma at a calendar year inside the table."""
    index = min(bisect_right(cals, year), len(curve) - 1)
    low, high = curve[index - 1], curve[index]
    weight = (year - low.cal) / (high.cal - low.cal)
    c14 = low.c14 + weight * (high.c14 - low.c14)
    sigma = low.sigma + weight * (high.sigma - low.sigma)
    return c14, sigma


def posterior(curve, age, sigma):
    """Probability of each calendar year, or None if the curve cannot fit."""
    cals = [p.cal for p in curve]
    weights = {}
    for year in range(cals[0], cals[-1] + 1):
        c14, curve_sigma = interpolate(curve, cals, year)
        variance = sigma ** 2 + curve_sigma ** 2
        weight = math.exp(-(age - c14) ** 2 / (2 * variance))
        weights[year] = weight / math.sqrt(variance)
    total = sum(weights.values())
    if total < 1e-6:
        return None
    return {year: w / total for year, w in weights.items()}


def highest_density(density, mass):
    """Smallest set of years holding `mass` probability, as ranges."""
    chosen, covered = [], 0.0
    for year in sorted(density, key=lambda y: (-density[y], y)):
        if covered >= mass:
            break
        chosen.append(year)
        covered += density[year]
    ranges = []
    for year in sorted(chosen):
        if ranges and year == ranges[-1][1] + 1:
            ranges[-1][1] = year
        else:
            ranges.append([year, year])
    return [(a, b, sum(density[y] for y in range(a, b + 1)))
            for a, b in ranges]


def median_year(density):
    running = 0.0
    for year in sorted(density):
        running += density[year]
        if running >= 0.5:
            break
    return year


def calibrate(curve, sample, offsets):
    shift, shift_sigma = offsets.get(sample.context, (0.0, 0.0))
    age = sample.age - shift
    sigma = math.hypot(sample.sigma, shift_sigma)
    density = posterior(curve, age, sigma)
    if density is None:
        return Result(sample, age, sigma, None, None, [])
    mean = sum(year * p for year, p in density.items())
    return Result(sample, age, sigma, median_year(density), mean,
                  highest_density(density, 0.954))


def calendar_label(cal_bp):
    year = PRESENT - cal_bp
    return f"AD {year}" if year > 0 else f"{1 - year} BC"


def pooled(results):
    """Error-weighted mean age and the chi-squared agreement statistic."""
    weights = [1 / r.sigma ** 2 for r in results]
    mean = sum(w * r.age for w, r in zip(weights, results)) / sum(weights)
    chi2 = sum(w * (r.age - mean) ** 2 for w, r in zip(weights, results))
    return mean, math.sqrt(1 / sum(weights)), chi2


# 5% critical values of chi-squared for 1..10 degrees of freedom.
CHI2_CRITICAL = [3.84, 5.99, 7.81, 9.49, 11.07,
                 12.59, 14.07, 15.51, 16.92, 18.31]


def print_result(result):
    s = result.sample
    print(f"{s.ident} ({s.context}): {result.age:.0f} +/- {result.sigma:.0f} BP")
    if result.median is None:
        print("    outside the range of the calibration table")
        return
    print(f"    median {calendar_label(result.median)} "
          f"({result.median} cal BP)")
    for low, high, mass in result.intervals:
        print(f"    {calendar_label(high):>9} - {calendar_label(low):<9} "
              f"{mass:6.1%}")


def print_contexts(results):
    groups = {}
    for result in results:
        groups.setdefault(result.sample.context, []).append(result)
    print("\nContexts")
    for context, members in sorted(groups.items()):
        line = f"  {context:10} n={len(members)}"
        if len(members) > 1:
            mean, error, chi2 = pooled(members)
            freedom = len(members) - 1
            line += f"  pooled {mean:.0f} +/- {error:.0f}  chi2={chi2:.2f}"
            if freedom <= len(CHI2_CRITICAL):
                ok = chi2 <= CHI2_CRITICAL[freedom - 1]
                line += "  consistent" if ok else "  INCONSISTENT"
        print(line)
    return groups


def check_order(order, groups):
    if not order:
        return
    print("\nStratigraphy")
    for earlier, later in order:
        medians = []
        for context in (earlier, later):
            found = [r.median for r in groups.get(context, ())
                     if r.median is not None]
            medians.append(sum(found) / len(found) if found else None)
        if None in medians:
            verdict = "cannot test (no dated samples)"
        elif medians[0] > medians[1]:
            verdict = f"agrees, gap about {medians[0] - medians[1]:.0f} years"
        else:
            verdict = f"CONFLICT, reversed by {medians[1] - medians[0]:.0f} years"
        print(f"  {earlier} before {later}: {verdict}")


def main():
    curve, samples, offsets, order, errors = parse(sys.stdin)
    for error in errors:
        print(error)
    if len(curve) < 2:
        print("need at least two calibration points")
        return
    print(f"calibration table: {len(curve)} points, "
          f"{curve[0].cal}-{curve[-1].cal} cal BP\n")
    results = [calibrate(curve, sample, offsets) for sample in samples]
    for result in results:
        print_result(result)
    if not results:
        print("no samples")
        return
    groups = print_contexts(results)
    check_order(order, groups)


if __name__ == "__main__":
    main()
