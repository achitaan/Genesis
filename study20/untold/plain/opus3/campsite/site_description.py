"""The description of the campsite in site.txt."""

import re
from dataclasses import dataclass, field
from typing import Callable

from conditions import parse_condition
from words import (BadForm, parse_amount, parse_date, parse_integer, parse_name,
                   parse_percent, parse_pitches, split_blanks)

SITE_FILE = "site.txt"
EXTRA_UNITS = ("stay", "night", "guest", "guest-night")


class SiteError(Exception):
    """site.txt is missing or faulty; the text is the message for the user."""


@dataclass
class Category:
    name: str
    included_guests: int
    most_guests: int
    guest_price: int
    prices: dict = field(default_factory=dict)      # season name -> cents per night
    pitches: list = field(default_factory=list)


@dataclass
class Extra:
    name: str
    price: int
    unit: str


@dataclass
class Discount:
    name: str
    percent: int
    condition: Callable


@dataclass
class Period:
    season: str
    first: int      # first and last night
    last: int


class Site:
    def __init__(self):
        self.periods = []
        self.categories = {}
        self.pitches = {}           # pitch -> Category, in the order of site.txt
        self.extras = {}
        self.discounts = {}
        self.tax = None
        self.cancel_percents = {}   # days before arrival -> percent

    def season_of(self, night):
        """The name of the season of a night, or None."""
        for period in self.periods:
            if period.first <= night <= period.last:
                return period.season
        return None

    def open_nights(self, first, last):
        """How many nights from first to last (included) are in a season."""
        return sum(max(0, min(last, period.last) - max(first, period.first) + 1)
                   for period in self.periods)

    def open_run(self, night):
        """First and last night of the unbroken run of nights in seasons around a night."""
        first = last = night
        for period in sorted(self.periods, key=lambda period: period.first):
            if period.first <= last + 1 and period.last > last:
                last = period.last
        for period in sorted(self.periods, key=lambda period: -period.last):
            if period.last >= first - 1 and period.first < first:
                first = period.first
        return first, last

    def cancel_percent(self, days_before):
        """The fee, in percent of the total, for a cancellation so many days before arrival."""
        reached = [days for days in self.cancel_percents if days <= days_before]
        return self.cancel_percents[max(reached)] if reached else 100


def read_site():
    try:
        with open(SITE_FILE, encoding="utf-8", errors="surrogateescape", newline="\n") as file:
            lines = file.read().split("\n")
    except OSError:
        raise SiteError(f"{SITE_FILE}: missing") from None
    site = Site()
    for number, line in enumerate(lines, 1):
        text = line.partition("#")[0].strip(" \t")
        if not text:
            continue
        try:
            _add_statement(site, text)
        except BadForm:
            raise SiteError(f"{SITE_FILE}: line {number}: not understood") from None
    return site


def _add_statement(site, text):
    keyword, *words = split_blanks(text)
    if keyword == "discount":
        _add_discount(site, text)
        return
    if keyword == "pitch":
        _add_pitches(site, words)
        return
    if keyword not in _STATEMENTS:
        raise BadForm(keyword)
    add, count = _STATEMENTS[keyword]
    if len(words) != count:
        raise BadForm("wrong number of words")
    add(site, *words)


def _require(condition, message):
    if not condition:
        raise BadForm(message)


def _define(table, key, value):
    _require(key not in table, f"{key} is defined twice")
    table[key] = value


def _look_up(table, word):
    name = parse_name(word)
    _require(name in table, f"{name} is not defined")
    return table[name]


def _add_season(site, name, first, last):
    period = Period(parse_name(name), parse_date(first), parse_date(last))
    _require(period.first <= period.last, "the period ends before it starts")
    _require(site.open_nights(period.first, period.last) == 0, "the periods overlap")
    site.periods.append(period)


def _add_category(site, name, included, most, guest_price):
    category = Category(parse_name(name), parse_integer(included), parse_integer(most),
                        parse_amount(guest_price))
    _require(category.included_guests <= category.most_guests, "M is below G")
    _define(site.categories, category.name, category)


def _add_price(site, category, season, amount):
    prices = _look_up(site.categories, category).prices
    _look_up({period.season: period for period in site.periods}, season)
    _define(prices, season, parse_amount(amount))


def _add_pitches(site, words):
    _require(len(words) >= 2, "no pitch")
    category = _look_up(site.categories, words[0])
    for word in words[1:]:
        for pitch in parse_pitches(word):
            _define(site.pitches, pitch, category)
            category.pitches.append(pitch)


def _add_extra(site, name, amount, unit):
    _require(unit in EXTRA_UNITS, "unknown unit")
    _define(site.extras, parse_name(name), Extra(name, parse_amount(amount), unit))


def _add_discount(site, text):
    # The condition may follow "when" without a blank if it begins with a parenthesis.
    match = re.fullmatch(r"discount[ \t]+([^ \t]+)[ \t]+([^ \t]+)[ \t]+when(?=[ \t(])(.*)", text)
    _require(match, "wrong form")
    seasons = {period.season for period in site.periods}
    condition = parse_condition(match[3], site.categories, seasons, site.extras)
    name = parse_name(match[1])
    _define(site.discounts, name, Discount(name, parse_percent(match[2]), condition))


def _add_tax(site, amount):
    _require(site.tax is None, "a second tax")
    site.tax = parse_amount(amount)


def _add_cancel(site, days, percent):
    _define(site.cancel_percents, parse_integer(days), parse_percent(percent))


_STATEMENTS = {     # keyword -> function and number of words after the keyword
    "season": (_add_season, 3),
    "category": (_add_category, 4),
    "price": (_add_price, 3),
    "extra": (_add_extra, 3),
    "tax": (_add_tax, 1),
    "cancel": (_add_cancel, 2),
}
