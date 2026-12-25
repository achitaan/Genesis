"""Reading site.txt."""
import datetime
import re
from dataclasses import dataclass, field

import conditions
import forms

DAY = datetime.timedelta(days=1)
UNITS = ("stay", "night", "guest", "guest-night")


class SiteError(Exception):
    """The message is the whole line to print."""


@dataclass
class Category:
    name: str
    included: int
    maximum: int
    surcharge: int
    prices: dict = field(default_factory=dict)  # season -> cents
    pitches: list = field(default_factory=list)


@dataclass
class Discount:
    name: str
    percent: int
    holds: object


class Site:
    def __init__(self):
        self.periods = []  # (first ordinal, last ordinal, season)
        self.seasons = set()
        self.categories = {}
        self.pitches = {}  # pitch -> category name, in the order of the file
        self.extras = {}  # name -> (cents, unit)
        self.discounts = {}
        self.tax = None
        self.cancel = {}  # days -> percent

    def season_of(self, day):
        number = day.toordinal()
        for first, last, season in self.periods:
            if first <= number <= last:
                return season
        return None


def require(condition):
    if not condition:
        raise forms.BadWord("rule broken")


def season_line(site, words):
    require(len(words) == 3)
    season = forms.name(words[0])
    first, last = (forms.date(w).toordinal() for w in words[1:])
    require(first <= last)
    require(all(last < a or first > b for a, b, _ in site.periods))
    site.periods.append((first, last, season))
    site.seasons.add(season)


def category_line(site, words):
    require(len(words) == 4)
    name = forms.name(words[0])
    included, maximum = forms.integer(words[1]), forms.integer(words[2])
    require(maximum >= included and name not in site.categories)
    site.categories[name] = Category(name, included, maximum, forms.amount(words[3]))


def price_line(site, words):
    require(len(words) == 3)
    category, season, value = words
    require(category in site.categories and season in site.seasons)
    require(season not in site.categories[category].prices)
    site.categories[category].prices[season] = forms.amount(value)


def pitch_line(site, words):
    require(len(words) >= 2 and words[0] in site.categories)
    category = site.categories[words[0]]
    for word in words[1:]:
        match = forms.matched(r"([A-Z])([1-9][0-9]*)(?:-([A-Z])([1-9][0-9]*))?", word)
        letter, first, other, last = match.groups()
        if other is None:
            other, last = letter, first
        require(letter == other and int(first) <= int(last))
        # a bound, so that a mistyped range cannot use up the memory
        require(int(last) - int(first) < 100000)
        for number in range(int(first), int(last) + 1):
            pitch = "%s%d" % (letter, number)
            require(pitch not in site.pitches)
            site.pitches[pitch] = category.name
            category.pitches.append(pitch)


def extra_line(site, words):
    require(len(words) == 3)
    name = forms.name(words[0])
    require(name not in site.extras and words[2] in UNITS)
    site.extras[name] = (forms.amount(words[1]), words[2])


def tax_line(site, words):
    require(len(words) == 1 and site.tax is None)
    site.tax = forms.amount(words[0])


def cancel_line(site, words):
    require(len(words) == 2)
    days = forms.integer(words[0])
    require(days not in site.cancel)
    site.cancel[days] = forms.percent(words[1])


def discount_line(site, text):
    tokens = re.findall(r"[()]|<=|>=|[<>=]|[^ \t()<>=]+", text)[1:]
    require(len(tokens) >= 3 and tokens[2] == "when")
    name = forms.name(tokens[0])
    require(name not in site.discounts)
    defined = {"category": site.categories, "season": site.seasons, "extra": site.extras}
    holds = conditions.parse(tokens[3:], defined)
    site.discounts[name] = Discount(name, forms.percent(tokens[1]), holds)


STATEMENTS = {"season": season_line, "category": category_line, "price": price_line,
              "pitch": pitch_line, "extra": extra_line, "tax": tax_line,
              "cancel": cancel_line}


def load(path="site.txt"):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            text = handle.read()
    except OSError:
        raise SiteError("site.txt: missing")
    site = Site()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.split("#", 1)[0].strip(" \t")
        if not line:
            continue
        words = re.split(r"[ \t]+", line)
        try:
            if re.match(r"discount(?![^ \t])", line):
                discount_line(site, line)
            else:
                require(words[0] in STATEMENTS)
                STATEMENTS[words[0]](site, words[1:])
        except (forms.BadWord, RecursionError, ValueError):
            raise SiteError("site.txt: line %d: not understood" % number)
    return site
