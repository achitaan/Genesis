"""The bookings and their file bookings.txt."""

from dataclasses import dataclass
from typing import Optional

from words import format_amount, format_date, parse_amount, parse_date

BOOKINGS_FILE = "bookings.txt"


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    arrival: int
    departure: int
    guests: int
    extras: list                        # pairs of name and count
    paid: int = 0
    cancelled: Optional[int] = None     # the day of the cancellation

    def nights_within(self, first, last):
        """First and last booked night from first to last (included), or None."""
        start, end = max(first, self.arrival), min(last, self.departure - 1)
        return (start, end) if start <= end else None

    def to_line(self):
        extras = ",".join(f"{name}:{count}" for name, count in self.extras)
        cancelled = "" if self.cancelled is None else format_date(self.cancelled)
        return "|".join([str(self.number), self.guest, self.pitch, format_date(self.arrival),
                         format_date(self.departure), str(self.guests), extras,
                         format_amount(self.paid), cancelled])

    @classmethod
    def from_line(cls, line):
        number, guest, pitch, arrival, departure, guests, extras, paid, cancelled = line.split("|")
        pairs = [extra.split(":") for extra in extras.split(",") if extra]
        return cls(int(number), guest, pitch, parse_date(arrival), parse_date(departure),
                   int(guests), [(name, int(count)) for name, count in pairs],
                   parse_amount(paid), parse_date(cancelled) if cancelled else None)


def read_bookings():
    try:
        with open(BOOKINGS_FILE, encoding="utf-8", errors="surrogateescape",
                  newline="\n") as file:
            return [Booking.from_line(line) for line in file.read().split("\n") if line]
    except FileNotFoundError:
        return []


def write_bookings(bookings):
    with open(BOOKINGS_FILE, "w", encoding="utf-8", errors="surrogateescape",
              newline="\n") as file:
        file.writelines(booking.to_line() + "\n" for booking in bookings)
