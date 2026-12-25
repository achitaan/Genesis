"""What a stay costs."""

from dataclasses import dataclass

from site_description import Category
from words import format_amount, format_date, percentage_of


@dataclass
class Stay:
    category: Category
    arrival: int
    departure: int
    guests: int
    extras: list            # pairs of Extra and count, in the order given
    first_season: str

    @property
    def nights(self):
        return self.departure - self.arrival


@dataclass
class Item:
    text: str
    cents: int
    deducted: bool = False


@dataclass
class Price:
    items: list
    total: int


def amount_line(text, cents, sign=""):
    return f"  {text:<28}{sign + format_amount(cents):>10}"


def pitch_income(site, category, first, last):
    """The price of a pitch for the nights from first to last (included)."""
    return sum(category.prices[site.season_of(night)] for night in range(first, last + 1))


def price_of(site, stay):
    items = []

    nights_by_season = {}
    for night in range(stay.arrival, stay.departure):
        season = site.season_of(night)
        nights_by_season[season] = nights_by_season.get(season, 0) + 1

    def add(text, count, amount):
        items.append(Item(f"{text} {count} x {format_amount(amount)}", count * amount))

    for season, nights in nights_by_season.items():
        add(season, nights, stay.category.prices[season])
    guests_above = stay.guests - stay.category.included_guests
    if guests_above > 0:
        add("extra guests", guests_above * stay.nights, stay.category.guest_price)
    discountable = sum(item.cents for item in items)

    for extra, count in stay.extras:
        add(extra.name, count * _unit_factor(extra.unit, stay), extra.price)

    holding = [discount for discount in site.discounts.values() if discount.condition(stay)]
    if holding:
        best = max(holding, key=lambda discount: discount.percent)
        items.append(Item(f"discount {best.name} {best.percent}%",
                          percentage_of(discountable, best.percent), deducted=True))
    if site.tax is not None:
        add("tax", stay.guests * stay.nights, site.tax)
    return Price(items, sum(-item.cents if item.deducted else item.cents for item in items))


def _unit_factor(unit, stay):
    return {
        "stay": 1,
        "night": stay.nights,
        "guest": stay.guests,
        "guest-night": stay.guests * stay.nights,
    }[unit]


def quote_lines(stay, price):
    lines = [f"{format_date(stay.arrival)} to {format_date(stay.departure)}, "
             f"nights: {stay.nights}, {stay.category.name}, guests: {stay.guests}"]
    lines += [amount_line(item.text, item.cents, "-" if item.deducted else "")
              for item in price.items]
    lines.append(amount_line("total", price.total))
    return lines
