"""site.txt: seasons, pitches and prices."""
import re
from bisect import bisect_right, insort
from collections import namedtuple

from conditions import parse_condition
from errors import SiteError
from words import (parse_amount, parse_date, parse_integer, parse_name,
                   parse_percent, parse_pitch, split_blanks)

SITE_FILE = "site.txt"
UNITS = ("stay", "night", "guest", "guest-night")

Period = namedtuple("Period", "first last season")
Category = namedtuple("Category", "name included most guest_price prices")
Extra = namedtuple("Extra", "name price unit")
Discount = namedtuple("Discount", "name percent condition")


class Site:
    def __init__(self):
        self.periods = []      # sorted, never overlapping
        self.categories = {}
        self.pitches = {}      # pitch -> name of its category, in file order
        self.extras = {}
        self.discounts = {}
        self.tax = None
        self.cancel_fees = {}  # days before arrival -> percent

    def season_names(self):
        return {period.season for period in self.periods}

    def period_of(self, night):
        """The period of a night, or None."""
        index = bisect_right(self.periods, night, key=lambda period: period.first)
        if index and night <= self.periods[index - 1].last:
            return self.periods[index - 1]
        return None

    def season_of(self, night):
        period = self.period_of(night)
        return period.season if period else None

    def pitches_of(self, category):
        return [pitch for pitch, name in self.pitches.items() if name == category]

    def cancel_percent(self, days):
        """The fee for cancelling this number of days before the arrival."""
        reached = [limit for limit in self.cancel_fees if limit <= days]
        return self.cancel_fees[max(reached)] if reached else 100


def load_site():
    try:
        with open(SITE_FILE, encoding="utf-8", errors="surrogateescape",
                  newline="\n") as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise SiteError(SITE_FILE + ": missing")
    site = Site()
    for number, line in enumerate(lines, 1):
        try:
            _read_line(site, line.split("#")[0])
        except ValueError:
            raise SiteError("%s: line %d: not understood" % (SITE_FILE, number))
    return site


def _read_line(site, line):
    words = split_blanks(line)
    if not words:
        return
    if words[0] == "discount":
        _read_discount(site, line)
    elif words[0] in STATEMENTS:
        STATEMENTS[words[0]](site, *_checked(words))
    else:
        raise ValueError(words[0])


def _checked(words):
    """The words after the keyword, if their number is right."""
    count = WORD_COUNTS.get(words[0])
    args = words[1:]
    if len(args) != count if count else len(args) < 2:
        raise ValueError("number of words")
    return args


def _require(condition):
    if not condition:
        raise ValueError("rule broken")


def _define(table, key, value):
    _require(key not in table)
    table[key] = value


def _read_season(site, name, first, last):
    period = Period(parse_date(first), parse_date(last), parse_name(name))
    _require(period.first <= period.last)
    _require(all(period.last < other.first or other.last < period.first
                 for other in site.periods))
    insort(site.periods, period)


def _read_category(site, name, included, most, price):
    category = Category(parse_name(name), parse_integer(included),
                        parse_integer(most), parse_amount(price), {})
    _require(category.included <= category.most)
    _define(site.categories, name, category)


def _read_price(site, category, season, price):
    _require(category in site.categories and season in site.season_names())
    _define(site.categories[category].prices, season, parse_amount(price))


def _read_pitch(site, category, *ranges):
    _require(category in site.categories)
    for word in ranges:
        first, dash, last = word.partition("-")
        letter, start = parse_pitch(first)[0], int(first[1:])
        end = start
        if dash:
            _require(parse_pitch(last)[0] == letter)
            end = int(last[1:])
            _require(start <= end)
        for number in range(start, end + 1):
            _define(site.pitches, letter + str(number), category)


def _read_extra(site, name, price, unit):
    _require(unit in UNITS)
    _define(site.extras, parse_name(name), Extra(name, parse_amount(price), unit))


def _read_discount(site, line):
    # the condition may follow "when" without a blank if it starts with "("
    match = re.fullmatch(
        r"[ \t]*discount[ \t]+([^ \t]+)[ \t]+([^ \t]+)[ \t]+when(?=[ \t(])(.*)", line)
    _require(match)
    name, percent, text = match.groups()
    condition = parse_condition(text, site.categories, site.season_names(), site.extras)
    _define(site.discounts, parse_name(name),
            Discount(name, parse_percent(percent), condition))


def _read_tax(site, amount):
    _require(site.tax is None)
    site.tax = parse_amount(amount)


def _read_cancel(site, days, percent):
    _define(site.cancel_fees, parse_integer(days), parse_percent(percent))


STATEMENTS = {"season": _read_season, "category": _read_category,
              "price": _read_price, "pitch": _read_pitch, "extra": _read_extra,
              "tax": _read_tax, "cancel": _read_cancel}
# pitch is missing here because it takes two or more words
WORD_COUNTS = {"season": 3, "category": 4, "price": 3, "extra": 3, "tax": 1, "cancel": 2}
