"""Scholarship round: score applicants for each fund and hand out the places.

Applicants arrive as a CSV block, everything else as one-line commands:

    applicants                       CSV with a header row, closed by "end"
    fund KEY places=N amount=N title="..."
    need KEY RULE ARGS...            a condition for the fund
    weigh KEY MEASURE WEIGHT         part of the fund's score
    choose ID KEY KEY ...            an applicant's funds, best first
    check ID KEY                     which conditions are met, and the score
    shortlist KEY                    eligible applicants in order of merit
    allocate                         match applicants with funds
    letter ID                        letter with the outcome
    summary                          money spent and figures per fund

Places are matched by deferred acceptance: applicants propose in their own
order of choice and funds keep the best proposals, so nobody can lose out by
stating honest preferences.
"""

import csv
import shlex
import statistics
import sys
import textwrap
from collections import namedtuple
from functools import cached_property, partial
from operator import attrgetter

FIELDS = ["id", "name", "gpa", "income", "year", "subjects", "hours"]

Applicant = namedtuple("Applicant", FIELDS)


class RoundError(Exception):
    """Raised for commands that cannot be carried out."""


def whole(text, what):
    if not text.isdecimal():
        raise RoundError(f"{what} must be a whole number, not {text!r}")
    return int(text)


def decimal(text, what, low, high):
    try:
        value = float(text)
    except ValueError:
        raise RoundError(f"{what} must be a number, not {text!r}") from None
    if not low <= value <= high:
        raise RoundError(f"{what} must lie between {low} and {high}")
    return value


def parse_applicant(row):
    if None in row or None in row.values():
        raise RoundError("wrong number of columns")
    row = {key: value.strip() for key, value in row.items()}
    if not row["id"] or not row["name"]:
        raise RoundError("id and name are required")
    return Applicant(
        id=row["id"],
        name=row["name"],
        gpa=decimal(row["gpa"], "gpa", 0.0, 4.0),
        income=whole(row["income"], "income"),
        year=whole(row["year"], "year"),
        subjects=frozenset(row["subjects"].lower().split(";")),
        hours=whole(row["hours"] or "0", "hours"),
    )


# Conditions.  Each builder checks its arguments once and returns a pair:
# the text shown to people and the test applied to an applicant.

CONDITIONS = {}


def condition(name, count=None):
    """Register a builder; count is the exact number of arguments, if fixed."""
    def register(build):
        def checked(args):
            if not args or (count is not None and len(args) != count):
                raise RoundError(f"{name} takes {count or 'one or more'} argument(s)")
            return build(*args)
        CONDITIONS[name] = checked
        return build
    return register


@condition("gpa-at-least", 1)
def gpa_at_least(text):
    limit = decimal(text, "gpa", 0.0, 4.0)
    return f"gpa of {limit:.2f} or more", lambda a: a.gpa >= limit


@condition("income-below", 1)
def income_below(text):
    limit = whole(text, "income")
    return f"income below {limit:,}", lambda a: a.income < limit


@condition("studies")
def studies(*subjects):
    wanted = frozenset(map(str.lower, subjects))
    return "studies " + " or ".join(sorted(wanted)), lambda a: not wanted.isdisjoint(a.subjects)


@condition("in-year")
def in_year(*years):
    allowed = {whole(year, "year") for year in years}
    label = "/".join(map(str, sorted(allowed)))
    return f"in year {label}", lambda a: a.year in allowed


@condition("either", 2)
def either(first, second):
    """Combine two conditions, each quoted as one argument."""
    (left, test_left), (right, test_right) = map(build_condition, (first, second))
    return f"{left}, or {right}", lambda a: test_left(a) or test_right(a)


def build_condition(text):
    name, *args = shlex.split(text) or [""]
    if name not in CONDITIONS:
        raise RoundError(f"unknown condition {name!r}, try one of {', '.join(CONDITIONS)}")
    return CONDITIONS[name](args)


# Measures give a number per applicant; funds rescale them to 0..100 over
# their own pool, so weights compare like with like.

MEASURES = {
    "merit": attrgetter("gpa"),
    "need": lambda a: -a.income,
    "service": lambda a: min(a.hours, 200),
    "breadth": lambda a: len(a.subjects),
}


class Fund:
    def __init__(self, key, title, places, amount):
        self.key = key
        self.title = title
        self.places = places
        self.amount = amount
        self.conditions = []
        self.weights = {}

    def unmet(self, applicant):
        return [text for text, test in self.conditions if not test(applicant)]

    def rank(self, applicants):
        return Ranking(self, [a for a in applicants if not self.unmet(a)])


class Ranking:
    """The eligible applicants of one fund, with their scores."""

    def __init__(self, fund, pool):
        self.fund = fund
        self.pool = pool

    @cached_property
    def scores(self):
        totals = {a.id: 0.0 for a in self.pool}
        whole_weight = sum(self.fund.weights.values()) or 1
        for name, weight in self.fund.weights.items():
            values = {a.id: MEASURES[name](a) for a in self.pool}
            low = min(values.values(), default=0)
            spread = max(values.values(), default=0) - low
            for key, value in values.items():
                part = (value - low) / spread * 100 if spread else 100
                totals[key] += part * weight / whole_weight
        return {key: round(total, 2) for key, total in totals.items()}

    @cached_property
    def order(self):
        """Best first; equal scores go to the lower income, then by id."""
        return sorted(self.pool, key=lambda a: (-self.scores[a.id], a.income, a.id))

    @cached_property
    def position(self):
        return {a.id: place for place, a in enumerate(self.order)}

    def __contains__(self, key):
        return key in self.position


class Round:
    def __init__(self):
        self.applicants = {}
        self.funds = {}
        self.choices = {}
        self.awards = None

    def applicant(self, key):
        if key not in self.applicants:
            raise RoundError(f"no applicant {key!r}")
        return self.applicants[key]

    def fund(self, key):
        if key not in self.funds:
            raise RoundError(f"no fund {key!r}")
        return self.funds[key]

    def ranking(self, fund):
        return fund.rank(self.applicants.values())

    def allocate(self):
        if not any(self.choices.values()):
            raise RoundError("no applicant has chosen a fund yet")
        rankings = {key: self.ranking(fund) for key, fund in self.funds.items()}
        holding = {key: [] for key in self.funds}
        waiting = [(key, iter(funds)) for key, funds in self.choices.items()]
        while waiting:
            person, options = waiting.pop()
            target = next((f for f in options if person in rankings[f]), None)
            if target is None:
                continue
            held = holding[target]
            held.append((rankings[target].position[person], person, options))
            held.sort(key=lambda proposal: proposal[0])
            if len(held) > self.funds[target].places:
                _, loser, others = held.pop()
                waiting.append((loser, others))
        self.awards = {person: key for key, held in holding.items()
                       for _, person, _ in held}
        return holding

    def outcome(self):
        if self.awards is None:
            raise RoundError("nothing has been allocated since the last change")
        return self.awards


class Office:
    """Reads the input and writes the replies."""

    def __init__(self, source):
        self.lines = enumerate(source, 1)
        self.round = Round()
        self.handlers = {
            name.removeprefix("do_"): getattr(self, name)
            for name in dir(self) if name.startswith("do_")
        }
        self.changing = {"applicants", "fund", "need", "weigh", "choose"}

    def run(self):
        for number, line in self.lines:
            try:
                words = shlex.split(line, comments=True)
                if not words:
                    continue
                name, *args = words
                if name not in self.handlers:
                    raise RoundError(f"unknown command {name!r}")
                self.handlers[name](*args)
                if name in self.changing:
                    self.round.awards = None
            except RoundError as error:
                complain(number, error)
            except TypeError:
                complain(number, f"wrong arguments for {name!r}")
            except ValueError as error:
                complain(number, str(error).lower())

    def do_applicants(self):
        block = []
        for number, line in self.lines:
            if line.strip() == "end":
                break
            if line.strip():
                block.append((number, line))
        reader = csv.DictReader((line for _, line in block), skipinitialspace=True)
        if reader.fieldnames != FIELDS:
            raise RoundError("the header must be " + ",".join(FIELDS))
        added = 0
        for row in reader:
            try:
                applicant = parse_applicant(row)
                if applicant.id in self.round.applicants:
                    raise RoundError(f"{applicant.id} is listed twice")
            except RoundError as error:
                complain(block[reader.line_num - 1][0], error)
                continue
            self.round.applicants[applicant.id] = applicant
            added += 1
        print(f"{added} applicants added")

    def do_fund(self, key, *settings):
        given = dict(item.split("=", 1) for item in settings if "=" in item)
        if given.keys() != {"places", "amount", "title"} or len(settings) != 3:
            raise RoundError("a fund needs places=, amount= and title=")
        if key in self.round.funds:
            raise RoundError(f"fund {key} already exists")
        self.round.funds[key] = Fund(
            key, given["title"], whole(given["places"], "places"),
            whole(given["amount"], "amount"))

    def do_need(self, key, *words):
        self.round.fund(key).conditions.append(build_condition(shlex.join(words)))

    def do_weigh(self, key, measure, weight):
        fund = self.round.fund(key)
        if measure not in MEASURES:
            raise RoundError(f"unknown measure {measure!r}")
        fund.weights[measure] = whole(weight, "weight")

    def do_choose(self, key, *funds):
        applicant = self.round.applicant(key)
        chosen = [self.round.fund(name).key for name in dict.fromkeys(funds)]
        self.round.choices[applicant.id] = chosen

    def do_check(self, key, fund_key):
        applicant, fund = self.round.applicant(key), self.round.fund(fund_key)
        unmet = fund.unmet(applicant)
        print(f"{applicant.name} for {fund.title}")
        for text, _ in fund.conditions:
            print(f"  [{' ' if text in unmet else 'x'}] {text}")
        if not unmet:
            print(f"  score {self.round.ranking(fund).scores[key]:.2f}")

    def do_shortlist(self, key):
        fund = self.round.fund(key)
        ranking = self.round.ranking(fund)
        print(f"{fund.title}: {len(ranking.pool)} eligible")
        for place, applicant in enumerate(ranking.order, 1):
            if place == fund.places + 1:
                print("  " + "-" * 32)
            print(f"  {place:>2} {applicant.name:<20} {ranking.scores[applicant.id]:>8.2f}")

    def do_allocate(self):
        for key, held in self.round.allocate().items():
            fund = self.round.funds[key]
            names = [self.round.applicants[person].name for _, person, _ in held]
            print(f"{fund.title} ({len(held)}/{fund.places}): {'; '.join(names) or 'no award'}")

    def do_letter(self, key):
        applicant = self.round.applicant(key)
        fund_key = self.round.outcome().get(key)
        if fund_key:
            fund = self.round.funds[fund_key]
            choice = self.round.choices[key].index(fund_key) + 1
            body = (f"we are pleased to offer you the {fund.title}, worth {fund.amount:,}. "
                    f"It was number {choice} on your list of choices.")
        elif key not in self.round.choices:
            body = "you did not choose any fund, so your application was not considered."
        else:
            body = ("we are sorry to say that we cannot offer you an award this year. "
                    "All places at the funds you chose went to others or were closed to you.")
        fill = partial(textwrap.fill, width=60, initial_indent="  ", subsequent_indent="  ")
        print(f"  Dear {applicant.name},", fill(body), sep="\n")

    def do_summary(self):
        awards = self.round.outcome()
        spent = 0
        for key, fund in self.round.funds.items():
            winners = [self.round.applicants[p] for p, f in awards.items() if f == key]
            spent += fund.amount * len(winners)
            line = f"{key:<8}{len(winners):>3} x {fund.amount:>6,}"
            if winners:
                line += (f"  mean gpa {statistics.fmean(a.gpa for a in winners):.2f}"
                         f"  median income {statistics.median(a.income for a in winners):,.0f}")
            print(line)
        first = sum(self.round.choices[p][0] == f for p, f in awards.items())
        print(f"spent {spent:,}; {len(awards)} awards, {first} of them first choices")


def complain(number, problem):
    print(f"line {number}: {problem}")


if __name__ == "__main__":
    Office(sys.stdin).run()
