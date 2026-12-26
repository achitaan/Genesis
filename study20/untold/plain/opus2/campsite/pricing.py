"""What a stay costs and how the price is printed."""
from dataclasses import dataclass

from errors import Refused
from words import format_amount, format_day, percent_of


@dataclass
class Stay:
    category: object            # sitefile.Category
    arrival: int                # days, see words.py
    departure: int
    guests: int
    extras: list                # (name, count)
    first_season: str = None    # set by price_stay

    @property
    def nights(self):
        return self.departure - self.arrival


@dataclass
class Price:
    lines: list                 # as printed, without the total
    total: int


def amount_line(text, amount, sign=""):
    return f"  {text:<28}{sign + format_amount(amount):>10}"


def quote_lines(stay, price):
    """The output of quote."""
    heading = (f"{format_day(stay.arrival)} to {format_day(stay.departure)}, "
               f"nights: {stay.nights}, {stay.category.name}, guests: {stay.guests}")
    return [heading] + price.lines + [amount_line("total", price.total)]


def check_stay(site, stay):
    """Raises Refused if a stay in an existing category cannot be booked at all."""
    for name, _ in stay.extras:
        if name not in site.extras:
            raise Refused(f"unknown extra {name}")
    if stay.departure <= stay.arrival:
        raise Refused("departure must be after arrival")
    for night in range(stay.arrival, stay.departure):
        if site.season_of(night) not in stay.category.prices:
            raise Refused(f"not bookable on {format_day(night)}")
    if stay.guests > stay.category.most:
        raise Refused(f"at most {stay.category.most} guests")


def price_stay(site, stay):
    """The Price of a stay that has passed check_stay."""
    category, nights, guests = stay.category, stay.nights, stay.guests
    lines = []

    def add(text, number, amount):
        lines.append(amount_line(f"{text} {number} x {format_amount(amount)}", number * amount))
        return number * amount

    season_nights = {}
    for night in range(stay.arrival, stay.departure):
        season = site.season_of(night)
        season_nights[season] = season_nights.get(season, 0) + 1
    stay.first_season = next(iter(season_nights))

    lodging = sum(add(season, number, category.prices[season])
                  for season, number in season_nights.items())
    if guests > category.included:
        lodging += add("extra guests", (guests - category.included) * nights,
                       category.guest_amount)
    total = lodging
    factors = {"stay": 1, "night": nights, "guest": guests, "guest-night": guests * nights}
    for name, count in stay.extras:
        extra = site.extras[name]
        total += add(name, count * factors[extra.unit], extra.amount)
    discount = _best_discount(site, stay)
    if discount:
        reduction = percent_of(lodging, discount.percent)
        lines.append(amount_line(f"discount {discount.name} {discount.percent}%", reduction, "-"))
        total -= reduction
    if site.tax is not None:
        total += add("tax", guests * nights, site.tax)
    return Price(lines, total)


def _best_discount(site, stay):
    holding = [discount for discount in site.discounts.values() if discount.condition(stay)]
    # max returns the first of equal ones
    return max(holding, key=lambda discount: discount.percent, default=None)
