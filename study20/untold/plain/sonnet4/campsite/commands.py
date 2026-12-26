"""The commands: the forms of their words and what they do.

parse() checks the words and returns a function of a Session. Such a function
returns the printed lines or raises Refused.
"""
import allocation
import bookings
import forms
import pricing
import report
from errors import Refused, Usage


class Session:
    def __init__(self, site):
        self.site = site
        self.bookings = bookings.load()
        self.changed = False

    def booking(self, number):
        if number not in self.bookings:
            raise Refused('no booking %d' % number)
        return self.bookings[number]


def require(result):
    if result is None or result is False:
        raise Usage()
    return result


def parse_extras(words):
    extras = []
    for word in words:
        name, colon, count = word.partition(':')
        require(forms.is_name(name) and all(name != other for other, _ in extras))
        extras.append((name, require(forms.integer(count)) if colon else 1))
    return extras


def parse_stay(words):
    """FROM TO GUESTS [EXTRA...]"""
    require(len(words) >= 3)
    return (require(forms.date(words[0])), require(forms.date(words[1])),
            require(forms.integer(words[2])), parse_extras(words[3:]))


def quote(words):
    require(len(words) >= 4)
    name = words[0]
    require(forms.is_name(name))
    start, end, guests, extras = parse_stay(words[1:])

    def run(session):
        site = session.site
        if name not in site.categories:
            raise Refused('unknown category ' + name)
        stay = pricing.check_stay(site, name, start, end, guests, extras)
        return pricing.price(site, stay)[1]
    return run


def book(words):
    require(len(words) >= 5)
    guest, place = words[0], words[1]
    require(guest and not set(guest) & {'|', '\n'})
    require(forms.is_name(place) or forms.is_pitch(place))
    start, end, guests, extras = parse_stay(words[2:])

    def run(session):
        site = session.site
        if forms.is_pitch(place):
            if place not in site.pitches:
                raise Refused('unknown pitch ' + place)
            category, pitches = site.pitches[place], [place]
        else:
            if place not in site.categories:
                raise Refused('unknown category ' + place)
            category = place
            pitches = [p for p, c in site.pitches.items() if c == place]
        stay = pricing.check_stay(site, category, start, end, guests, extras)
        pitch = allocation.choose(site, session.bookings, pitches, start, end)
        if pitch is None:
            raise Refused('no free pitch')
        number = max(session.bookings, default=0) + 1
        session.bookings[number] = bookings.Booking(
            number, guest, pitch, start, end, guests, extras)
        session.changed = True
        total = pricing.price(site, stay)[0]
        return ['booking %d: %s, total %s' % (number, pitch, forms.money(total))]
    return run


def cancel(words):
    require(len(words) == 2)
    number, day = require(forms.integer(words[0])), require(forms.date(words[1]))

    def run(session):
        booking = session.booking(number)
        if booking.cancelled is not None:
            raise Refused('booking %d is cancelled' % number)
        if day > booking.start:
            raise Refused('too late')
        booking.cancelled = day
        session.changed = True
        fee = booking.fee(session.site)
        return ['booking %d: cancelled, fee %s' % (number, forms.money(fee))]
    return run


def pay(words):
    require(len(words) == 2)
    number, cents = require(forms.integer(words[0])), require(forms.amount(words[1]))

    def run(session):
        booking = session.booking(number)
        booking.paid += cents
        session.changed = True
        return ['booking %d: paid %s, due %s' % (
            number, forms.money(booking.paid), forms.money(booking.due(session.site)))]
    return run


def invoice(words):
    require(len(words) == 1)
    number = require(forms.integer(words[0]))

    def run(session):
        site = session.site
        booking = session.booking(number)
        lines = ['invoice %d: %s, %s' % (number, booking.guest, booking.pitch)]
        lines += pricing.price(site, booking.stay(site))[1]
        if booking.cancelled is not None:
            text = 'cancelled %s, %d%%' % (forms.show_date(booking.cancelled),
                                           booking.fee_percent(site))
            lines.append(forms.amount_line(text, forms.money(booking.fee(site))))
        lines.append(forms.amount_line('paid', forms.money(booking.paid)))
        lines.append(forms.amount_line('due', forms.money(booking.due(site))))
        return lines
    return run


def occupancy(words):
    require(len(words) == 2 or (len(words) == 3 and words[2] == 'csv'))
    first, last = require(forms.date(words[0])), require(forms.date(words[1]))
    csv = len(words) == 3

    def run(session):
        if last < first:
            raise Refused('end before start')
        found = report.rows(session.site, session.bookings, first, last)
        found.append(('total', *(sum(row[i] for row in found) for i in (1, 2, 3))))
        table = [('category', 'offered', 'sold', 'percent', 'income')]
        for name, offered, sold, income in found:
            table.append((name, str(offered), str(sold),
                          report.percent_text(sold, offered), forms.money(income)))
        if csv:
            return [','.join(row) for row in table]
        return ['%-14s%10s%10s%10s%10s' % row for row in table]
    return run


COMMANDS = {'quote': quote, 'book': book, 'cancel': cancel, 'pay': pay,
            'invoice': invoice, 'report': occupancy}


def parse(words):
    require(bool(words) and words[0] in COMMANDS)
    return COMMANDS[words[0]](words[1:])
