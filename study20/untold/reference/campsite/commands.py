"""The commands: parsing their words, checking them, carrying them out.

parse_command turns words into a function that is then called with the Office,
so that all usage errors are found before anything is done.
"""

import re

import reports
from model import Booking, Stay
from occupancy import Occupancy
from pricing import price_stay
from words import (NAME, WordError, format_money, parse_amount, parse_date, parse_integer,
                   parse_name, parse_pitch, part_of)

SCRIPT_WORD = re.compile(r'\s*(?:"([^"]*)"(?=\s|$)|([^"\s]\S*))')


class Failure(Exception):
    """A command that fails; output is what was printed before."""

    def __init__(self, text, output=()):
        super().__init__(text)
        self.output = output


class Refused(Failure):
    pass


class UsageError(Failure):
    pass


class Office:
    """The site with its bookings, and the output of the commands so far."""

    def __init__(self, site, bookings):
        self.site = site
        self.bookings = bookings
        self.output = []
        self.changed = False

    def print(self, *lines):
        self.output += lines

    def booking(self, number):
        if number > len(self.bookings):
            raise Refused(f"refused: no booking {number}")
        return self.bookings[number - 1]

    def occupancy(self):
        return Occupancy(self.site, self.bookings)

    def price(self, booking):
        return price_stay(self.site, self.site.pitches[booking.pitch], booking.stay)

    def fee(self, booking):
        """Return the percentage and the amount for a cancelled booking."""
        percent = self.site.cancel_percent((booking.stay.arrival - booking.cancelled).days)
        return percent, part_of(self.price(booking).total, percent)

    def due(self, booking):
        owed = self.fee(booking)[1] if booking.cancelled else self.price(booking).total
        return owed - booking.paid


def check_stay(site, category, stay):
    for name in stay.extras:
        if name not in site.extras:
            raise Refused(f"refused: unknown extra {name}")
    if stay.departure <= stay.arrival:
        raise Refused("refused: departure must be after arrival")
    for day in stay.days():
        season = site.season_of(day)
        if not season or season.name not in category.prices:
            raise Refused(f"refused: not bookable on {day}")
    if stay.guests > category.most:
        raise Refused(f"refused: at most {category.most} guests")


def parse_stay(arrival, departure, guests, extras):
    counts = {}
    for word in extras:
        name, colon, count = word.partition(":")
        if parse_name(name) in counts:
            raise WordError(word)
        counts[name] = parse_integer(count) if colon else 1
    return Stay(parse_date(arrival), parse_date(departure), parse_integer(guests), counts)


# Each function below takes the words of a command and returns the action.

def quote(category, arrival, departure, guests, *extras):
    name = parse_name(category)
    stay = parse_stay(arrival, departure, guests, extras)

    def action(office):
        category = office.site.categories.get(name)
        if not category:
            raise Refused(f"refused: unknown category {name}")
        check_stay(office.site, category, stay)
        price = price_stay(office.site, category, stay)
        office.print(*reports.stay_lines(category, stay, price))
    return action


def book(guest, place, arrival, departure, guests, *extras):
    if not guest or "|" in guest:
        raise WordError(guest)
    by_category = NAME.fullmatch(place)
    if not by_category:
        parse_pitch(place)
    stay = parse_stay(arrival, departure, guests, extras)

    def action(office):
        site = office.site
        category = (site.categories if by_category else site.pitches).get(place)
        if not category:
            kind = "category" if by_category else "pitch"
            raise Refused(f"refused: unknown {kind} {place}")
        check_stay(site, category, stay)
        candidates = category.pitches if by_category else [place]
        pitch = office.occupancy().best_pitch(candidates, stay)
        if not pitch:
            raise Refused("refused: no free pitch")
        booking = Booking(len(office.bookings) + 1, guest, pitch, stay)
        office.bookings.append(booking)
        office.changed = True
        total = format_money(office.price(booking).total)
        office.print(f"booking {booking.number}: {pitch}, total {total}")
    return action


def cancel(number, day):
    number, day = parse_integer(number), parse_date(day)

    def action(office):
        booking = office.booking(number)
        if booking.cancelled:
            raise Refused(f"refused: booking {number} is cancelled")
        if day > booking.stay.arrival:
            raise Refused("refused: too late")
        booking.cancelled = day
        office.changed = True
        fee = format_money(office.fee(booking)[1])
        office.print(f"booking {number}: cancelled, fee {fee}")
    return action


def pay(number, amount):
    number, amount = parse_integer(number), parse_amount(amount)

    def action(office):
        booking = office.booking(number)
        booking.paid += amount
        office.changed = True
        office.print(f"booking {number}: paid {format_money(booking.paid)}, "
                     f"due {format_money(office.due(booking))}")
    return action


def invoice(number):
    number = parse_integer(number)

    def action(office):
        booking = office.booking(number)
        category = office.site.pitches[booking.pitch]
        office.print(f"invoice {number}: {booking.guest}, {booking.pitch}")
        office.print(*reports.stay_lines(category, booking.stay, office.price(booking)))
        if booking.cancelled:
            percent, fee = office.fee(booking)
            office.print(reports.amount_line(f"cancelled {booking.cancelled}, {percent}%",
                                             format_money(fee)))
        office.print(reports.amount_line("paid", format_money(booking.paid)),
                     reports.amount_line("due", format_money(office.due(booking))))
    return action


def report(first, last, *form):
    first, last = parse_date(first), parse_date(last)
    if form not in ((), ("csv",)):
        raise WordError(" ".join(form))
    layout = reports.csv_table if form else reports.text_table

    def action(office):
        if last < first:
            raise Refused("refused: end before start")
        rows = reports.report_rows(office.site, office.occupancy(), first, last)
        office.print(*layout(rows))
    return action


def run(path):
    try:
        with open(path, encoding="ascii") as file:
            lines = file.read().split("\n")
    except OSError as error:
        raise WordError(path) from error

    def action(office):
        for number, line in enumerate(lines, 1):
            if not line.strip() or line.startswith("#"):
                continue
            try:
                parse_command(split_words(line), SCRIPT_COMMANDS)(office)
            except Refused as error:
                raise Refused(f"line {number}: {error}", office.output) from None
            except UsageError:
                message = f"line {number}: not understood"
                raise UsageError("", [*office.output, message]) from None
    return action


SCRIPT_COMMANDS = {"quote": quote, "book": book, "cancel": cancel, "pay": pay,
                   "invoice": invoice, "report": report}
COMMANDS = {**SCRIPT_COMMANDS, "run": run}


def split_words(line):
    """Split a line of a run file into words; quotes hold blanks together."""
    words, position = [], 0
    line = line.rstrip()
    while position < len(line):
        match = SCRIPT_WORD.match(line, position)
        if not match:
            raise UsageError("quote without an end")
        words.append(match[2] if match[1] is None else match[1])
        position = match.end()
    return words


def parse_command(words, commands=None):
    """Return the action of a command, a function of the Office."""
    commands = commands or COMMANDS
    if not words or words[0] not in commands:
        raise UsageError("unknown command")
    try:
        return commands[words[0]](*words[1:])
    except (WordError, TypeError) as error:  # TypeError: wrong number of words
        raise UsageError(str(error)) from None
