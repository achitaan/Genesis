"""The description of the campsite in site.txt."""
import re
from dataclasses import dataclass, field

import conditions
import forms
from errors import SiteError

UNITS = ('stay', 'night', 'guest', 'guest-night')


class Faulty(Exception):
    pass


@dataclass
class Category:
    name: str
    included: int
    maximum: int
    extra_guest: int
    prices: dict = field(default_factory=dict)  # season -> cents


@dataclass
class Extra:
    price: int
    unit: str


@dataclass
class Discount:
    name: str
    percent: int
    holds: object  # function of a stay


@dataclass
class Site:
    periods: list = field(default_factory=list)  # (first, last, season)
    categories: dict = field(default_factory=dict)  # in file order
    pitches: dict = field(default_factory=dict)  # pitch -> category name
    extras: dict = field(default_factory=dict)
    discounts: dict = field(default_factory=dict)  # in file order
    tax: int = None
    cancel: dict = field(default_factory=dict)  # days -> percent

    def season_of(self, day):
        for first, last, name in self.periods:
            if first <= day <= last:
                return name
        return None

    def season_names(self):
        return {name for _, _, name in self.periods}


def need(condition):
    if not condition:
        raise Faulty()


def value(result):
    need(result is not None)
    return result


def add_season(site, args):
    need(len(args) == 3 and forms.is_name(args[0]))
    first, last = value(forms.date(args[1])), value(forms.date(args[2]))
    need(last >= first)
    need(all(last < a or first > b for a, b, _ in site.periods))
    site.periods.append((first, last, args[0]))


def add_category(site, args):
    need(len(args) == 4 and forms.is_name(args[0]))
    need(args[0] not in site.categories)
    included, maximum = value(forms.integer(args[1])), value(forms.integer(args[2]))
    need(maximum >= included)
    site.categories[args[0]] = Category(args[0], included, maximum,
                                        value(forms.amount(args[3])))


def add_price(site, args):
    need(len(args) == 3 and args[0] in site.categories and args[1] in site.season_names())
    prices = site.categories[args[0]].prices
    need(args[1] not in prices)
    prices[args[1]] = value(forms.amount(args[2]))


def add_pitches(site, args):
    need(len(args) >= 2 and args[0] in site.categories)
    for word in args[1:]:
        ends = word.split('-')
        need(len(ends) <= 2 and all(forms.is_pitch(end) for end in ends))
        letter = ends[0][0]
        low, high = int(ends[0][1:]), int(ends[-1][1:])
        need(ends[-1][0] == letter and high >= low and high - low < 100000)
        for number in range(low, high + 1):
            pitch = '%s%d' % (letter, number)
            need(pitch not in site.pitches)
            site.pitches[pitch] = args[0]


def add_extra(site, args):
    need(len(args) == 3 and forms.is_name(args[0]) and args[2] in UNITS)
    need(args[0] not in site.extras)
    site.extras[args[0]] = Extra(value(forms.amount(args[1])), args[2])


def add_discount(site, args):
    need(len(args) >= 3 and forms.is_name(args[0]) and args[0] not in site.discounts)
    percent = value(forms.percent(args[1]))
    words = conditions.tokens(' '.join(args[2:]))
    need(words[:1] == ['when'])
    defined = {'category': site.categories, 'season': site.season_names(),
               'extra': site.extras}
    try:
        holds = conditions.parse(words[1:], defined)
    except (conditions.Faulty, RecursionError):
        raise Faulty()
    site.discounts[args[0]] = Discount(args[0], percent, holds)


def add_tax(site, args):
    need(len(args) == 1 and site.tax is None)
    site.tax = value(forms.amount(args[0]))


def add_cancel(site, args):
    need(len(args) == 2)
    days = value(forms.integer(args[0]))
    need(days not in site.cancel)
    site.cancel[days] = value(forms.percent(args[1]))


STATEMENTS = {
    'season': add_season, 'category': add_category, 'price': add_price,
    'pitch': add_pitches, 'extra': add_extra, 'discount': add_discount,
    'tax': add_tax, 'cancel': add_cancel,
}


def load(path='site.txt'):
    try:
        with open(path, 'rb') as file:
            text = file.read().decode('utf-8', 'replace')
    except OSError:
        raise SiteError('site.txt: missing')
    site = Site()
    for number, line in enumerate(text.split('\n'), 1):
        words = [w for w in re.split(forms.BLANKS, line.split('#')[0]) if w]
        if not words:
            continue
        try:
            need(words[0] in STATEMENTS)
            STATEMENTS[words[0]](site, words[1:])
        except (Faulty, ValueError):
            raise SiteError('site.txt: line %d: not understood' % number)
    return site
