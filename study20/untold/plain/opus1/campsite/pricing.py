"""The price of a stay."""

from collections import namedtuple

from conditions import StayFacts
from errors import Refused
from words import format_date, format_money, percent_of

# arrival and departure are day numbers, extras a list of (name, count).
Stay = namedtuple("Stay", "arrival departure guests extras")

# minus: the amount is a deduction, shown with "-" even if it is 0.
Line = namedtuple("Line", "text cents minus", defaults=[False])


def check_stay(site, category, stay):
    """Refuses a stay that cannot be booked, whatever the category's pitches."""
    for name, _ in stay.extras:
        if name not in site.extras:
            raise Refused("unknown extra " + name)
    if stay.departure <= stay.arrival:
        raise Refused("departure must be after arrival")
    for night in range(stay.arrival, stay.departure):
        if site.price_of(category, night) is None:
            raise Refused("not bookable on " + format_date(night))
    most = site.categories[category].most
    if stay.guests > most:
        raise Refused("at most %d guests" % most)


def price_lines(site, category, stay):
    """The parts of the price of a stay that has passed check_stay."""
    nights = stay.departure - stay.arrival
    lines = _season_lines(site, category, stay)
    base = site.categories[category]
    if stay.guests > base.included:
        lines.append(_times("extra guests", (stay.guests - base.included) * nights,
                            base.extra_guest))
    accommodation = sum(line.cents for line in lines)

    for name, count in stay.extras:
        extra = site.extras[name]
        factor = {"stay": 1, "night": nights, "guest": stay.guests,
                  "guest-night": stay.guests * nights}[extra.unit]
        lines.append(_times(name, count * factor, extra.amount))
    discount = _best_discount(site, category, stay)
    if discount:
        lines.append(Line("discount %s %d%%" % (discount.name, discount.percent),
                          -percent_of(accommodation, discount.percent), minus=True))
    if site.tax is not None:
        lines.append(_times("tax", stay.guests * nights, site.tax))
    return lines


def total_price(site, category, stay):
    return sum(line.cents for line in price_lines(site, category, stay))


def quote_text(site, category, stay):
    """The output of the command quote, as a list of lines."""
    lines = price_lines(site, category, stay)
    lines.append(Line("total", sum(line.cents for line in lines)))
    heading = "%s to %s, nights: %d, %s, guests: %d" % (
        format_date(stay.arrival), format_date(stay.departure),
        stay.departure - stay.arrival, category, stay.guests)
    return [heading] + [amount_line(*line) for line in lines]


def amount_line(text, cents, minus=False):
    amount = "-" + format_money(-cents) if minus else format_money(cents)
    return "  %-28s%10s" % (text, amount)


def _times(text, number, cents):
    return Line("%s %d x %s" % (text, number, format_money(cents)), number * cents)


def _season_lines(site, category, stay):
    nights_in = {}
    for night in range(stay.arrival, stay.departure):
        season = site.season_of(night)
        nights_in[season] = nights_in.get(season, 0) + 1
    return [_times(season, nights, site.prices[category, season])
            for season, nights in nights_in.items()]


def _best_discount(site, category, stay):
    facts = StayFacts(stay.departure - stay.arrival, stay.guests, category,
                      site.season_of(stay.arrival), {name for name, _ in stay.extras})
    holding = [d for d in site.discounts.values() if d.condition(facts)]
    return max(holding, key=lambda d: d.percent, default=None)
