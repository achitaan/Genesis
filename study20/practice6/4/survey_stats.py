"""Statistical report on a small CSV data set.

Input: optional directives, a blank line, then CSV with a header row.
Directives, one per line:

    group COLUMN            compare the numeric columns across its values
    fit Y ~ X [+ X2 ...]    least-squares regression
    hist COLUMN [BINS]      text histogram
    test A B                paired comparison of two numeric columns
    cross COLUMN COLUMN     contingency table of two text columns
"""
import csv
import math
import statistics as st
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from itertools import accumulate, combinations, takewhile

MISSING = {"", "na", "n/a", "null", "-"}


class DataError(Exception):
    pass


@contextmanager
def section(title):
    """Print a heading, and turn a data problem into a remark under it."""
    print(f"\n{title}\n{'-' * len(title)}")
    try:
        yield
    except (DataError, st.StatisticsError) as error:
        print(f"skipped: {error}")


# Special functions for the p-values.

def incomplete_beta(a, b, x):
    """Regularised incomplete beta function, by Lentz's continued fraction."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1 - incomplete_beta(b, a, 1 - x)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x)) / a
    tiny = 1e-300
    c, d = 1.0, 0.0
    result = 1.0
    for i in range(300):
        m = i // 2
        if i == 0:
            term = 1.0
        elif i % 2 == 0:
            term = m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m))
        else:
            term = -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))
        d = 1 / ((1 + term * d) or tiny)
        c = (1 + term / c) or tiny
        result *= c * d
        if abs(1 - c * d) < 1e-12:
            break
    return front * (result - 1)


def t_test_p(t, freedom):
    return incomplete_beta(freedom / 2, 0.5, freedom / (freedom + t * t))


def f_test_p(f, above, below):
    return incomplete_beta(below / 2, above / 2, below / (below + above * f))


def chi_square_p(value, freedom):
    """Upper tail, from the series for the lower incomplete gamma function."""
    if value <= 0:
        return 1.0
    a, x = freedom / 2, value / 2
    term = total = 1 / a
    n = a
    while term > total * 1e-15:
        n += 1
        term *= x / n
        total += term
    return max(0.0, 1 - total * math.exp(-x + a * math.log(x) - math.lgamma(a)))


def p_text(p):
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


# The data set.

class Table:
    def __init__(self, lines):
        reader = csv.reader(lines, skipinitialspace=True)
        self.names = [name.strip() for name in next(reader, [])]
        if not self.names:
            raise DataError("there is no CSV data")
        if len(set(self.names)) < len(self.names):
            raise DataError("duplicate column names")
        self.rows = []
        self.problems = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(self.names):
                self.problems.append(f"record {len(self.rows) + len(self.problems) + 1} has "
                                     f"{len(row)} fields instead of {len(self.names)}: dropped")
                continue
            self.rows.append(dict(zip(self.names, map(str.strip, row))))
        self.kinds = {name: self.detect(name) for name in self.names}

    def detect(self, name):
        """A column is numeric if at least four fifths of its values are."""
        present = [row[name] for row in self.rows if row[name].lower() not in MISSING]
        numeric = [value for value in map(self.number, present) if value is not None]
        if not present or len(numeric) < 0.8 * len(present):
            for row in self.rows:
                row[name] = None if row[name].lower() in MISSING else row[name]
            return "text"
        for row in self.rows:
            value = self.number(row[name])
            if value is None and row[name].lower() not in MISSING:
                self.problems.append(f"{name}: {row[name]!r} is not a number: ignored")
            row[name] = value
        return "numeric"

    @staticmethod
    def number(text):
        try:
            value = float(text.replace(",", ""))
        except ValueError:
            return None
        return value if math.isfinite(value) else None

    def need(self, name, kind):
        if name not in self.kinds:
            raise DataError(f"there is no column {name!r}")
        if self.kinds[name] != kind:
            raise DataError(f"column {name!r} does not hold {kind} values")
        return name

    def numeric(self):
        return [name for name in self.names if self.kinds[name] == "numeric"]

    def complete(self, *names):
        """Tuples of the named columns from the rows where none is missing."""
        picked = (tuple(row[name] for name in names) for row in self.rows)
        return [values for values in picked if None not in values]

    def column(self, name):
        return [value for value, in self.complete(name)]


# Report sections.

def describe(table):
    print(f"{'column':<10}{'n':>4}{'mean':>10}{'sd':>10}{'min':>10}{'q1':>10}{'median':>10}"
          f"{'q3':>10}{'max':>10}  outliers")
    for name in table.numeric():
        values = sorted(table.column(name))
        if len(values) < 2:
            print(f"{name:<10}{len(values):>4}  too few values")
            continue
        q1, median, q3 = st.quantiles(values, method="inclusive")
        reach = 1.5 * (q3 - q1)
        outliers = [f"{v:g}" for v in values if not q1 - reach <= v <= q3 + reach]
        numbers = st.fmean(values), st.stdev(values), values[0], q1, median, q3, values[-1]
        print(f"{name:<10}{len(values):>4}"
              + "".join(f"{x:>10.2f}" for x in numbers) + f"  {' '.join(outliers) or '-'}")
    for name in table.names:
        if table.kinds[name] == "text":
            counts = Counter(table.column(name))
            common = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
            print(f"{name:<10}{sum(counts.values()):>4}  {len(counts)} distinct: "
                  + ", ".join(f"{value} ({n})" for value, n in common))


def ranks(values):
    """Average ranks, so that ties do not disturb Spearman's coefficient."""
    positions = defaultdict(list)
    for position, value in enumerate(sorted(values), 1):
        positions[value].append(position)
    return [st.fmean(positions[value]) for value in values]


def correlations(table):
    names = table.numeric()
    if len(names) < 2:
        raise DataError("needs two numeric columns")
    print(f"{'pair':<22}{'n':>4}{'pearson':>9}{'spearman':>10}")
    for a, b in combinations(names, 2):
        pairs = table.complete(a, b)
        if len(pairs) < 3 or any(len(set(side)) < 2 for side in zip(*pairs)):
            print(f"{a + ' / ' + b:<22}{len(pairs):>4}  not defined")
            continue
        x, y = zip(*pairs)
        print(f"{a + ' / ' + b:<22}{len(pairs):>4}{st.correlation(x, y):>9.3f}"
              f"{st.correlation(ranks(x), ranks(y)):>10.3f}")


def compare_groups(table, by):
    table.need(by, "text")
    for name in table.numeric():
        groups = defaultdict(list)
        for key, value in table.complete(by, name):
            groups[key].append(value)
        print(f"{name}: " + ", ".join(
            f"{key} {st.fmean(values):.2f} (n={len(values)})"
            for key, values in sorted(groups.items())))
        everything = [value for values in groups.values() for value in values]
        above, below = len(groups) - 1, len(everything) - len(groups)
        if above < 1 or below < 1:
            print("    too few values for an analysis of variance")
            continue
        center = st.fmean(everything)
        between = sum(len(v) * (st.fmean(v) - center) ** 2 for v in groups.values())
        within = sum((x - st.fmean(v)) ** 2 for v in groups.values() for x in v)
        if within == 0:
            print("    no variation inside the groups")
            continue
        f = (between / above) / (within / below)
        print(f"    F({above},{below}) = {f:.2f}, {p_text(f_test_p(f, above, below))}, "
              f"eta squared {between / (between + within):.2f}")


def solve(matrix, rhs):
    """Gauss-Jordan elimination with partial pivoting; also returns the inverse."""
    n = len(matrix)
    work = [[*row, *rhs_row, *(float(i == j) for j in range(n))]
            for i, (row, rhs_row) in enumerate(zip(matrix, rhs))]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(work[r][col]))
        if abs(work[pivot][col]) < 1e-9 * max(map(abs, matrix[col])):
            raise DataError("the predictors are linearly dependent")
        work[col], work[pivot] = work[pivot], work[col]
        work[col] = [x / work[col][col] for x in work[col]]
        for r in range(n):
            if r != col:
                times = work[r][col]
                work[r] = [x - times * y for x, y in zip(work[r], work[col])]
    return [row[n] for row in work], [row[n + 1:] for row in work]


def regression(table, target, predictors):
    for name in (target, *predictors):
        table.need(name, "numeric")
    data = table.complete(target, *predictors)
    size = len(predictors) + 1
    freedom = len(data) - size
    if freedom < 1:
        raise DataError(f"{len(data)} complete rows are not enough")
    y = [row[0] for row in data]
    x = [(1.0, *row[1:]) for row in data]
    normal = [[math.fsum(r[i] * r[j] for r in x) for j in range(size)] for i in range(size)]
    moments = [[math.fsum(r[i] * value for r, value in zip(x, y))] for i in range(size)]
    beta, inverse = solve(normal, moments)
    residuals = [value - math.sumprod(beta, r) for r, value in zip(x, y)]
    unexplained = math.fsum(e * e for e in residuals)
    total = math.fsum((value - st.fmean(y)) ** 2 for value in y)
    if total == 0:
        raise DataError(f"{target} never changes")
    variance = unexplained / freedom
    for i, name in enumerate(("intercept", *predictors)):
        error = math.sqrt(variance * inverse[i][i])
        verdict = p_text(t_test_p(beta[i] / error, freedom)) if error > 1e-12 else "exact"
        print(f"{name:<10}{beta[i]:>10.4f} +/- {error:.4f}  {verdict}")
    print(f"R squared {1 - unexplained / total:.3f}, residual sd {math.sqrt(variance):.3f}, "
          f"n = {len(data)}")


def histogram(table, name, bins=None):
    values = table.column(table.need(name, "numeric"))
    if not values:
        raise DataError("the column is empty")
    if bins is None:
        bins = math.ceil(math.log2(len(values))) + 1        # Sturges
    low, high = min(values), max(values)
    if low == high:
        bins = 1
    width = (high - low) / bins or 1.0
    counts = Counter(min(int((v - low) / width), bins - 1) for v in values)
    running = accumulate(counts[i] for i in range(bins))
    for i, seen in enumerate(running):
        print(f"{low + i * width:>9.2f} |{'#' * counts[i]:<16} {counts[i]:>2} "
              f"{seen / len(values):>5.0%}")


def paired_test(table, first, second):
    pairs = table.complete(table.need(first, "numeric"), table.need(second, "numeric"))
    if len(pairs) < 2:
        raise DataError("needs at least two complete pairs")
    gaps = [b - a for a, b in pairs]
    spread = st.stdev(gaps)
    if spread == 0:
        raise DataError("all the differences are equal")
    t = st.fmean(gaps) / (spread / math.sqrt(len(gaps)))
    print(f"mean change {st.fmean(gaps):+.3f}, t({len(gaps) - 1}) = {t:.2f}, "
          f"{p_text(t_test_p(t, len(gaps) - 1))}")


def crosstab(table, down, across):
    pairs = Counter(table.complete(table.need(down, "text"), table.need(across, "text")))
    rows = sorted({a for a, _ in pairs})
    cols = sorted({b for _, b in pairs})
    n = pairs.total()
    row_sum = {a: sum(pairs[a, b] for b in cols) for a in rows}
    col_sum = {b: sum(pairs[a, b] for a in rows) for b in cols}
    print(f"{'':<10}" + "".join(f"{b:>9}" for b in [*cols, "total"]))
    for a in rows:
        print(f"{a:<10}" + "".join(f"{pairs[a, b]:>9}" for b in cols) + f"{row_sum[a]:>9}")
    freedom = (len(rows) - 1) * (len(cols) - 1)
    if freedom < 1:
        raise DataError("one of the columns has a single value")
    chi = sum((pairs[a, b] - e) ** 2 / e for a in rows for b in cols
              for e in [row_sum[a] * col_sum[b] / n])
    print(f"chi squared({freedom}) = {chi:.2f}, {p_text(chi_square_p(chi, freedom))}")


def run_directive(table, words):
    match words:
        case ["group", by]:
            compare_groups(table, by)
        case ["fit", target, "~", *terms] if terms and set(terms[1::2]) <= {"+"} and len(terms) % 2:
            regression(table, target, terms[::2])
        case ["hist", name]:
            histogram(table, name)
        case ["hist", name, bins] if bins.isdecimal() and 1 <= int(bins) <= 50:
            histogram(table, name, int(bins))
        case ["test", first, second]:
            paired_test(table, first, second)
        case ["cross", down, across]:
            crosstab(table, down, across)
        case _:
            raise DataError("directive not understood")


def main():
    lines = iter(sys.stdin.read().splitlines())
    directives = [line.split() for line in takewhile(str.strip, lines)]
    try:
        table = Table(lines)
    except DataError as error:
        sys.exit(f"error: {error}")
    print(f"{len(table.rows)} rows, {len(table.names)} columns")
    for problem in table.problems:
        print(f"note: {problem}")
    with section("Summary"):
        describe(table)
    with section("Correlations"):
        correlations(table)
    for words in directives:
        with section(" ".join(words)):
            run_directive(table, words)


if __name__ == "__main__":
    main()
