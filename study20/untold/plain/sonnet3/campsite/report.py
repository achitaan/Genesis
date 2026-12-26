"""The occupancy report."""
import forms


def rows(site, all_bookings, first, last):
    """The heading and one row per category, then the total."""
    season_nights = sum(max(0, min(b, last) - max(a, first) + 1)
                        for a, b, _ in site.periods)
    figures = {name: [0, 0, 0] for name in site.categories}  # offered, sold, income
    for category in site.pitches.values():
        figures[category][0] += season_nights
    for booking in all_bookings.values():
        if booking.cancelled is not None:
            continue
        category = site.pitches[booking.pitch]
        for night in range(max(booking.start, first), min(booking.end, last + 1)):
            figures[category][1] += 1
            figures[category][2] += site.prices[category, site.season_of(night)]
    total = [sum(values[i] for values in figures.values()) for i in range(3)]
    table = [["category", "offered", "sold", "percent", "income"]]
    for name, (offered, sold, income) in list(figures.items()) + [("total", total)]:
        percent = "-"
        if offered:
            percent = "%d.%d" % divmod((sold * 2000 + offered) // (2 * offered), 10)
        table.append([name, str(offered), str(sold), percent, forms.money(income)])
    return table


def lines(table, as_csv):
    if as_csv:
        return [",".join(row) for row in table]
    return [row[0].ljust(14) + "".join(cell.rjust(10) for cell in row[1:])
            for row in table]
