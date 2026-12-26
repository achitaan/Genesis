"""The report on occupancy and income."""
from words import format_money

HEADINGS = ["category", "offered", "sold", "percent", "income"]


def report_lines(site, booking_list, first, end, as_csv):
    """The rows for the nights from first until before end."""
    open_nights = sum(max(0, min(period.last + 1, end) - max(period.first, first))
                      for period in site.periods)
    rows = [HEADINGS]
    totals = [0, 0, 0]
    for category in site.categories.values():
        offered = len(site.pitches_of(category.name)) * open_nights
        sold, income = _sales(site, booking_list, category, first, end)
        rows.append(_row(category.name, offered, sold, income))
        totals = [a + b for a, b in zip(totals, (offered, sold, income))]
    rows.append(_row("total", *totals))
    if as_csv:
        return [",".join(row) for row in rows]
    return [row[0].ljust(14) + "".join(cell.rjust(10) for cell in row[1:])
            for row in rows]


def _sales(site, booking_list, category, first, end):
    """Number of nights sold and their income."""
    sold = income = 0
    for booking in booking_list.active():
        if site.pitches[booking.pitch] != category.name:
            continue
        for night in range(max(first, booking.first), min(end, booking.end)):
            sold += 1
            income += category.prices[site.season_of(night)]
    return sold, income


def _row(name, offered, sold, income):
    percent = "-"
    if offered:
        tenths = (sold * 2000 + offered) // (2 * offered)  # half up
        percent = "%d.%d" % divmod(tenths, 10)
    return [name, str(offered), str(sold), percent, format_money(income)]
