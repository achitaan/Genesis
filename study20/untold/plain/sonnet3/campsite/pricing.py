"""The price of a stay."""
import forms
from errors import Refused


class Stay:
    """A stay that has passed the checks of quote.

    extras is a list of (name, count) in the order given.
    """

    def __init__(self, site, category, start, end, guests, extras):
        if category not in site.categories:
            raise Refused("unknown category %s" % category)
        for name, _ in extras:
            if name not in site.extras:
                raise Refused("unknown extra %s" % name)
        if end <= start:
            raise Refused("departure must be after arrival")
        self.seasons = {}  # season -> nights, in order of the first night
        for night in range(start, end):
            season = site.season_of(night)
            if season is None or (category, season) not in site.prices:
                raise Refused("not bookable on %s" % forms.show_date(night))
            self.seasons[season] = self.seasons.get(season, 0) + 1
        maximum = site.categories[category].maximum
        if guests > maximum:
            raise Refused("at most %d guests" % maximum)
        self.site = site
        self.category = category
        self.start, self.end = start, end
        self.nights = end - start
        self.guests = guests
        self.extras = extras
        self.extra_names = {name for name, _ in extras}
        self.first_season = site.season_of(start)
        self.lines, self.total = self._calculate()

    def _discount(self):
        best = None
        for discount in self.site.discounts:
            if discount.holds(self) and (best is None or discount.percent > best.percent):
                best = discount
        return best

    def _calculate(self):
        site = self.site
        category = site.categories[self.category]
        lines = []
        base = 0  # pitch and extra guests
        for season, nights in self.seasons.items():
            price = site.prices[self.category, season]
            base += nights * price
            lines.append(("%s %d x %s" % (season, nights, forms.money(price)), nights * price))
        if self.guests > category.included:
            number = (self.guests - category.included) * self.nights
            amount = number * category.surcharge
            base += amount
            lines.append(("extra guests %d x %s" % (number, forms.money(category.surcharge)),
                          amount))
        total = base
        for name, count in self.extras:
            extra = site.extras[name]
            number = count * {"stay": 1, "night": self.nights, "guest": self.guests,
                              "guest-night": self.guests * self.nights}[extra.unit]
            total += number * extra.amount
            lines.append(("%s %d x %s" % (name, number, forms.money(extra.amount)),
                          number * extra.amount))
        discount = self._discount()
        if discount:
            off = forms.share(base, discount.percent)
            total -= off
            lines.append(("discount %s %d%%" % (discount.name, discount.percent),
                          "-" + forms.money(off)))
        if site.tax is not None:
            number = self.guests * self.nights
            total += number * site.tax
            lines.append(("tax %d x %s" % (number, forms.money(site.tax)), number * site.tax))
        lines.append(("total", total))
        return lines, total

    def description(self):
        head = "%s to %s, nights: %d, %s, guests: %d" % (
            forms.show_date(self.start), forms.show_date(self.end), self.nights,
            self.category, self.guests)
        return [head] + [forms.amount_line(*line) for line in self.lines]
