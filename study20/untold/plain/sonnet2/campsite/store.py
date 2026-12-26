"""The bookings and the file bookings.txt."""
import datetime
from dataclasses import dataclass

import words


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    start: datetime.date
    end: datetime.date
    guests: int
    extras: list  # (name, count) in the order given
    paid: int = 0
    cancelled: datetime.date = None

    def line(self):
        extras = ",".join("%s:%d" % extra for extra in self.extras)
        return "|".join([
            str(self.number), self.guest, self.pitch, self.start.isoformat(),
            self.end.isoformat(), str(self.guests), extras, words.money(self.paid),
            self.cancelled.isoformat() if self.cancelled else ""])

    @classmethod
    def from_line(cls, line):
        number, guest, pitch, start, end, guests, extras, paid, cancelled = line.split("|")
        pairs = [(e.split(":")[0], int(e.split(":")[1])) for e in extras.split(",") if e]
        return cls(int(number), guest, pitch, words.date(start), words.date(end), int(guests),
                   pairs, words.amount(paid), words.date(cancelled) if cancelled else None)


class Bookings:
    def __init__(self, entries):
        self.entries = entries  # number -> Booking

    @classmethod
    def load(cls, path):
        try:
            with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
                lines = handle.read().split("\n")
        except FileNotFoundError:
            return cls({})
        bookings = [Booking.from_line(line.rstrip("\r")) for line in lines if line.strip()]
        return cls({b.number: b for b in bookings})

    def save(self, path):
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
            for number in sorted(self.entries):
                handle.write(self.entries[number].line() + "\n")

    def next_number(self):
        return max(self.entries, default=0) + 1

    def add(self, booking):
        self.entries[booking.number] = booking

    def get(self, number):
        return self.entries.get(number)

    def booked_nights(self, pitch):
        """Ordinals of the nights on which the pitch is taken."""
        nights = set()
        for booking in self.entries.values():
            if booking.pitch == pitch and booking.cancelled is None:
                nights.update(range(booking.start.toordinal(), booking.end.toordinal()))
        return nights
