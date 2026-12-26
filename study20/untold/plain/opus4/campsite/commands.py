"""Commands: from words to calls of the office's methods."""
from collections import namedtuple

from errors import UsageError
from words import (is_pitch, parse_amount, parse_date, parse_integer, parse_name,
                   split_blanks)

# action takes the Office and returns the lines to print
Command = namedtuple("Command", "action changes_bookings")


def parse_command(words):
    """The Command for the words; raises UsageError. Does not know "run"."""
    if not words or words[0] not in COMMANDS:
        raise UsageError()
    parse, method, changes = COMMANDS[words[0]]
    try:
        args = parse(words[1:])
    except ValueError:
        raise UsageError()
    return Command(lambda office: getattr(office, method)(*args), changes)


def split_words(line):
    """The words of a line in a run file; raises UsageError for bad quotes."""
    words = []
    rest = line.strip(" \t")
    while rest:
        if rest.startswith('"'):
            word, quote, rest = rest[1:].partition('"')
            if not quote or rest and rest[0] not in " \t":
                raise UsageError()
            words.append(word)
        else:
            word = split_blanks(rest)[0]
            words.append(word)
            rest = rest[len(word):]
        rest = rest.lstrip(" \t")
    return words


def _parse_quote(args):
    category, *stay = args
    return [parse_name(category)] + _parse_stay(stay)


def _parse_book(args):
    guest, place, *stay = args
    if not guest or "|" in guest or "\n" in guest:
        raise ValueError(guest)
    if not is_pitch(place):
        parse_name(place)
    return [guest, place] + _parse_stay(stay)


def _parse_stay(args):
    first, end, guests, *extras = args
    return [parse_date(first), parse_date(end), parse_integer(guests),
            _parse_extras(extras)]


def _parse_extras(words):
    extras = {}
    for word in words:
        name, colon, count = word.partition(":")
        if parse_name(name) in extras:
            raise ValueError(word)
        extras[name] = parse_integer(count) if colon else 1
    return list(extras.items())


def _parse_cancel(args):
    number, day = args
    return parse_integer(number), parse_date(day)


def _parse_pay(args):
    number, amount = args
    return parse_integer(number), parse_amount(amount)


def _parse_invoice(args):
    number, = args
    return [parse_integer(number)]


def _parse_report(args):
    first, last, *form = args
    if form not in ([], ["csv"]):
        raise ValueError(form)
    return parse_date(first), parse_date(last), bool(form)


# word: (parser of its arguments, method of Office, does it change bookings)
COMMANDS = {
    "quote": (_parse_quote, "quote", False),
    "book": (_parse_book, "book", True),
    "cancel": (_parse_cancel, "cancel", True),
    "pay": (_parse_pay, "pay", True),
    "invoice": (_parse_invoice, "invoice", False),
    "report": (_parse_report, "report", False),
}
