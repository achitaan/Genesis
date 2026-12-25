"""The bookings and the file bookings.txt."""
import os

import forms
import pricing

PATH = "bookings.txt"


class Booking:
    def __init__(self, number, guest, pitch, start, end, guests, extras,
                 paid=0, cancelled=None):
        self.number = number
        self.guest = guest
        self.pitch = pitch
        self.start, self.end = start, end
        self.guests = guests
        self.extras = extras  # list of (name, count)
        self.paid = paid
        self.cancelled = cancelled

    def stay(self, site):
        return pricing.Stay(site, site.pitches[self.pitch], self.start, self.end,
                            self.guests, self.extras)

    def cancel_percent(self, site):
        days = self.start - self.cancelled
        reached = [d for d in site.cancel_fees if d <= days]
        return site.cancel_fees[max(reached)] if reached else 100

    def fee(self, site):
        return forms.share(self.stay(site).total, self.cancel_percent(site))

    def due(self, site):
        owed = self.stay(site).total if self.cancelled is None else self.fee(site)
        return owed - self.paid

    def to_line(self):
        return "|".join([
            str(self.number), self.guest, self.pitch,
            forms.show_date(self.start), forms.show_date(self.end), str(self.guests),
            ",".join("%s:%d" % extra for extra in self.extras),
            forms.money(self.paid),
            "" if self.cancelled is None else forms.show_date(self.cancelled)])

    @classmethod
    def from_line(cls, line):
        number, guest, pitch, start, end, guests, extras, paid, cancelled = line.split("|")
        pairs = [(name, int(count)) for name, count in
                 (item.split(":") for item in extras.split(",") if item)]
        sign = -1 if paid.startswith("-") else 1
        return cls(int(number), guest, pitch, forms.date(start), forms.date(end),
                   int(guests), pairs, sign * forms.cents(paid.lstrip("-")),
                   forms.date(cancelled) if cancelled else None)


def load():
    """All bookings, by number."""
    if not os.path.exists(PATH):
        return {}
    with open(PATH, encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    found = [Booking.from_line(line) for line in text.split("\n") if line]
    return {booking.number: booking for booking in found}


def save(all_bookings):
    temporary = PATH + ".new"
    with open(temporary, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        for number in sorted(all_bookings):
            handle.write(all_bookings[number].to_line() + "\n")
    os.replace(temporary, PATH)


def taken_nights(all_bookings, pitch):
    nights = set()
    for booking in all_bookings.values():
        if booking.pitch == pitch and booking.cancelled is None:
            nights.update(range(booking.start, booking.end))
    return nights


def free_pitch(site, all_bookings, pitches, start, end):
    """The free pitch with the smallest gap around the stay, or None."""
    best = None
    for pitch in pitches:
        taken = taken_nights(all_bookings, pitch)
        if any(night in taken for night in range(start, end)):
            continue
        low, high = start, end
        while site.season_of(low - 1) is not None and low - 1 not in taken:
            low -= 1
        while site.season_of(high) is not None and high not in taken:
            high += 1
        if best is None or high - low < best[0]:
            best = (high - low, pitch)
    return best and best[1]
