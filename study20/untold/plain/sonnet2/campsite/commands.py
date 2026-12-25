"""The commands: reading their words and carrying them out."""
import words
from availability import choose_pitch
from errors import BadWord, Refused, UsageError
from pricing import Stay, amount_line, price_stay
from report import report_lines
from store import Booking


class Command:
    name = ""
    changes = False


def _extras(args):
    extras = []
    for word in args:
        extra, colon, count = word.partition(":")
        extras.append((words.name(extra), words.integer(count) if colon else 1))
    if len({name for name, _ in extras}) != len(extras):
        raise BadWord("extra given twice")
    return extras


def _stay_words(args):
    start, end = words.date(args[0]), words.date(args[1])
    return start, end, words.integer(args[2]), _extras(args[3:])


def _existing(bookings, number):
    booking = bookings.get(number)
    if booking is None:
        raise Refused("no booking %d" % number)
    return booking


def _stay_of(site, booking):
    return Stay(site.pitches[booking.pitch], booking.start, booking.end,
                booking.guests, booking.extras)


def _fee(site, booking, day):
    """(percent, fee) for cancelling on day."""
    ahead = (booking.start - day).days
    reached = [d for d in site.cancel_fees if d <= ahead]
    percent = site.cancel_fees[max(reached)] if reached else 100
    return percent, words.part_of(price_stay(site, _stay_of(site, booking)).total, percent)


def _owed(site, booking):
    if booking.cancelled:
        return _fee(site, booking, booking.cancelled)[1]
    return price_stay(site, _stay_of(site, booking)).total


class Quote(Command):
    name = "quote"

    def __init__(self, args):
        if len(args) < 4:
            raise UsageError()
        self.category = words.name(args[0])
        self.start, self.end, self.guests, self.extras = _stay_words(args[1:])

    def execute(self, site, bookings):
        if self.category not in site.categories:
            raise Refused("unknown category %s" % self.category)
        stay = Stay(self.category, self.start, self.end, self.guests, self.extras)
        print("\n".join(price_stay(site, stay).lines))


class Book(Command):
    name = "book"
    changes = True

    def __init__(self, args):
        if len(args) < 5:
            raise UsageError()
        self.guest, self.place = args[0], args[1]
        if not self.guest or "|" in self.guest or "\n" in self.guest:
            raise BadWord(self.guest)
        self.is_pitch = self.place[:1].isupper()
        (words.pitch if self.is_pitch else words.name)(self.place)
        self.start, self.end, self.guests, self.extras = _stay_words(args[2:])

    def execute(self, site, bookings):
        if self.is_pitch:
            if self.place not in site.pitches:
                raise Refused("unknown pitch %s" % self.place)
            category, candidates = site.pitches[self.place], [self.place]
        else:
            if self.place not in site.categories:
                raise Refused("unknown category %s" % self.place)
            category, candidates = self.place, site.categories[self.place].pitches
        stay = Stay(category, self.start, self.end, self.guests, self.extras)
        price = price_stay(site, stay)
        pitch = choose_pitch(site, bookings, candidates, self.start, self.end)
        if pitch is None:
            raise Refused("no free pitch")
        booking = Booking(bookings.next_number(), self.guest, pitch, self.start, self.end,
                          self.guests, self.extras)
        bookings.add(booking)
        print("booking %d: %s, total %s" % (booking.number, pitch, words.money(price.total)))


class Cancel(Command):
    name = "cancel"
    changes = True

    def __init__(self, args):
        if len(args) != 2:
            raise UsageError()
        self.number, self.day = words.integer(args[0]), words.date(args[1])

    def execute(self, site, bookings):
        booking = _existing(bookings, self.number)
        if booking.cancelled:
            raise Refused("booking %d is cancelled" % self.number)
        if self.day > booking.start:
            raise Refused("too late")
        fee = _fee(site, booking, self.day)[1]
        booking.cancelled = self.day
        print("booking %d: cancelled, fee %s" % (self.number, words.money(fee)))


class Pay(Command):
    name = "pay"
    changes = True

    def __init__(self, args):
        if len(args) != 2:
            raise UsageError()
        self.number, self.amount = words.integer(args[0]), words.amount(args[1])

    def execute(self, site, bookings):
        booking = _existing(bookings, self.number)
        booking.paid += self.amount
        print("booking %d: paid %s, due %s" % (
            self.number, words.money(booking.paid),
            words.money(_owed(site, booking) - booking.paid)))


class Invoice(Command):
    name = "invoice"

    def __init__(self, args):
        if len(args) != 1:
            raise UsageError()
        self.number = words.integer(args[0])

    def execute(self, site, bookings):
        booking = _existing(bookings, self.number)
        lines = ["invoice %d: %s, %s" % (booking.number, booking.guest, booking.pitch)]
        lines += price_stay(site, _stay_of(site, booking)).lines
        if booking.cancelled:
            percent, fee = _fee(site, booking, booking.cancelled)
            lines.append(amount_line("cancelled %s, %d%%" % (booking.cancelled.isoformat(), percent),
                                     words.money(fee)))
        lines.append(amount_line("paid", words.money(booking.paid)))
        lines.append(amount_line("due", words.money(_owed(site, booking) - booking.paid)))
        print("\n".join(lines))


class Report(Command):
    name = "report"

    def __init__(self, args):
        if len(args) not in (2, 3) or args[2:] not in ([], ["csv"]):
            raise UsageError()
        self.start, self.end = words.date(args[0]), words.date(args[1])
        self.csv = len(args) == 3

    def execute(self, site, bookings):
        if self.end < self.start:
            raise Refused("end before start")
        print("\n".join(report_lines(site, bookings, self.start, self.end, self.csv)))


class Run(Command):
    name = "run"

    def __init__(self, args):
        if len(args) != 1:
            raise UsageError()
        try:
            with open(args[0], encoding="utf-8", errors="surrogateescape") as handle:
                self.lines = handle.read().split("\n")
        except (OSError, ValueError):
            raise UsageError()


COMMANDS = {c.name: c for c in (Quote, Book, Cancel, Pay, Invoice, Report, Run)}


def parse_command(args, allow_run=False):
    if not args or args[0] not in COMMANDS or (args[0] == "run" and not allow_run):
        raise UsageError()
    try:
        return COMMANDS[args[0]](args[1:])
    except BadWord:
        raise UsageError()


def split_line(line):
    """The words of a line of a run; "..." is one word."""
    result, position = [], 0
    while position < len(line):
        if line[position].isspace():
            position += 1
            continue
        if line[position] == '"':
            close = line.find('"', position + 1)
            if close < 0 or (close + 1 < len(line) and not line[close + 1].isspace()):
                raise UsageError()
            result.append(line[position + 1:close])
            position = close + 1
        else:
            start = position
            while position < len(line) and not line[position].isspace():
                position += 1
            result.append(line[start:position])
    return result


def parse_script_line(line):
    return parse_command(split_line(line))
