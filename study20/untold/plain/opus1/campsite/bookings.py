"""The list of bookings, its file, and the search for a free pitch."""

from errors import Refused
from pricing import Stay, total_price
from words import (format_date, format_money, parse_amount, parse_date, percent_of)

BOOKINGS_FILE = "bookings.txt"


class Booking:
    def __init__(self, guest, pitch, stay, paid=0, cancelled=None):
        self.guest = guest
        self.pitch = pitch
        self.stay = stay
        self.paid = paid
        self.cancelled = cancelled  # day of the cancellation, or None

    def category(self, site):
        return site.pitches[self.pitch]

    def fee_percent(self, site):
        """The cancellation fee of a cancelled booking, in percent."""
        return site.cancel_percent(self.stay.arrival - self.cancelled)

    def charge(self, site):
        """What the guest has to pay: the total, or the fee if cancelled."""
        total = total_price(site, self.category(site), self.stay)
        if self.cancelled is None:
            return total
        return percent_of(total, self.fee_percent(site))

    def due(self, site):
        return self.charge(site) - self.paid


class BookingList:
    def __init__(self, bookings=()):
        self.bookings = list(bookings)

    def add(self, booking):
        """Adds a booking and returns its number."""
        self.bookings.append(booking)
        return len(self.bookings)

    def get(self, number):
        if number > len(self.bookings):
            raise Refused("no booking %d" % number)
        return self.bookings[number - 1]

    def active(self):
        return [b for b in self.bookings if b.cancelled is None]

    def is_free(self, pitch, stay):
        return not any(b.pitch == pitch and b.stay.arrival < stay.departure
                       and stay.arrival < b.stay.departure for b in self.active())

    def best_pitch(self, site, pitches, stay):
        """The free one of the pitches with the smallest gap, or None."""
        free = [pitch for pitch in pitches if self.is_free(pitch, stay)]
        return min(free, key=lambda pitch: self._gap(site, pitch, stay), default=None)

    def _gap(self, site, pitch, stay):
        """Nights in the longest run around the stay that are in a season and
        not booked on the pitch, which must be free for the stay."""
        others = [b.stay for b in self.active() if b.pitch == pitch]
        first, last = stay.arrival, stay.departure - 1
        opened = max((s.departure for s in others if s.departure <= first), default=0)
        closed = min((s.arrival for s in others if s.arrival > last), default=None)

        period = site.period_of(first)
        while period and first > opened:
            first = max(period.first, opened)
            period = site.period_of(first - 1)
        period = site.period_of(last)
        while period and (closed is None or last < closed - 1):
            last = period.last if closed is None else min(period.last, closed - 1)
            period = site.period_of(last + 1)
        return last - first + 1


def load_bookings():
    try:
        with open(BOOKINGS_FILE, encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
            lines = handle.read().split("\n")
    except FileNotFoundError:
        lines = []
    return BookingList(_parse(line) for line in lines if line)


def save_bookings(bookings):
    with open(BOOKINGS_FILE, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
        for number, booking in enumerate(bookings.bookings, 1):
            handle.write(_format(number, booking) + "\n")


def _parse(line):
    _, guest, pitch, arrival, departure, guests, extras, paid, cancelled = line.split("|")
    booked = []
    for item in extras.split(",") if extras else []:
        name, _, count = item.partition(":")
        booked.append((name, int(count)))
    stay = Stay(parse_date(arrival), parse_date(departure), int(guests), booked)
    return Booking(guest, pitch, stay, parse_amount(paid),
                   parse_date(cancelled) if cancelled else None)


def _format(number, booking):
    stay = booking.stay
    return "|".join([
        str(number), booking.guest, booking.pitch,
        format_date(stay.arrival), format_date(stay.departure), str(stay.guests),
        ",".join("%s:%d" % extra for extra in stay.extras),
        format_money(booking.paid),
        "" if booking.cancelled is None else format_date(booking.cancelled),
    ])
