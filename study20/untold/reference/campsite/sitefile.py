"""Reader for site.txt."""

from conditions import parse_condition
from model import Category, Discount, Extra, Season, Site
from words import (WordError, parse_amount, parse_date, parse_integer, parse_name,
                   parse_percent, parse_pitch)

UNITS = ("stay", "night", "guest", "guest-night")


class SiteError(Exception):
    pass


def read_site(path):
    try:
        with open(path, encoding="ascii") as file:
            lines = file.read().split("\n")
    except FileNotFoundError:
        raise SiteError(f"{path}: missing") from None
    site = Site()
    for number, line in enumerate(lines, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            if words[0] not in STATEMENTS:
                raise WordError(words[0])
            STATEMENTS[words[0]](site, *words[1:])
        except (WordError, TypeError):  # TypeError: wrong number of words
            raise SiteError(f"{path}: line {number}: not understood") from None
    return site


def _known(table, word):
    if word not in table:
        raise WordError(word)
    return table[word]


def _set_once(table, key, value):
    if key in table:
        raise WordError(key)
    table[key] = value


def read_season(site, name, first, last):
    name, first, last = parse_name(name), parse_date(first), parse_date(last)
    periods = [period for season in site.seasons.values() for period in season.periods]
    if last < first or any(first <= b and a <= last for a, b in periods):
        raise WordError(name)
    site.seasons.setdefault(name, Season(name)).periods.append((first, last))


def read_category(site, name, included, most, guest_price):
    category = Category(parse_name(name), parse_integer(included), parse_integer(most),
                        parse_amount(guest_price))
    if category.most < category.included:
        raise WordError(most)
    _set_once(site.categories, name, category)


def read_price(site, category, season, amount):
    prices = _known(site.categories, category).prices
    _set_once(prices, _known(site.seasons, season).name, parse_amount(amount))


def read_pitches(site, category, first, *more):
    category = _known(site.categories, category)
    for word in (first, *more):
        begin, dash, end = word.partition("-")
        begin, end = parse_pitch(begin), parse_pitch(end if dash else begin)
        low, high = int(begin[1:]), int(end[1:])
        if begin[0] != end[0] or high < low:
            raise WordError(word)
        for number in range(low, high + 1):
            pitch = f"{begin[0]}{number}"
            _set_once(site.pitches, pitch, category)
            category.pitches.append(pitch)


def read_extra(site, name, amount, unit):
    if unit not in UNITS:
        raise WordError(unit)
    _set_once(site.extras, parse_name(name), Extra(name, parse_amount(amount), unit))


def read_discount(site, name, percent, when, *condition):
    if when != "when":
        raise WordError(when)
    applies = parse_condition(" ".join(condition), site)
    discount = Discount(parse_name(name), parse_percent(percent), applies)
    _set_once(site.discounts, name, discount)


def read_tax(site, amount):
    if site.tax is not None:
        raise WordError(amount)
    site.tax = parse_amount(amount)


def read_cancel(site, days, percent):
    _set_once(site.cancel_rules, parse_integer(days), parse_percent(percent))


STATEMENTS = {"season": read_season, "category": read_category, "price": read_price,
              "pitch": read_pitches, "extra": read_extra, "discount": read_discount,
              "tax": read_tax, "cancel": read_cancel}
