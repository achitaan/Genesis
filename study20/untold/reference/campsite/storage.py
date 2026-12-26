"""Reading and writing bookings.txt."""

import os

from model import Booking, Stay
from words import format_money, parse_amount, parse_date


def load_bookings(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="ascii") as file:
        return [_parse(line.rstrip("\n")) for line in file]


def save_bookings(path, bookings):
    text = "".join(_format(booking) + "\n" for booking in bookings)
    with open(path, "w", encoding="ascii", newline="") as file:
        file.write(text)


def _parse(line):
    number, guest, pitch, arrival, departure, guests, extras, paid, cancelled = line.split("|")
    counts = (item.split(":") for item in extras.split(",") if item)
    stay = Stay(parse_date(arrival), parse_date(departure), int(guests),
                {name: int(count) for name, count in counts})
    return Booking(int(number), guest, pitch, stay, parse_amount(paid),
                   parse_date(cancelled) if cancelled else None)


def _format(booking):
    stay = booking.stay
    extras = ",".join(f"{name}:{count}" for name, count in stay.extras.items())
    return "|".join(str(value) for value in (
        booking.number, booking.guest, booking.pitch, stay.arrival, stay.departure,
        stay.guests, extras, format_money(booking.paid), booking.cancelled or ""))
