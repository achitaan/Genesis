"""Reading site.txt: seasons, pitches and prices."""
from dataclasses import dataclass, field

import conditions
import words
from errors import BadWord, SiteError

UNITS = ("stay", "night", "guest", "guest-night")


@dataclass
class Category:
    included: int
    maximum: int
    surcharge: int
    pitches: list = field(default_factory=list)


@dataclass
class Discount:
    name: str
    percent: int
    applies: object


@dataclass
class Site:
    periods: list = field(default_factory=list)  # (first ordinal, last ordinal, season)
    categories: dict = field(default_factory=dict)
    prices: dict = field(default_factory=dict)  # (category, season) -> cents
    pitches: dict = field(default_factory=dict)  # pitch -> category, in file order
    extras: dict = field(default_factory=dict)  # name -> (cents, unit)
    discounts: list = field(default_factory=list)
    tax: int = None
    cancel_fees: dict = field(default_factory=dict)  # days -> percent

    def season_of(self, night):
        ordinal = night.toordinal()
        for first, last, season in self.periods:
            if first <= ordinal <= last:
                return season
        return None

    def season_names(self):
        return {season for _, _, season in self.periods}


def _require(condition):
    if not condition:
        raise BadWord()


def _season(site, args):
    _require(len(args) == 3)
    season = words.name(args[0])
    first = words.date(args[1]).toordinal()
    last = words.date(args[2]).toordinal()
    _require(first <= last)
    _require(all(last < a or first > b for a, b, _ in site.periods))
    site.periods.append((first, last, season))


def _category(site, args):
    _require(len(args) == 4)
    category = words.name(args[0])
    included, maximum = words.integer(args[1]), words.integer(args[2])
    _require(maximum >= included and category not in site.categories)
    site.categories[category] = Category(included, maximum, words.amount(args[3]))


def _price(site, args):
    _require(len(args) == 3)
    category, season = args[0], args[1]
    _require(category in site.categories and season in site.season_names())
    _require((category, season) not in site.prices)
    site.prices[category, season] = words.amount(args[2])


def _pitch(site, args):
    _require(len(args) >= 2 and args[0] in site.categories)
    for word in args[1:]:
        first, dash, second = word.partition("-")
        words.pitch(first)
        last = words.pitch(second) if dash else first
        low, high = int(first[1:]), int(last[1:])
        _require(last[0] == first[0] and low <= high and high - low < 100000)
        for number in range(low, high + 1):
            pitch = "%s%d" % (first[0], number)
            _require(pitch not in site.pitches)
            site.pitches[pitch] = args[0]
            site.categories[args[0]].pitches.append(pitch)


def _extra(site, args):
    _require(len(args) == 3 and args[2] in UNITS)
    extra = words.name(args[0])
    _require(extra not in site.extras)
    site.extras[extra] = (words.amount(args[1]), args[2])


def _discount(site, args, condition):
    discount = words.name(args[0])
    _require(all(d.name != discount for d in site.discounts))
    known = {"category": site.categories, "season": site.season_names(), "extra": site.extras}
    site.discounts.append(
        Discount(discount, words.percent(args[1]), conditions.parse(condition, known)))


def _tax(site, args):
    _require(len(args) == 1 and site.tax is None)
    site.tax = words.amount(args[0])


def _cancel(site, args):
    _require(len(args) == 2)
    days = words.integer(args[0])
    _require(days not in site.cancel_fees)
    site.cancel_fees[days] = words.percent(args[1])


STATEMENTS = {"season": _season, "category": _category, "price": _price, "pitch": _pitch,
              "extra": _extra, "tax": _tax, "cancel": _cancel}


def _statement(site, line):
    parts = line.split()
    if parts[0] == "discount":
        pieces = line.split(None, 3)
        _require(len(pieces) == 4)
        _discount(site, pieces[1:3], pieces[3])
    else:
        _require(parts[0] in STATEMENTS)
        STATEMENTS[parts[0]](site, parts[1:])


def load_site(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise SiteError("site.txt: missing")
    site = Site()
    for number, line in enumerate(lines, 1):
        line = line.split("#")[0]
        if not line.split():
            continue
        try:
            _statement(site, line)
        except (ValueError, OverflowError):
            raise SiteError("site.txt: line %d: not understood" % number)
    return site
