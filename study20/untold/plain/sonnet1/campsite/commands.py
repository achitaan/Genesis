"""The commands. parse() checks the words; the result carries out the command."""
import re
from functools import partial

import allocation
import bookings
import forms
import pricing
import report
from pricing import Refused

WRITING = ("book", "cancel", "pay")


class UsageError(Exception):
    pass


def extras_of(words):
    extras = []
    for word in words:
        match = forms.matched(r"(%s)(?::(%s))?" % (forms.NAME, forms.INTEGER), word)
        if any(name == match[1] for name, _ in extras):
            raise UsageError("extra given twice")
        extras.append((match[1], int(match[2] or 1)))
    return extras


def find(entries, number):
    if number not in entries:
        raise Refused("no booking %d" % number)
    return entries[number]


def quote(stay, site, entries):
    pricing.check(site, stay)
    return pricing.quote_text(stay, pricing.price(site, stay))


def book(guest, place, start, end, guests, extras, site, entries):
    if place[0].isupper():
        if place not in site.pitches:
            raise Refused("unknown pitch %s" % place)
        category, candidates = site.pitches[place], [place]
    else:
        if place not in site.categories:
            raise Refused("unknown category %s" % place)
        category, candidates = place, site.categories[place].pitches
    stay = pricing.Stay(category, start, end, guests, extras)
    pricing.check(site, stay)
    pitch = allocation.choose(site, entries, stay, candidates)
    if pitch is None:
        raise Refused("no free pitch")
    number = max(entries, default=0) + 1
    entries[number] = bookings.Booking(number, guest, pitch, start, end, guests, extras)
    total = pricing.price(site, stay).total
    return ["booking %d: %s, total %s" % (number, pitch, forms.money(total))]


def cancel(number, day, site, entries):
    entry = find(entries, number)
    if entry.cancelled is not None:
        raise Refused("booking %d is cancelled" % number)
    if day > entry.start:
        raise Refused("too late")
    entry.cancelled = day
    return ["booking %d: cancelled, fee %s" % (number, forms.money(entry.owed(site)))]


def pay(number, value, site, entries):
    entry = find(entries, number)
    entry.paid += value
    return ["booking %d: paid %s, due %s" % (
        number, forms.money(entry.paid), forms.money(entry.owed(site) - entry.paid))]


def invoice(number, site, entries):
    entry = find(entries, number)
    stay = entry.stay(site)
    lines = ["invoice %d: %s, %s" % (number, entry.guest, entry.pitch)]
    lines += pricing.quote_text(stay, pricing.price(site, stay))
    owed = entry.owed(site)
    if entry.cancelled is not None:
        text = "cancelled %s, %d%%" % (entry.cancelled.isoformat(),
                                        entry.fee_percent(site, entry.cancelled))
        lines.append(pricing.amount_line(text, owed))
    lines.append(pricing.amount_line("paid", entry.paid))
    lines.append(pricing.amount_line("due", owed - entry.paid))
    return lines


def show_report(first, last, csv, site, entries):
    if last < first:
        raise Refused("end before start")
    return report.lines(site, entries, first, last, csv)


def parse(words):
    """words of one command (not run) -> (name, action(site, entries) -> lines)."""
    if not words:
        raise UsageError("no command")
    command, args = words[0], words[1:]
    try:
        if command == "quote" and len(args) >= 4:
            stay = pricing.Stay(forms.name(args[0]), forms.date(args[1]), forms.date(args[2]),
                                forms.integer(args[3]), extras_of(args[4:]))
            return command, partial(quote, stay)
        if command == "book" and len(args) >= 5:
            guest, place = args[0], args[1]
            if not guest or re.search(r"[|\r\n]", guest):
                raise UsageError("bad guest")
            forms.matched("%s|%s" % (forms.NAME, forms.PITCH), place)
            return command, partial(book, guest, place, forms.date(args[2]), forms.date(args[3]),
                                    forms.integer(args[4]), extras_of(args[5:]))
        if command == "cancel" and len(args) == 2:
            return command, partial(cancel, forms.integer(args[0]), forms.date(args[1]))
        if command == "pay" and len(args) == 2:
            return command, partial(pay, forms.integer(args[0]), forms.amount(args[1]))
        if command == "invoice" and len(args) == 1:
            return command, partial(invoice, forms.integer(args[0]))
        if command == "report" and (len(args) == 2 or (len(args) == 3 and args[2] == "csv")):
            return command, partial(show_report, forms.date(args[0]), forms.date(args[1]),
                                    len(args) == 3)
    except (forms.BadWord, ValueError):
        raise UsageError("bad word")
    raise UsageError("unknown command or wrong number of words")
