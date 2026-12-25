"""The report on nights offered and sold."""
from words import format_amount

HEADING = ["category", "offered", "sold", "percent", "income"]


def report_lines(site, bookings, first, last, as_csv):
    open_nights = site.open_nights(first, last)
    sums = {name: [len(category.pitches) * open_nights, 0, 0]
            for name, category in site.categories.items()}
    for booking in bookings.active():
        category = site.pitches[booking.pitch]
        row = sums[category.name]
        for night in range(max(first, booking.arrival), min(last + 1, booking.departure)):
            row[1] += 1
            row[2] += category.prices[site.season_of(night)]
    total = [sum(row[i] for row in sums.values()) for i in range(3)]
    rows = [HEADING] + [_cells(name, *row) for name, row in sums.items()]
    rows.append(_cells("total", *total))
    if as_csv:
        return [",".join(row) for row in rows]
    return [f"{row[0]:<14}" + "".join(f"{cell:>10}" for cell in row[1:]) for row in rows]


def _cells(name, offered, sold, income):
    percent = "-"
    if offered:
        tenths = (sold * 2000 + offered) // (2 * offered)
        percent = f"{tenths // 10}.{tenths % 10}"
    return [name, str(offered), str(sold), percent, format_amount(income)]
