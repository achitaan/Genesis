"""Survey analyser: frequencies, numeric summaries and cross tables.

Input has two parts separated by a line holding "---":

    directives:  q NAME choice OPT|OPT|...
                 q NAME scale LOW HIGH
                 q NAME number
                 freq NAME
                 stats NAME [by NAME]
                 cross NAME NAME
    data:        CSV with a header row starting with "id"

A blank answer is missing.  Answers that do not fit the question are
reported and treated as missing.
"""

import csv
import io
import math
import statistics
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import product

type Value = str | int | float | None
type Row = dict[str, Value]


@dataclass(frozen=True)
class Question:
    name: str

    def parse(self, text: str) -> Value:
        raise NotImplementedError

    def categories(self, seen: Sequence[Value]) -> list[Value]:
        """The order in which answers should be listed."""
        return sorted(set(seen))


@dataclass(frozen=True)
class Choice(Question):
    options: tuple[str, ...]

    def parse(self, text):
        folded = {o.casefold(): o for o in self.options}
        if text.casefold() not in folded:
            raise ValueError(f"{text!r} is not an option for {self.name}")
        return folded[text.casefold()]

    def categories(self, seen):
        return list(self.options)


@dataclass(frozen=True)
class Scale(Question):
    low: int
    high: int

    def parse(self, text):
        value = int(text) if text.lstrip("-").isdecimal() else None
        if value is None or not self.low <= value <= self.high:
            raise ValueError(f"{self.name} wants {self.low}..{self.high}, got {text!r}")
        return value

    def categories(self, seen):
        return list(range(self.low, self.high + 1))


@dataclass(frozen=True)
class Number(Question):
    def parse(self, text):
        try:
            value = float(text)
        except ValueError:
            value = math.nan
        if not math.isfinite(value):
            raise ValueError(f"{self.name} wants a number, got {text!r}")
        return value


def build_question(words: list[str]) -> Question:
    match words:
        case [name, "choice", first, *more]:
            options = tuple(o.strip() for o in " ".join([first, *more]).split("|"))
            return Choice(name, options)
        case [name, "scale", low, high] if int(low) < int(high) <= int(low) + 20:
            return Scale(name, int(low), int(high))
        case [name, "number"]:
            return Number(name)
    raise ValueError(f"bad question definition: {' '.join(words)}")


class Survey:
    def __init__(self, questions: dict[str, Question]) -> None:
        self.questions = questions
        self.rows: list[Row] = []
        self.issues: list[str] = []

    def load(self, text: str) -> None:
        reader = csv.DictReader(io.StringIO(text), restkey="_extra", restval="")
        header = reader.fieldnames or []
        if header[:1] != ["id"]:
            raise ValueError("data must start with a header whose first column is id")
        for name in self.questions:
            if name not in header:
                self.issues.append(f"no column for question {name}")
        seen_ids: set[str] = set()
        for record in reader:
            ident = record["id"].strip()
            if not ident or ident in seen_ids:
                self.issues.append(f"row with missing or repeated id {ident!r} dropped")
                continue
            seen_ids.add(ident)
            if "_extra" in record:
                self.issues.append(f"id {ident}: surplus columns ignored")
            row: Row = {"id": ident}
            for name, question in self.questions.items():
                raw = record.get(name, "").strip()
                try:
                    row[name] = question.parse(raw) if raw else None
                except ValueError as err:
                    self.issues.append(f"id {ident}: {err}")
                    row[name] = None
            self.rows.append(row)

    def question(self, name: str) -> Question:
        if name not in self.questions:
            raise ValueError(f"unknown question {name!r}")
        return self.questions[name]

    def answers(self, name: str) -> list[Value]:
        return [r[name] for r in self.rows if r[name] is not None]

    # -- analyses --------------------------------------------------------

    def freq(self, name: str) -> list[str]:
        question = self.question(name)
        values = self.answers(name)
        counts = Counter(values)
        out = [f"Frequencies: {name} (n={len(values)}, missing={len(self.rows) - len(values)})"]
        running = 0
        for category in question.categories(values):
            n = counts[category]
            running += n
            share = n / len(values) if values else 0
            out.append(
                f"  {category!s:<12}{n:>4}{share:>8.1%}"
                f"{running / max(len(values), 1):>8.1%}  {'#' * round(share * 30)}"
            )
        if counts:
            top = max(counts.values())
            modes = [str(c) for c in question.categories(values) if counts[c] == top]
            out.append(f"  mode: {', '.join(modes)}")
        return out

    def stats(self, name: str, group: str | None = None) -> list[str]:
        if isinstance(self.question(name), Choice):
            raise ValueError(f"stats needs a numeric question, {name} is a choice")
        out = [f"Statistics: {name}" + (f" by {group}" if group else "")]
        out.append(f"  {'group':<12}{'n':>4}{'mean':>9}{'median':>9}{'sd':>9}{'min':>8}{'max':>8}")
        subsets = [("all", self.rows)]
        if group:
            split = self.question(group)
            for category in split.categories(self.answers(group)):
                subsets.append((str(category), [r for r in self.rows if r[group] == category]))
        for label, rows in subsets:
            data = [r[name] for r in rows if r[name] is not None]
            if not data:
                out.append(f"  {label:<12}{0:>4}  no data")
                continue
            spread = f"{statistics.stdev(data):9.2f}" if len(data) > 1 else f"{'-':>9}"
            out.append(
                f"  {label:<12}{len(data):>4}{statistics.fmean(data):>9.2f}"
                f"{statistics.median(data):>9.2f}{spread}{min(data):>8g}{max(data):>8g}"
            )
        return out

    def cross(self, down: str, across: str) -> list[str]:
        first, second = self.question(down), self.question(across)
        if down == across:
            raise ValueError("cannot cross a question with itself")
        pairs = [(r[down], r[across]) for r in self.rows
                 if r[down] is not None and r[across] is not None]
        if not pairs:
            return [f"Cross table {down} x {across}: no complete answers"]
        cells = Counter(pairs)
        rows = first.categories([a for a, _ in pairs])
        cols = second.categories([b for _, b in pairs])
        row_sum = Counter(a for a, _ in pairs)
        col_sum = Counter(b for _, b in pairs)
        total = len(pairs)

        def line(label, items, last):
            return f"  {label!s:<12.12}" + "".join(f"{x!s:>10.9}" for x in items) + f"{last!s:>8}"

        out = [f"Cross table: {down} (rows) x {across} (columns), n={total}"]
        out.append(line("", cols, "total"))
        for r in rows:
            out.append(line(r, [cells[r, c] for c in cols], row_sum[r]))
            if row_sum[r]:
                out.append(line("  row %", [f"{cells[r, c] / row_sum[r]:.0%}" for c in cols], ""))
        out.append(line("total", [col_sum[c] for c in cols], total))
        out.extend(chi_square(cells, row_sum, col_sum, total))
        return out


def chi_square(cells: Counter, row_sum: Counter, col_sum: Counter, total: int) -> list[str]:
    # Empty rows and columns carry no information, so they are left out.
    rows = [r for r in row_sum if row_sum[r]]
    cols = [c for c in col_sum if col_sum[c]]
    freedom = (len(rows) - 1) * (len(cols) - 1)
    if freedom == 0:
        return ["  chi-square not defined (only one row or column in use)"]
    expected = {(r, c): row_sum[r] * col_sum[c] / total for r, c in product(rows, cols)}
    statistic = math.fsum((cells[k] - e) ** 2 / e for k, e in expected.items())
    cramer = math.sqrt(statistic / (total * (min(len(rows), len(cols)) - 1)))
    out = [f"  chi-square {statistic:.3f}, df {freedom}, Cramer's V {cramer:.3f}"]
    if thin := sum(e < 5 for e in expected.values()):
        out.append(f"  caution: {thin} of {len(expected)} expected counts are below 5")
    return out


def run(source: str) -> list[str]:
    head, marker, data = source.partition("\n---\n")
    if not marker:
        return ["error: no '---' line between directives and data"]
    questions: dict[str, Question] = {}
    requests: list[list[str]] = []
    errors: list[str] = []
    for number, line in enumerate(head.splitlines(), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if words[0] != "q":
            requests.append(words)
            continue
        try:
            question = build_question(words[1:])
            if question.name in questions:
                raise ValueError(f"question {question.name} defined twice")
            questions[question.name] = question
        except ValueError as err:
            errors.append(f"line {number}: {err}")

    survey = Survey(questions)
    try:
        survey.load(data)
    except (ValueError, csv.Error) as err:
        return [*errors, f"error: {err}"]

    out = [f"{len(survey.rows)} responses, {len(questions)} questions"]
    for words in requests:
        out.append("")
        try:
            match words:
                case ["freq", name]:
                    out += survey.freq(name)
                case ["stats", name]:
                    out += survey.stats(name)
                case ["stats", name, "by", group]:
                    out += survey.stats(name, group)
                case ["cross", down, across]:
                    out += survey.cross(down, across)
                case _:
                    raise ValueError(f"unknown request: {' '.join(words)}")
        except ValueError as err:
            out.append(f"error: {err}")
    if problems := errors + survey.issues:
        out += ["", f"Data problems ({len(problems)}):", *(f"  {p}" for p in problems)]
    return out


if __name__ == "__main__":
    print("\n".join(run(sys.stdin.read())))
