"""The price of a stay."""
from collections import namedtuple

from conditions import Facts
from errors import Refused
from words import format_date, format_money, percent_of

# first is the first night, end the day of departure; extras are (name, count)
Stay = namedtuple("Stay", "category first end guests extras")
# lines are (text, amount as printed)
Quote = namedtuple("Quote", "heading lines total")


def check_stay(site, stay):
    """Raise Refused if the stay is not possible; its category must exist."""
    for name, _ in stay.extras:
        if name not in site.extras:
            raise Refused("unknown extra " + name)
    if stay.end <= stay.first:
        raise Refused("departure must be after arrival")
    category = site.categories[stay.category]
    for night in range(stay.first, stay.end):
        if site.season_of(night) not in category.prices:
            raise Refused("not bookable on " + format_date(night))
    if stay.guests > category.most:
        raise Refused("at most %d guests" % category.most)


def quote_stay(site, stay):
    """The Quote for a stay that has been checked."""
    category = site.categories[stay.category]
    nights = stay.end - stay.first
    lines = []

    def add(name, count, price):
        lines.append(("%s %d x %s" % (name, count, format_money(price)),
                      format_money(count * price)))
        return count * price

    base = 0
    for season, count in _nights_by_season(site, stay).items():
        base += add(season, count, category.prices[season])
    if stay.guests > category.included:
        base += add("extra guests", (stay.guests - category.included) * nights,
                    category.guest_price)
    total = base
    for name, count in stay.extras:
        extra = site.extras[name]
        total += add(name, count * _unit_factor(extra.unit, nights, stay.guests), extra.price)
    discount = _best_discount(site, stay)
    if discount:
        reduction = percent_of(base, discount.percent)
        total -= reduction
        lines.append(("discount %s %d%%" % (discount.name, discount.percent),
                      "-" + format_money(reduction)))
    if site.tax is not None:
        total += add("tax", stay.guests * nights, site.tax)
    lines.append(("total", format_money(total)))
    heading = "%s to %s, nights: %d, %s, guests: %d" % (
        format_date(stay.first), format_date(stay.end), nights, stay.category, stay.guests)
    return Quote(heading, lines, total)


def format_quote(quote):
    return [quote.heading] + [format_line(text, amount) for text, amount in quote.lines]


def format_line(text, amount):
    return "  " + text.ljust(28) + amount.rjust(10)


def _nights_by_season(site, stay):
    counts = {}
    for night in range(stay.first, stay.end):
        season = site.season_of(night)
        counts[season] = counts.get(season, 0) + 1
    return counts


def _unit_factor(unit, nights, guests):
    return {"stay": 1, "night": nights, "guest": guests,
            "guest-night": guests * nights}[unit]


def _best_discount(site, stay):
    facts = Facts(stay.end - stay.first, stay.guests, stay.category,
                  site.season_of(stay.first), {name for name, _ in stay.extras})
    valid = [d for d in site.discounts.values() if d.condition(facts)]
    return max(valid, key=lambda d: d.percent, default=None)  # the first if equal
