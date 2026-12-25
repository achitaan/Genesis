"""The command language: turns the words of a command into a call of the office."""

import re
from dataclasses import dataclass
from typing import Callable

from office import Office
from words import (BadForm, is_pitch, parse_amount, parse_date, parse_integer, parse_name,
                   split_blanks)


@dataclass
class Command:
    carry_out: Callable     # takes the Office, returns the lines to print
    changes_bookings: bool


def parse_command(words):
    """Return the Command for the words; raise BadForm for a usage error."""
    if not words or words[0] not in _COMMANDS:
        raise BadForm("no or unknown command")
    parse_arguments, method, changes_bookings = _COMMANDS[words[0]]
    arguments = parse_arguments(words[1:])
    return Command(lambda office: method(office, *arguments), changes_bookings)


def split_command_line(line):
    """The words of a line of a run; a word in double quotes may contain blanks."""
    words = []
    rest = line.strip(" \t")
    while rest:
        match = re.match(r'"([^"]*)"(?:[ \t]+|\Z)|([^" \t][^ \t]*)(?:[ \t]+|\Z)', rest)
        if not match:
            raise BadForm(line)
        words.append(match[2] if match[1] is None else match[1])
        rest = rest[match.end():]
    return words


def is_skipped(line):
    return line.startswith("#") or not split_blanks(line)


def _count_words(words, least, most=None):
    if len(words) < least or most is not None and len(words) > most:
        raise BadForm("wrong number of words")


def _parse_extras(words):
    extras = []
    for word in words:
        name, colon, count = word.partition(":")
        extras.append((parse_name(name), parse_integer(count) if colon else 1))
    if len({name for name, _ in extras}) < len(extras):
        raise BadForm("an extra is given twice")
    return extras


def _stay_arguments(words):
    arrival, departure, guests, *extras = words
    return (parse_date(arrival), parse_date(departure), parse_integer(guests),
            _parse_extras(extras))


def _quote_arguments(words):
    _count_words(words, 4)
    return parse_name(words[0]), *_stay_arguments(words[1:])


def _book_arguments(words):
    _count_words(words, 5)
    guest, place = words[:2]
    if not guest or "|" in guest or "\n" in guest:
        raise BadForm("not a guest")
    if not is_pitch(place):
        parse_name(place)
    return guest, place, *_stay_arguments(words[2:])


def _cancel_arguments(words):
    _count_words(words, 2, 2)
    return parse_integer(words[0]), parse_date(words[1])


def _pay_arguments(words):
    _count_words(words, 2, 2)
    return parse_integer(words[0]), parse_amount(words[1])


def _invoice_arguments(words):
    _count_words(words, 1, 1)
    return (parse_integer(words[0]),)


def _report_arguments(words):
    _count_words(words, 2, 3)
    if words[2:] not in ([], ["csv"]):
        raise BadForm(words[2])
    return parse_date(words[0]), parse_date(words[1]), len(words) == 3


_COMMANDS = {   # name -> parser of the arguments, method, whether it changes the bookings
    "quote": (_quote_arguments, Office.quote, False),
    "book": (_book_arguments, Office.book, True),
    "cancel": (_cancel_arguments, Office.cancel, True),
    "pay": (_pay_arguments, Office.pay, True),
    "invoice": (_invoice_arguments, Office.invoice, False),
    "report": (_report_arguments, Office.report, False),
}
