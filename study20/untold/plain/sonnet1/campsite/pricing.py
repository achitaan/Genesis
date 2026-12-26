"""The price of a stay."""
import re
from dataclasses import dataclass

import forms
from site_file import DAY


class Refused(Exception):
    """A command that fails; the message is the TEXT of the refusal."""


@dataclass
class Stay:
    category: str
    start: object
    end: object
    guests: int
    extras: list  # (name, count)

    @property
    def nights(self):
        return (self.end - self.start).days

    def dates(self):
        day = self.start
        while day < self.end:
            yield day
            day += DAY


@dataclass
class Quote:
    lines: list  # (text, cents), without the total
    total: int


def check(site, stay):
    """The checks of quote, in their order."""
    category = site.categories.get(stay.category)
    if category is None:
        raise Refused("unknown category %s" % stay.category)
    for name, _ in stay.extras:
        if name not in site.extras:
            raise Refused("unknown extra %s" % name)
    if stay.end <= stay.start:
        raise Refused("departure must be after arrival")
    for day in stay.dates():
        if site.season_of(day) not in category.prices:
            raise Refused("not bookable on %s" % day.isoformat())
    if stay.guests > category.maximum:
        raise Refused("at most %d guests" % category.maximum)


def price(site, stay):
    """The quote of a stay that passed check()."""
    category = site.categories[stay.category]
    nights = {}  # season -> nights, in order of first appearance
    for day in stay.dates():
        season = site.season_of(day)
        nights[season] = nights.get(season, 0) + 1
    stay.season = next(iter(nights))

    lines = []

    def item(text, count, each):
        lines.append(("%s %d x %s" % (text, count, forms.money(each)), count * each))
        return count * each

    base = sum(item(season, count, category.prices[season]) for season, count in nights.items())
    above = stay.guests - category.included
    if above > 0:
        base += item("extra guests", above * stay.nights, category.surcharge)
    for name, count in stay.extras:
        each, unit = site.extras[name]
        factor = {"stay": 1, "night": stay.nights, "guest": stay.guests,
                  "guest-night": stay.guests * stay.nights}[unit]
        item(name, count * factor, each)
    holding = [d for d in site.discounts.values() if d.holds(stay)]
    if holding:
        best = max(holding, key=lambda d: d.percent)  # max keeps the first of equals
        off = forms.share(base, best.percent)
        lines.append(("discount %s %d%%" % (best.name, best.percent), -off))
    if site.tax is not None:
        item("tax", stay.guests * stay.nights, site.tax)
    return Quote(lines, sum(cents for _, cents in lines))


def amount_line(text, cents):
    sign = ""
    value = forms.money(cents)
    if cents == 0 and re.fullmatch(r"discount [a-z0-9-]+ [0-9]+%", text):
        sign = "-"
    return "  " + text.ljust(28) + (sign + value).rjust(10)


def quote_text(stay, quote):
    head = "%s to %s, nights: %d, %s, guests: %d" % (
        stay.start.isoformat(), stay.end.isoformat(), stay.nights, stay.category, stay.guests)
    return ([head] + [amount_line(text, cents) for text, cents in quote.lines]
            + [amount_line("total", quote.total)])
