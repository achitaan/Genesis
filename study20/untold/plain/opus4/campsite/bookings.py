"""The bookings and their file."""
import os

from errors import Refused
from words import format_date, format_money, parse_amount, parse_date

BOOKINGS_FILE = "bookings.txt"


class Booking:
    def __init__(self, number, guest, pitch, first, end, guests, extras,
                 paid=0, cancelled=None):
        self.number = number
        self.guest = guest
        self.pitch = pitch
        self.first = first          # the first night
        self.end = end              # the day of departure
        self.guests = guests
        self.extras = extras        # list of (name, count)
        self.paid = paid
        self.cancelled = cancelled  # the day of cancelling, or None

    def nights_within(self, first, end):
        """How many of its nights are from first until before end."""
        return max(0, min(self.end, end) - max(self.first, first))


class BookingList:
    def __init__(self, bookings):
        self.bookings = bookings

    def add(self, *details):
        booking = Booking(len(self.bookings) + 1, *details)
        self.bookings.append(booking)
        return booking

    def get(self, number):
        if number > len(self.bookings):
            raise Refused("no booking %d" % number)
        return self.bookings[number - 1]

    def active(self):
        return [booking for booking in self.bookings if booking.cancelled is None]

    def is_free(self, pitch, first, end):
        return not any(booking.pitch == pitch and booking.nights_within(first, end)
                       for booking in self.active())

    def gap(self, site, pitch, first, end):
        """The length of the longest run of free nights in season around a stay.

        The nights of the stay must be free and in season themselves.
        """
        taken = [booking for booking in self.active() if booking.pitch == pitch]
        start = max((b.end for b in taken if b.end <= first), default=0)
        stop = min((b.first for b in taken if b.first >= end), default=float("inf"))
        period = site.period_of(first)
        while period and first > start:
            first = max(period.first, start)
            period = site.period_of(first - 1)
        period = site.period_of(end - 1)
        while period and end < stop:
            end = min(period.last + 1, stop)
            period = site.period_of(end)
        return end - first


def load_bookings():
    if not os.path.exists(BOOKINGS_FILE):
        return BookingList([])
    with open(BOOKINGS_FILE, encoding="utf-8", errors="surrogateescape",
              newline="\n") as handle:
        return BookingList([_parse(line) for line in handle.read().split("\n") if line])


def save_bookings(booking_list):
    with open(BOOKINGS_FILE, "w", encoding="utf-8", errors="surrogateescape",
              newline="\n") as handle:
        for booking in booking_list.bookings:
            handle.write(_format(booking) + "\n")


def _parse(line):
    number, guest, pitch, first, end, guests, extras, paid, cancelled = line.split("|")
    pairs = [item.split(":") for item in extras.split(",") if item]
    return Booking(int(number), guest, pitch, parse_date(first), parse_date(end),
                   int(guests), [(name, int(count)) for name, count in pairs],
                   parse_amount(paid), parse_date(cancelled) if cancelled else None)


def _format(booking):
    return "|".join([
        str(booking.number), booking.guest, booking.pitch,
        format_date(booking.first), format_date(booking.end), str(booking.guests),
        ",".join("%s:%d" % extra for extra in booking.extras),
        format_money(booking.paid),
        "" if booking.cancelled is None else format_date(booking.cancelled)])
