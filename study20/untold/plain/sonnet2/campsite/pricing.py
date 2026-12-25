"""The price of a stay."""
import datetime
from dataclasses import dataclass

import words
from errors import Refused


def amount_line(text, cents_text):
    return "  %s%s" % (text.ljust(28), cents_text.rjust(10))


@dataclass
class Stay:
    category: str
    start: datetime.date
    end: datetime.date
    guests: int
    extras: list  # (name, count)
    season: str = None
    nights: int = 0

    @property
    def extra_names(self):
        return {name for name, _ in self.extras}


@dataclass
class Price:
    lines: list
    total: int


def check_extras(site, extras):
    for name, _ in extras:
        if name not in site.extras:
            raise Refused("unknown extra %s" % name)


def nights_by_season(site, stay):
    """Season -> number of nights, in order of first night; refuses unbookable stays."""
    if stay.end <= stay.start:
        raise Refused("departure must be after arrival")
    seasons = {}
    for ordinal in range(stay.start.toordinal(), stay.end.toordinal()):
        night = datetime.date.fromordinal(ordinal)
        season = site.season_of(night)
        if season is None or (stay.category, season) not in site.prices:
            raise Refused("not bookable on %s" % night.isoformat())
        seasons[season] = seasons.get(season, 0) + 1
    return seasons


def price_stay(site, stay):
    check_extras(site, stay.extras)
    seasons = nights_by_season(site, stay)
    category = site.categories[stay.category]
    if stay.guests > category.maximum:
        raise Refused("at most %d guests" % category.maximum)
    stay.nights = sum(seasons.values())
    stay.season = next(iter(seasons))

    lines = ["%s to %s, nights: %d, %s, guests: %d" % (
        stay.start.isoformat(), stay.end.isoformat(), stay.nights, stay.category, stay.guests)]

    def item(text, count, each):
        lines.append(amount_line("%s %d x %s" % (text, count, words.money(each)),
                                 words.money(count * each)))
        return count * each

    lodging = 0
    for season, nights in seasons.items():
        lodging += item(season, nights, site.prices[stay.category, season])
    above = stay.guests - category.included
    if above > 0:
        lodging += item("extra guests", above * stay.nights, category.surcharge)
    total = lodging
    for name, count in stay.extras:
        each, unit = site.extras[name]
        if unit in ("night", "guest-night"):
            count *= stay.nights
        if unit in ("guest", "guest-night"):
            count *= stay.guests
        total += item(name, count, each)
    holding = [d for d in site.discounts if d.applies(stay)]
    if holding:
        best = max(holding, key=lambda d: d.percent)  # the first of equals
        reduction = words.part_of(lodging, best.percent)
        total -= reduction
        lines.append(amount_line("discount %s %d%%" % (best.name, best.percent),
                                 "-" + words.money(reduction)))
    if site.tax is not None:
        total += item("tax", stay.guests * stay.nights, site.tax)
    lines.append(amount_line("total", words.money(total)))
    return Price(lines, total)
