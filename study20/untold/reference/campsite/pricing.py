"""The price of a stay, as a list of items."""

from collections import Counter
from dataclasses import dataclass

from words import format_money, part_of


@dataclass
class Item:
    text: str
    cents: int
    deducted: bool = False


@dataclass
class Price:
    items: list

    @property
    def total(self):
        return sum(-item.cents if item.deducted else item.cents for item in self.items)


def _item(text, quantity, price):
    return Item(f"{text} {quantity} x {format_money(price)}", quantity * price)


def best_discount(site, category, stay):
    """Return the highest discount that applies, or None."""
    fitting = [d for d in site.discounts.values() if d.applies(site, category, stay)]
    return max(fitting, key=lambda discount: discount.percent, default=None)


def price_stay(site, category, stay):
    seasons = Counter(site.season_of(day).name for day in stay.days())
    items = [_item(name, nights, category.prices[name])
             for name, nights in seasons.items()]
    if stay.guests > category.included:
        above = (stay.guests - category.included) * stay.nights
        items.append(_item("extra guests", above, category.guest_price))
    accommodation = sum(item.cents for item in items)
    for name, count in stay.extras.items():
        extra = site.extras[name]
        items.append(_item(name, extra.quantity(count, stay), extra.price))
    discount = best_discount(site, category, stay)
    if discount:
        items.append(Item(f"discount {discount.name} {discount.percent}%",
                          part_of(accommodation, discount.percent), deducted=True))
    if site.tax is not None:
        items.append(_item("tax", stay.guests * stay.nights, site.tax))
    return Price(items)
