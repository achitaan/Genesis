"""The bookings and their file, bookings.txt."""
import os
from dataclasses import dataclass

import forms
import pricing

PATH = "bookings.txt"


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    start: object
    end: object
    guests: int
    extras: list  # (name, count)
    paid: int = 0
    cancelled: object = None  # date

    def stay(self, site):
        return pricing.Stay(site.pitches[self.pitch], self.start, self.end,
                            self.guests, self.extras)

    def fee_percent(self, site, day):
        notice = (self.start - day).days
        lines = [days for days in site.cancel if days <= notice]
        return site.cancel[max(lines)] if lines else 100

    def owed(self, site):
        """The total, or the fee if the booking is cancelled."""
        total = pricing.price(site, self.stay(site)).total
        if self.cancelled is None:
            return total
        return forms.share(total, self.fee_percent(site, self.cancelled))

    def line(self):
        extras = ",".join("%s:%d" % extra for extra in self.extras)
        return "|".join([
            str(self.number), self.guest, self.pitch, self.start.isoformat(),
            self.end.isoformat(), str(self.guests), extras, forms.money(self.paid),
            self.cancelled.isoformat() if self.cancelled else ""])


def parse(line):
    number, guest, pitch, start, end, guests, extras, paid, cancelled = line.split("|")
    pairs = [item.split(":") for item in extras.split(",") if item]
    return Booking(int(number), guest, pitch, forms.date(start), forms.date(end), int(guests),
                   [(name, int(count)) for name, count in pairs], forms.amount(paid),
                   forms.date(cancelled) if cancelled else None)


def load():
    """number -> Booking, in the order of the file."""
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8", errors="surrogateescape") as handle:
        entries = [parse(line) for line in handle.read().split("\n") if line]
    return {entry.number: entry for entry in entries}


def save(entries):
    text = "".join(entries[number].line() + "\n" for number in sorted(entries))
    with open(PATH, "w", encoding="utf-8", errors="surrogateescape") as handle:
        handle.write(text)
