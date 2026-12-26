"""Offered and sold nights and income, by category."""
import datetime

import words


def _tally(site, bookings, category, first, last):
    """(offered, sold, income) for the nights first..last (ordinals)."""
    nights = sum(max(0, min(b, last) - max(a, first) + 1) for a, b, _ in site.periods)
    offered = nights * len(site.categories[category].pitches)
    sold = income = 0
    for booking in bookings.entries.values():
        if booking.cancelled is not None or site.pitches.get(booking.pitch) != category:
            continue
        low = max(first, booking.start.toordinal())
        high = min(last, booking.end.toordinal() - 1)
        for ordinal in range(low, high + 1):
            season = site.season_of(datetime.date.fromordinal(ordinal))
            sold += 1
            income += site.prices.get((category, season), 0)
    return offered, sold, income


def _row(name, offered, sold, income):
    if offered:
        tenths = (sold * 2000 + offered) // (2 * offered)
        percent = "%d.%d" % divmod(tenths, 10)
    else:
        percent = "-"
    return [name, str(offered), str(sold), percent, words.money(income)]


def report_lines(site, bookings, start, end, csv):
    rows = [["category", "offered", "sold", "percent", "income"]]
    totals = [0, 0, 0]
    for category in site.categories:
        tally = _tally(site, bookings, category, start.toordinal(), end.toordinal())
        totals = [a + b for a, b in zip(totals, tally)]
        rows.append(_row(category, *tally))
    rows.append(_row("total", *totals))
    if csv:
        return [",".join(row) for row in rows]
    return [row[0].ljust(14) + "".join(cell.rjust(10) for cell in row[1:]) for row in rows]
