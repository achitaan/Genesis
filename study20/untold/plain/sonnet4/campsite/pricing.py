"""The price of a stay."""
from dataclasses import dataclass

import forms
from errors import Refused


@dataclass
class Stay:
    category: object  # sitefile.Category
    start: int  # day of arrival
    end: int  # day of departure
    guests: int
    extras: list  # (name, count) in the order given
    first_season: str = None

    @property
    def nights(self):
        return self.end - self.start


def check_stay(site, category_name, start, end, guests, extras):
    """The checks of quote after the one for the category or pitch."""
    for name, _ in extras:
        if name not in site.extras:
            raise Refused('unknown extra ' + name)
    if end <= start:
        raise Refused('departure must be after arrival')
    category = site.categories[category_name]
    for day in range(start, end):
        if site.season_of(day) not in category.prices:
            raise Refused('not bookable on ' + forms.show_date(day))
    if guests > category.maximum:
        raise Refused('at most %d guests' % category.maximum)
    return Stay(category, start, end, guests, extras, site.season_of(start))


def price(site, stay):
    """Return (total in cents, the printed lines of the quote)."""
    lines = ['%s to %s, nights: %d, %s, guests: %d' % (
        forms.show_date(stay.start), forms.show_date(stay.end), stay.nights,
        stay.category.name, stay.guests)]
    total = 0

    def add(text, cents):
        nonlocal total
        total += cents
        lines.append(forms.amount_line(text, forms.money(cents)))

    def add_item(label, count, unit_price):
        add('%s %d x %s' % (label, count, forms.money(unit_price)), count * unit_price)

    seasons = {}  # keeps the order of the first nights
    for day in range(stay.start, stay.end):
        season = site.season_of(day)
        seasons[season] = seasons.get(season, 0) + 1
    for season, nights in seasons.items():
        add_item(season, nights, stay.category.prices[season])
    above = stay.guests - stay.category.included
    if above > 0:
        add_item('extra guests', above * stay.nights, stay.category.extra_guest)
    lodging = total

    factors = {'stay': 1, 'night': stay.nights, 'guest': stay.guests,
               'guest-night': stay.guests * stay.nights}
    for name, count in stay.extras:
        extra = site.extras[name]
        add_item(name, count * factors[extra.unit], extra.price)

    holding = [d for d in site.discounts.values() if d.holds(stay)]
    if holding:
        best = max(holding, key=lambda d: d.percent)  # the first of equals
        cents = forms.share(lodging, best.percent)
        total -= cents
        lines.append(forms.amount_line('discount %s %d%%' % (best.name, best.percent),
                                       '-' + forms.money(cents)))
    if site.tax is not None:
        add_item('tax', stay.guests * stay.nights, site.tax)
    lines.append(forms.amount_line('total', forms.money(total)))
    return total, lines
