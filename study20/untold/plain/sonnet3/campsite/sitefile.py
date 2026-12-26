"""Reading site.txt: seasons, pitches and prices."""
import collections
import re

import condition
import forms
from errors import SiteError

Category = collections.namedtuple("Category", "name included maximum surcharge")
Extra = collections.namedtuple("Extra", "name amount unit")
Discount = collections.namedtuple("Discount", "name percent holds")
RANGE = re.compile(r"([A-Z])([1-9][0-9]*)-\1([1-9][0-9]*)\Z")
UNITS = ("stay", "night", "guest", "guest-night")


def require(truth):
    if not truth:
        raise ValueError("faulty line")


class Site:
    def __init__(self):
        self.periods = []       # (first night, last night, season)
        self.season_names = set()
        self.categories = {}    # in the order of the file
        self.prices = {}        # (category, season) -> cents
        self.pitches = {}       # pitch -> category, in the order of the file
        self.extras = {}
        self.discounts = []
        self.tax = None
        self.cancel_fees = {}   # days before arrival -> percent

    def season_of(self, night):
        for first, last, name in self.periods:
            if first <= night <= last:
                return name
        return None

    def add_line(self, line):
        words = line.split()
        keyword, args = words[0], words[1:]
        handler = getattr(self, "_read_" + keyword, None)
        require(handler is not None)
        if keyword == "discount":
            # the condition may be written without blanks
            parts = line.split(None, 3)
            require(len(parts) == 4)
            args = parts[1:3] + condition.tokens(parts[3])
        handler(args)

    def _read_season(self, args):
        name, first, last = args
        forms.check(forms.NAME, name)
        first, last = forms.date(first), forms.date(last)
        require(first <= last)
        require(all(last < a or first > b for a, b, _ in self.periods))
        self.periods.append((first, last, name))
        self.season_names.add(name)

    def _read_category(self, args):
        name, included, maximum, amount = args
        forms.check(forms.NAME, name)
        require(name not in self.categories)
        category = Category(name, forms.integer(included), forms.integer(maximum),
                            forms.cents(amount))
        require(category.maximum >= category.included)
        self.categories[name] = category

    def _read_price(self, args):
        category, season, amount = args
        require(category in self.categories and season in self.season_names)
        require((category, season) not in self.prices)
        self.prices[category, season] = forms.cents(amount)

    def _read_pitch(self, args):
        require(len(args) >= 2 and args[0] in self.categories)
        for word in args[1:]:
            match = RANGE.match(word)
            if match:
                letter, low, high = match.group(1), int(match.group(2)), int(match.group(3))
                require(low <= high and high - low < 100000)
                names = ["%s%d" % (letter, n) for n in range(low, high + 1)]
            else:
                names = [forms.check(forms.PITCH, word)]
            for name in names:
                require(name not in self.pitches)
                self.pitches[name] = args[0]

    def _read_extra(self, args):
        name, amount, unit = args
        forms.check(forms.NAME, name)
        require(name not in self.extras and unit in UNITS)
        self.extras[name] = Extra(name, forms.cents(amount), unit)

    def _read_discount(self, args):
        name, percent, when = args[0], args[1], args[2]
        forms.check(forms.NAME, name)
        require(all(d.name != name for d in self.discounts))
        require(when == "when")
        self.discounts.append(Discount(name, forms.percent(percent),
                                       condition.parse(args[3:], self)))

    def _read_tax(self, args):
        amount, = args
        require(self.tax is None)
        self.tax = forms.cents(amount)

    def _read_cancel(self, args):
        days, percent = args
        days = forms.integer(days)
        require(days not in self.cancel_fees)
        self.cancel_fees[days] = forms.percent(percent)


def load(path="site.txt"):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            text = handle.read()
    except OSError:
        raise SiteError("site.txt: missing")
    site = Site()
    for number, line in enumerate(text.split("\n"), 1):
        line = line.split("#", 1)[0]
        if not line.split():
            continue
        try:
            site.add_line(line)
        except (ValueError, TypeError, IndexError, RecursionError):
            raise SiteError("site.txt: line %d: not understood" % number)
    return site
