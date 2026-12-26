"""The commands other than run.

Each command is split in two: parse_command checks the form of the words (UsageError) and returns a
function; called with an Office, this carries the command out (Refused) and returns the output lines.
"""
from dataclasses import dataclass

from bookings import BookingList
from errors import Refused, UsageError
from pricing import Stay, amount_line, check_stay, price_stay, quote_lines
from report import report_lines
from sitefile import Site
from words import (format_amount, format_day, is_name, is_pitch, parse_amount, parse_day,
                   parse_extra, parse_integer, parse_name, percent_of)

CHANGING = ("book", "cancel", "pay")


@dataclass
class Office:
    site: Site
    bookings: BookingList


def parse_command(words):
    parser = _PARSERS.get(words[0]) if words else None
    if parser is None:
        raise UsageError
    try:
        return parser(words[1:])
    except ValueError:
        raise UsageError from None


def _expect(condition):
    if not condition:
        raise ValueError


def _parse_stay(words):
    """FROM TO GUESTS [EXTRA...] as the arguments of Stay after the category."""
    _expect(len(words) >= 3)
    extras = [parse_extra(word) for word in words[3:]]
    _expect(len({name for name, _ in extras}) == len(extras))
    return parse_day(words[0]), parse_day(words[1]), parse_integer(words[2]), extras


# ---------------------------------------------------------------- quote, book

def _parse_quote(words):
    _expect(words)
    category = parse_name(words[0])
    details = _parse_stay(words[1:])

    def quote(office):
        stay = Stay(_category(office.site, category), *details)
        check_stay(office.site, stay)
        return quote_lines(stay, price_stay(office.site, stay))
    return quote


def _parse_book(words):
    _expect(len(words) >= 2)
    guest, place = words[:2]
    # A line end would break the line structure of bookings.txt.
    _expect(guest and "|" not in guest and "\n" not in guest)
    _expect(is_name(place) or is_pitch(place))
    details = _parse_stay(words[2:])

    def book(office):
        site = office.site
        if is_pitch(place):
            if place not in site.pitches:
                raise Refused(f"unknown pitch {place}")
            category, pitches = site.pitches[place], [place]
        else:
            category = _category(site, place)
            pitches = category.pitches
        stay = Stay(category, *details)
        check_stay(site, stay)
        pitch = office.bookings.find_pitch(site, pitches, stay)
        booking = office.bookings.add(guest, pitch, stay)
        total = price_stay(site, stay).total
        return [f"booking {booking.number}: {pitch}, total {format_amount(total)}"]
    return book


def _category(site, name):
    if name not in site.categories:
        raise Refused(f"unknown category {name}")
    return site.categories[name]


# ------------------------------------------------------- cancel, pay, invoice

def _fee(site, booking, total):
    """Percent and amount to be paid for a cancelled booking."""
    percent = site.cancel_percent(booking.arrival - booking.cancelled)
    return percent, percent_of(total, percent)


def _due(site, booking):
    amount = price_stay(site, booking.stay(site)).total
    if booking.cancelled is not None:
        amount = _fee(site, booking, amount)[1]
    return amount - booking.paid


def _parse_cancel(words):
    _expect(len(words) == 2)
    number, day = parse_integer(words[0]), parse_day(words[1])

    def cancel(office):
        booking = office.bookings.get(number)
        if booking.cancelled is not None:
            raise Refused(f"booking {number} is cancelled")
        if day > booking.arrival:
            raise Refused("too late")
        booking.cancelled = day
        total = price_stay(office.site, booking.stay(office.site)).total
        fee = _fee(office.site, booking, total)[1]
        return [f"booking {number}: cancelled, fee {format_amount(fee)}"]
    return cancel


def _parse_pay(words):
    _expect(len(words) == 2)
    number, amount = parse_integer(words[0]), parse_amount(words[1])

    def pay(office):
        booking = office.bookings.get(number)
        booking.paid += amount
        return [f"booking {number}: paid {format_amount(booking.paid)}, "
                f"due {format_amount(_due(office.site, booking))}"]
    return pay


def _parse_invoice(words):
    _expect(len(words) == 1)
    number = parse_integer(words[0])

    def invoice(office):
        booking = office.bookings.get(number)
        stay = booking.stay(office.site)
        price = price_stay(office.site, stay)
        lines = [f"invoice {number}: {booking.guest}, {booking.pitch}"]
        lines += quote_lines(stay, price)
        if booking.cancelled is not None:
            percent, fee = _fee(office.site, booking, price.total)
            lines.append(amount_line(f"cancelled {format_day(booking.cancelled)}, {percent}%", fee))
        lines.append(amount_line("paid", booking.paid))
        lines.append(amount_line("due", _due(office.site, booking)))
        return lines
    return invoice


# --------------------------------------------------------------------- report

def _parse_report(words):
    _expect(len(words) == 2 or len(words) == 3 and words[2] == "csv")
    first, last = parse_day(words[0]), parse_day(words[1])

    def report(office):
        if last < first:
            raise Refused("end before start")
        return report_lines(office.site, office.bookings, first, last, len(words) == 3)
    return report


_PARSERS = {"quote": _parse_quote, "book": _parse_book, "cancel": _parse_cancel, "pay": _parse_pay,
            "invoice": _parse_invoice, "report": _parse_report}
