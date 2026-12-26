"""The commands: first their words are read, then they are carried out.

parse() turns the words of a command into a function of (site, bookings)
that returns the lines to print; so usage errors come before everything else.
"""
import bookings
import forms
import pricing
import report
from errors import Refused, UsageError

CHANGING = ("book", "cancel", "pay")


def parse_extras(words):
    extras = []
    for word in words:
        name, colon, count = word.partition(":")
        forms.check(forms.NAME, name)
        if any(name == other for other, _ in extras):
            raise UsageError("extra given twice")
        extras.append((name, forms.integer(count) if colon else 1))
    return extras


def find(all_bookings, number):
    if number not in all_bookings:
        raise Refused("no booking %d" % number)
    return all_bookings[number]


def quote(category, start, end, guests, *extras):
    forms.check(forms.NAME, category)
    start, end = forms.date(start), forms.date(end)
    guests, extras = forms.integer(guests), parse_extras(extras)

    def run(site, all_bookings):
        return pricing.Stay(site, category, start, end, guests, extras).description()
    return run


def book(guest, place, start, end, guests, *extras):
    if not guest or "|" in guest or "\n" in guest or "\r" in guest:
        raise UsageError("bad guest")
    is_pitch = bool(forms.PITCH.match(place))
    if not is_pitch:
        forms.check(forms.NAME, place)
    start, end = forms.date(start), forms.date(end)
    guests, extras = forms.integer(guests), parse_extras(extras)

    def run(site, all_bookings):
        if is_pitch:
            if place not in site.pitches:
                raise Refused("unknown pitch %s" % place)
            category, candidates = site.pitches[place], [place]
        else:
            if place not in site.categories:
                raise Refused("unknown category %s" % place)
            category = place
            candidates = [p for p, c in site.pitches.items() if c == place]
        stay = pricing.Stay(site, category, start, end, guests, extras)
        pitch = bookings.free_pitch(site, all_bookings, candidates, start, end)
        if pitch is None:
            raise Refused("no free pitch")
        number = max(all_bookings, default=0) + 1
        all_bookings[number] = bookings.Booking(number, guest, pitch, start, end,
                                                guests, extras)
        return ["booking %d: %s, total %s" % (number, pitch, forms.money(stay.total))]
    return run


def cancel(number, day):
    number, day = forms.integer(number), forms.date(day)

    def run(site, all_bookings):
        booking = find(all_bookings, number)
        if booking.cancelled is not None:
            raise Refused("booking %d is cancelled" % number)
        if day > booking.start:
            raise Refused("too late")
        booking.cancelled = day
        return ["booking %d: cancelled, fee %s" % (number, forms.money(booking.fee(site)))]
    return run


def pay(number, amount):
    number, amount = forms.integer(number), forms.cents(amount)

    def run(site, all_bookings):
        booking = find(all_bookings, number)
        booking.paid += amount
        return ["booking %d: paid %s, due %s" % (
            number, forms.money(booking.paid), forms.money(booking.due(site)))]
    return run


def invoice(number):
    number = forms.integer(number)

    def run(site, all_bookings):
        booking = find(all_bookings, number)
        lines = ["invoice %d: %s, %s" % (number, booking.guest, booking.pitch)]
        lines += booking.stay(site).description()
        if booking.cancelled is not None:
            text = "cancelled %s, %d%%" % (forms.show_date(booking.cancelled),
                                           booking.cancel_percent(site))
            lines.append(forms.amount_line(text, booking.fee(site)))
        lines.append(forms.amount_line("paid", booking.paid))
        lines.append(forms.amount_line("due", booking.due(site)))
        return lines
    return run


def make_report(first, last, style=None):
    if style not in (None, "csv"):
        raise UsageError("unknown style")
    first, last = forms.date(first), forms.date(last)

    def run(site, all_bookings):
        if last < first:
            raise Refused("end before start")
        return report.lines(report.rows(site, all_bookings, first, last), style == "csv")
    return run


# name -> (function, fewest words, most words)
COMMANDS = {
    "quote": (quote, 4, None),
    "book": (book, 5, None),
    "cancel": (cancel, 2, 2),
    "pay": (pay, 2, 2),
    "invoice": (invoice, 1, 1),
    "report": (make_report, 2, 3),
}


def parse(words):
    if not words or words[0] not in COMMANDS:
        raise UsageError("unknown command")
    function, fewest, most = COMMANDS[words[0]]
    args = words[1:]
    if len(args) < fewest or (most is not None and len(args) > most):
        raise UsageError("wrong number of words")
    try:
        return function(*args)
    except ValueError:
        raise UsageError("a word does not have its form")
