"""What the campsite is made of: seasons, categories, pitches, stays, bookings."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

ONE_DAY = timedelta(days=1)


def days_between(first, end):
    """Yield the days from the first one until the day before the end."""
    while first < end:
        yield first
        first += ONE_DAY


@dataclass
class Season:
    name: str
    periods: list = field(default_factory=list)  # (first night, last night)


@dataclass
class Category:
    name: str
    included: int
    most: int
    guest_price: int
    prices: dict = field(default_factory=dict)  # season name -> cents
    pitches: list = field(default_factory=list)


@dataclass
class Extra:
    name: str
    price: int
    unit: str

    def quantity(self, count, stay):
        if self.unit in ("night", "guest-night"):
            count *= stay.nights
        if self.unit in ("guest", "guest-night"):
            count *= stay.guests
        return count


@dataclass
class Discount:
    name: str
    percent: int
    applies: Callable  # (site, category, stay) -> bool


@dataclass
class Stay:
    arrival: date
    departure: date
    guests: int
    extras: dict  # name -> count

    @property
    def nights(self):
        return (self.departure - self.arrival).days

    def days(self):
        return days_between(self.arrival, self.departure)


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    stay: Stay
    paid: int = 0
    cancelled: date | None = None


@dataclass
class Site:
    seasons: dict = field(default_factory=dict)
    categories: dict = field(default_factory=dict)
    pitches: dict = field(default_factory=dict)  # pitch -> Category
    extras: dict = field(default_factory=dict)
    discounts: dict = field(default_factory=dict)
    tax: int | None = None
    cancel_rules: dict = field(default_factory=dict)  # days -> percent

    def season_of(self, day):
        """Return the season of a night, or None if the site is closed."""
        for season in self.seasons.values():
            if any(first <= day <= last for first, last in season.periods):
                return season
        return None

    def cancel_percent(self, days):
        """Return the fee for cancelling so many days before the arrival."""
        reached = [limit for limit in self.cancel_rules if limit <= days]
        return self.cancel_rules[max(reached)] if reached else 100
