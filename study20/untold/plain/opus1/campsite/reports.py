"""The occupancy report."""

from words import format_money

HEADINGS = ["category", "offered", "sold", "percent", "income"]


def report_lines(site, bookings, first, last, csv):
    """The report for the nights from first up to and including last."""
    season_nights = sum(max(0, min(last, p.last) - max(first, p.first) + 1)
                        for p in site.periods)
    figures = {name: [season_nights * len(site.pitches_of(name)), 0, 0]
               for name in site.categories}
    for booking in bookings.active():
        category = booking.category(site)
        row = figures[category]
        for night in range(max(first, booking.stay.arrival),
                           min(last + 1, booking.stay.departure)):
            row[1] += 1
            row[2] += site.price_of(category, night)

    rows = [HEADINGS]
    rows += [_row(name, *numbers) for name, numbers in figures.items()]
    rows.append(_row("total", *(sum(row[i] for row in figures.values()) for i in range(3))))
    if csv:
        return [",".join(row) for row in rows]
    return ["%-14s" % row[0] + "".join("%10s" % cell for cell in row[1:]) for row in rows]


def _row(name, offered, sold, income):
    return [name, str(offered), str(sold), _percentage(sold, offered), format_money(income)]


def _percentage(part, whole):
    if not whole:
        return "-"
    tenths = (part * 2000 + whole) // (2 * whole)
    return "%d.%d" % divmod(tenths, 10)
