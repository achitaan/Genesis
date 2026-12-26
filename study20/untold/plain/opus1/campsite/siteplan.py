"""The description of the campsite: reading site.txt."""

import re
from collections import namedtuple

from conditions import parse_condition
from errors import SiteError
from words import (parse_amount, parse_date, parse_integer, parse_name, parse_percent,
                   parse_pitch, split_words)

SITE_FILE = "site.txt"
UNITS = ("stay", "night", "guest", "guest-night")

Period = namedtuple("Period", "season first last")
Category = namedtuple("Category", "name included most extra_guest")
Extra = namedtuple("Extra", "name amount unit")
Discount = namedtuple("Discount", "name percent condition")


class Site:
    def __init__(self):
        self.periods = []
        self.categories = {}
        self.prices = {}    # (category, season) -> cents
        self.pitches = {}   # pitch -> category name, in the order of site.txt
        self.extras = {}
        self.discounts = {}
        self.tax = None
        self.cancel_fees = {}  # days before arrival -> percent

    def period_of(self, night):
        """The period that a night lies in, or None."""
        for period in self.periods:
            if period.first <= night <= period.last:
                return period
        return None

    def season_of(self, night):
        period = self.period_of(night)
        return period.season if period else None

    def price_of(self, category, night):
        """The price of a pitch for a night, or None if it cannot be booked."""
        return self.prices.get((category, self.season_of(night)))

    def pitches_of(self, category):
        return [pitch for pitch, name in self.pitches.items() if name == category]

    def cancel_percent(self, days):
        """The fee, in percent, for cancelling some days before arrival."""
        reached = [limit for limit in self.cancel_fees if limit <= days]
        return self.cancel_fees[max(reached)] if reached else 100


def load_site():
    try:
        with open(SITE_FILE, encoding="utf-8", errors="surrogateescape") as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise SiteError(SITE_FILE + ": missing")
    reader = _SiteReader()
    for number, line in enumerate(lines, 1):
        try:
            reader.read_line(line.partition("#")[0])
        except ValueError:
            raise SiteError("%s: line %d: not understood" % (SITE_FILE, number))
    return reader.site


def _define(table, key, value):
    if key in table:
        raise ValueError("defined twice")
    table[key] = value


def _known(table, name):
    if name not in table:
        raise ValueError("not defined: " + name)
    return name


class _SiteReader:
    """Adds statements to a site; a faulty one raises ValueError."""

    def __init__(self):
        self.site = Site()
        self.statements = {
            "season": self.season,
            "category": self.category,
            "price": self.price,
            "pitch": self.pitch,
            "extra": self.extra,
            "tax": self.tax,
            "cancel": self.cancel,
        }

    def read_line(self, text):
        words = split_words(text)
        if not words:
            return
        if words[0] == "discount":
            # Blanks inside the condition are optional, so it needs the text.
            self.discount(text)
        elif words[0] in self.statements:
            try:
                self.statements[words[0]](*words[1:])
            except TypeError:
                raise ValueError("wrong number of words")
        else:
            raise ValueError("unknown statement")

    def season(self, name, first, last):
        period = Period(parse_name(name), parse_date(first), parse_date(last))
        if period.last < period.first:
            raise ValueError("ends before it starts")
        for other in self.site.periods:
            if period.first <= other.last and other.first <= period.last:
                raise ValueError("night in two periods")
        self.site.periods.append(period)

    def category(self, name, included, most, amount):
        category = Category(parse_name(name), parse_integer(included),
                            parse_integer(most), parse_amount(amount))
        if category.most < category.included:
            raise ValueError("M below G")
        _define(self.site.categories, name, category)

    def price(self, category, season, amount):
        _known(self.site.categories, category)
        _known(self._season_names(), season)
        _define(self.site.prices, (category, season), parse_amount(amount))

    def pitch(self, category, first, *others):
        _known(self.site.categories, category)
        for word in (first,) + others:
            start, dash, end = word.partition("-")
            letter, low = parse_pitch(start)
            end_letter, high = parse_pitch(end) if dash else (letter, low)
            if end_letter != letter or high < low:
                raise ValueError("bad range")
            for number in range(low, high + 1):
                _define(self.site.pitches, "%s%d" % (letter, number), category)

    def extra(self, name, amount, unit):
        if unit not in UNITS:
            raise ValueError("unknown unit")
        _define(self.site.extras, name, Extra(parse_name(name), parse_amount(amount), unit))

    def discount(self, text):
        match = re.fullmatch(r"[ \t]*discount[ \t]+([^ \t]+)[ \t]+([^ \t]+)[ \t]+when(?=[ \t(])(.*)",
                             text)
        if not match:
            raise ValueError("not a discount")
        defined = {
            "category": self.site.categories,
            "season": self._season_names(),
            "extra": self.site.extras,
        }
        discount = Discount(parse_name(match[1]), parse_percent(match[2]),
                            parse_condition(match[3], defined))
        _define(self.site.discounts, discount.name, discount)

    def tax(self, amount):
        if self.site.tax is not None:
            raise ValueError("defined twice")
        self.site.tax = parse_amount(amount)

    def cancel(self, days, percent):
        _define(self.site.cancel_fees, parse_integer(days), parse_percent(percent))

    def _season_names(self):
        return {period.season for period in self.site.periods}
