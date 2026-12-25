"""bookings.txt and the search for free pitches."""
from dataclasses import dataclass

from errors import Refused
from pricing import Stay
from words import format_amount, format_day, parse_amount, parse_day, parse_extra

PATH = "bookings.txt"


@dataclass
class Booking:
    number: int
    guest: str
    pitch: str
    arrival: int
    departure: int
    guests: int
    extras: list                # (name, count)
    paid: int = 0
    cancelled: int = None       # the day of the cancellation

    def stay(self, site):
        return Stay(site.pitches[self.pitch], self.arrival, self.departure, self.guests,
                    self.extras)

    def to_line(self):
        extras = ",".join(f"{name}:{count}" for name, count in self.extras)
        cancelled = "" if self.cancelled is None else format_day(self.cancelled)
        return "|".join([str(self.number), self.guest, self.pitch, format_day(self.arrival),
                         format_day(self.departure), str(self.guests), extras,
                         format_amount(self.paid), cancelled])

    @classmethod
    def from_line(cls, line):
        number, guest, pitch, arrival, departure, guests, extras, paid, cancelled = line.split("|")
        return cls(int(number), guest, pitch, parse_day(arrival), parse_day(departure), int(guests),
                   [parse_extra(word) for word in extras.split(",") if word],
                   parse_amount(paid), parse_day(cancelled) if cancelled else None)


class BookingList:
    def __init__(self, bookings=()):
        self.bookings = list(bookings)

    @classmethod
    def load(cls):
        try:
            with open(PATH, encoding="utf-8", errors="surrogateescape", newline="") as file:
                lines = file.read().split("\n")
        except FileNotFoundError:
            return cls()
        return cls(Booking.from_line(line.removesuffix("\r")) for line in lines if line.strip())

    def save(self):
        text = "".join(booking.to_line() + "\n" for booking in self.bookings)
        with open(PATH, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
            file.write(text)

    def get(self, number):
        for booking in self.bookings:
            if booking.number == number:
                return booking
        raise Refused(f"no booking {number}")

    def add(self, guest, pitch, stay):
        booking = Booking(len(self.bookings) + 1, guest, pitch, stay.arrival, stay.departure,
                          stay.guests, stay.extras)
        self.bookings.append(booking)
        return booking

    def active(self):
        return [booking for booking in self.bookings if booking.cancelled is None]

    def find_pitch(self, site, pitches, stay):
        """The free one of the pitches that leaves the smallest gap, the first if equal."""
        gaps = {}
        for pitch in pitches:
            gap = self._gap(site, pitch, stay)
            if gap is not None:
                gaps[pitch] = gap
        if not gaps:
            raise Refused("no free pitch")
        return min(gaps, key=gaps.get)

    def _gap(self, site, pitch, stay):
        """The length of the free run of nights around the stay; None if the pitch is taken."""
        first, last = site.open_run(stay.arrival)
        end = last + 1
        for booking in self.active():
            if booking.pitch != pitch:
                continue
            if booking.departure <= stay.arrival:
                first = max(first, booking.departure)
            elif booking.arrival >= stay.departure:
                end = min(end, booking.arrival)
            else:
                return None
        return end - first
