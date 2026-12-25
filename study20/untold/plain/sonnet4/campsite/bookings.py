"""The bookings and their file."""
import os
from dataclasses import dataclass

import forms
import pricing

PATH = 'bookings.txt'


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    start: int
    end: int
    guests: int
    extras: list
    paid: int = 0
    cancelled: int = None  # day of cancelling

    def stay(self, site):
        category = site.categories[site.pitches[self.pitch]]
        return pricing.Stay(category, self.start, self.end, self.guests,
                            self.extras, site.season_of(self.start))

    def total(self, site):
        return pricing.price(site, self.stay(site))[0]

    def fee_percent(self, site):
        before = self.start - self.cancelled
        reached = [days for days in site.cancel if days <= before]
        return site.cancel[max(reached)] if reached else 100

    def fee(self, site):
        return forms.share(self.total(site), self.fee_percent(site))

    def due(self, site):
        owed = self.total(site) if self.cancelled is None else self.fee(site)
        return owed - self.paid

    def line(self):
        return '|'.join([
            str(self.number), self.guest, self.pitch,
            forms.show_date(self.start), forms.show_date(self.end), str(self.guests),
            ','.join('%s:%d' % extra for extra in self.extras),
            forms.money(self.paid),
            '' if self.cancelled is None else forms.show_date(self.cancelled)])


def parse(line):
    number, guest, pitch, start, end, guests, extras, paid, cancelled = line.split('|')
    pairs = [item.split(':') for item in extras.split(',') if item]
    return Booking(int(number), guest, pitch, forms.date(start), forms.date(end),
                   int(guests), [(name, int(count)) for name, count in pairs],
                   forms.amount(paid), forms.date(cancelled) if cancelled else None)


def load():
    """All bookings by number."""
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding='utf-8', errors='surrogateescape', newline='') as file:
        found = [parse(line.rstrip('\r')) for line in file.read().split('\n') if line]
    return {b.number: b for b in found}


def save(all_bookings):
    temporary = PATH + '.new'
    with open(temporary, 'w', encoding='utf-8', errors='surrogateescape',
              newline='') as file:
        for number in sorted(all_bookings):
            file.write(all_bookings[number].line() + '\n')
    os.replace(temporary, PATH)
