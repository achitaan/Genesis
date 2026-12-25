"""site.txt: the seasons, pitches and prices of the campsite."""
import re
from dataclasses import dataclass, field

from conditions import parse_condition, separate_symbols
from errors import SiteError
from words import (INTEGER, parse_amount, parse_day, parse_integer, parse_name, parse_percent,
                   split_words)

UNITS = ("stay", "night", "guest", "guest-night")


@dataclass
class Category:
    name: str
    included: int               # guests covered by the price
    most: int                   # guests allowed
    guest_amount: int           # for each further guest and night
    prices: dict = field(default_factory=dict)      # season -> amount
    pitches: list = field(default_factory=list)


@dataclass
class Extra:
    name: str
    amount: int
    unit: str


@dataclass
class Discount:
    name: str
    percent: int
    condition: object           # a function of a Stay


class Site:
    def __init__(self):
        self.periods = []       # (first night, last night, season)
        self.seasons = set()
        self.categories = {}
        self.pitches = {}       # pitch -> Category
        self.extras = {}
        self.discounts = {}
        self.tax = None
        self.cancel_percents = {}       # days before arrival -> percent

    def season_of(self, night):
        """The season of a night, or None."""
        for first, last, season in self.periods:
            if first <= night <= last:
                return season
        return None

    def open_nights(self, first, last):
        """The number of nights from first to last that are in a season."""
        return sum(max(0, min(last, end) - max(first, start) + 1)
                   for start, end, _ in self.periods)

    def open_run(self, night):
        """First and last night of the unbroken run of nights in seasons around a night in one."""
        first = last = night
        # Sorted by time, periods that follow each other directly can be joined in one pass.
        for start, end, _ in sorted(self.periods):
            if start <= last + 1 and end > last:
                last = end
        for start, end, _ in sorted(self.periods, reverse=True):
            if end >= first - 1 and start < first:
                first = start
        return first, last

    def cancel_percent(self, days):
        """The percentage of the total to be paid if cancelled so many days before arrival."""
        reached = [limit for limit in self.cancel_percents if limit <= days]
        return self.cancel_percents[max(reached)] if reached else 100


def load_site(path="site.txt"):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as file:
            lines = file.read().split("\n")
    except OSError:
        raise SiteError("site.txt: missing") from None
    site = Site()
    for number, line in enumerate(lines, 1):
        text = line.split("#", 1)[0]
        words = split_words(text)
        if not words:
            continue
        if words[0] == "discount":
            words = split_words(separate_symbols(text))
        try:
            _read_statement(site, words)
        except ValueError:
            raise SiteError(f"site.txt: line {number}: not understood") from None
    return site


def _require(condition):
    if not condition:
        raise ValueError


def _read_statement(site, words):
    reader = _STATEMENTS.get(words[0])
    _require(reader)
    reader(site, *_checked_arguments(words))


def _checked_arguments(words):
    keyword, arguments = words[0], words[1:]
    least, most = _ARGUMENT_COUNTS[keyword]
    _require(len(arguments) >= least and (most is None or len(arguments) <= most))
    return arguments


def _read_season(site, name, first, last):
    parse_name(name)
    first, last = parse_day(first), parse_day(last)
    _require(first <= last)
    _require(all(last < start or end < first for start, end, _ in site.periods))
    site.periods.append((first, last, name))
    site.seasons.add(name)


def _read_category(site, name, included, most, amount):
    category = Category(parse_name(name), parse_integer(included), parse_integer(most),
                        parse_amount(amount))
    _require(category.most >= category.included and name not in site.categories)
    site.categories[name] = category


def _read_price(site, category, season, amount):
    _require(category in site.categories and season in site.seasons)
    prices = site.categories[category].prices
    _require(season not in prices)
    prices[season] = parse_amount(amount)


def _read_pitch(site, category, *words):
    _require(category in site.categories)
    category = site.categories[category]
    for word in words:
        match = re.fullmatch(rf"([A-Z])({INTEGER})(?:-([A-Z])({INTEGER}))?", word)
        _require(match)
        letter, first = match[1], int(match[2])
        last = int(match[4]) if match[3] else first
        _require(match[3] in (None, letter) and first <= last)
        for number in range(first, last + 1):
            pitch = f"{letter}{number}"
            _require(pitch not in site.pitches)
            site.pitches[pitch] = category
            category.pitches.append(pitch)


def _read_extra(site, name, amount, unit):
    _require(name not in site.extras and unit in UNITS)
    site.extras[name] = Extra(parse_name(name), parse_amount(amount), unit)


def _read_discount(site, name, percent, when, *condition):
    _require(when == "when" and name not in site.discounts)
    known = {"category": site.categories, "season": site.seasons, "extra": site.extras}
    site.discounts[name] = Discount(parse_name(name), parse_percent(percent),
                                    parse_condition(condition, known))


def _read_tax(site, amount):
    _require(site.tax is None)
    site.tax = parse_amount(amount)


def _read_cancel(site, days, percent):
    days = parse_integer(days)
    _require(days not in site.cancel_percents)
    site.cancel_percents[days] = parse_percent(percent)


_STATEMENTS = {"season": _read_season, "category": _read_category, "price": _read_price,
               "pitch": _read_pitch, "extra": _read_extra, "discount": _read_discount,
               "tax": _read_tax, "cancel": _read_cancel}

# keyword -> least and greatest number of words after it
_ARGUMENT_COUNTS = {"season": (3, 3), "category": (4, 4), "price": (3, 3), "pitch": (2, None),
                    "extra": (3, 3), "discount": (4, None), "tax": (1, 1), "cancel": (2, 2)}
