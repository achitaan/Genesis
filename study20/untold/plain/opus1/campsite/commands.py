"""The commands of the booking office.

parse_command turns words into a command, a function that takes an Office,
carries the command out and returns its output lines. It raises UsageError if
the words are not right; carrying out a command may raise Refused.
"""

from bookings import Booking
from errors import Refused, UsageError
from pricing import Stay, amount_line, check_stay, quote_text
from reports import report_lines
from words import (format_date, format_money, parse_amount, parse_date, parse_integer,
                   parse_name, parse_pitch)


class Office:
    """What the commands work on."""

    def __init__(self, site, bookings):
        self.site = site
        self.bookings = bookings
        self.changed = False  # whether a command was one that changes bookings


def parse_command(words):
    parsers = {"quote": _quote, "book": _book, "cancel": _cancel, "pay": _pay,
               "invoice": _invoice, "report": _report}
    if not words or words[0] not in parsers:
        raise UsageError("unknown command")
    try:
        return parsers[words[0]](*words[1:])
    except (TypeError, ValueError):  # wrong number of words, wrong form
        raise UsageError(words[0])


def _parse_stay(arrival, departure, guests, extras):
    booked = []
    for word in extras:
        name, colon, count = word.partition(":")
        booked.append((parse_name(name), parse_integer(count) if colon else 1))
    if len({name for name, _ in booked}) < len(booked):
        raise ValueError("extra given twice")
    return Stay(parse_date(arrival), parse_date(departure), parse_integer(guests), booked)


def _quote(category, arrival, departure, guests, *extras):
    parse_name(category)
    stay = _parse_stay(arrival, departure, guests, extras)

    def run(office):
        _check_category(office.site, category)
        check_stay(office.site, category, stay)
        return quote_text(office.site, category, stay)
    return run


def _check_category(site, category):
    if category not in site.categories:
        raise Refused("unknown category " + category)


def _book(guest, place, arrival, departure, guests, *extras):
    if not guest or "|" in guest or "\n" in guest:
        raise ValueError(guest)
    by_pitch = place[:1].isupper()
    if by_pitch:
        parse_pitch(place)
    else:
        parse_name(place)
    stay = _parse_stay(arrival, departure, guests, extras)

    def run(office):
        site = office.site
        if not by_pitch:
            _check_category(site, place)
            category, pitches = place, site.pitches_of(place)
        elif place in site.pitches:
            category, pitches = site.pitches[place], [place]
        else:
            raise Refused("unknown pitch " + place)
        check_stay(site, category, stay)
        pitch = office.bookings.best_pitch(site, pitches, stay)
        if pitch is None:
            raise Refused("no free pitch")
        booking = Booking(guest, pitch, stay)
        number = office.bookings.add(booking)
        office.changed = True
        return ["booking %d: %s, total %s" % (number, pitch, format_money(booking.charge(site)))]
    return run


def _cancel(number, day):
    number, day = parse_integer(number), parse_date(day)

    def run(office):
        booking = office.bookings.get(number)
        if booking.cancelled is not None:
            raise Refused("booking %d is cancelled" % number)
        if day > booking.stay.arrival:
            raise Refused("too late")
        booking.cancelled = day
        office.changed = True
        return ["booking %d: cancelled, fee %s" % (number,
                                                   format_money(booking.charge(office.site)))]
    return run


def _pay(number, amount):
    number, amount = parse_integer(number), parse_amount(amount)

    def run(office):
        booking = office.bookings.get(number)
        booking.paid += amount
        office.changed = True
        return ["booking %d: paid %s, due %s" % (number, format_money(booking.paid),
                                                 format_money(booking.due(office.site)))]
    return run


def _invoice(number):
    number = parse_integer(number)

    def run(office):
        site = office.site
        booking = office.bookings.get(number)
        lines = ["invoice %d: %s, %s" % (number, booking.guest, booking.pitch)]
        lines += quote_text(site, booking.category(site), booking.stay)
        if booking.cancelled is not None:
            text = "cancelled %s, %d%%" % (format_date(booking.cancelled),
                                           booking.fee_percent(site))
            lines.append(amount_line(text, booking.charge(site)))
        lines.append(amount_line("paid", booking.paid))
        lines.append(amount_line("due", booking.due(site)))
        return lines
    return run


def _report(first, last, *form):
    first, last = parse_date(first), parse_date(last)
    if form not in ((), ("csv",)):
        raise ValueError("wrong words after the dates")

    def run(office):
        if last < first:
            raise Refused("end before start")
        return report_lines(office.site, office.bookings, first, last, csv=bool(form))
    return run
