"""Occupancy and income for a range of nights."""
import allocation


def percent(sold, offered):
    if not offered:
        return "-"
    tenths = (sold * 2000 + offered) // (2 * offered)
    return "%d.%d" % divmod(tenths, 10)


def table(site, entries, first, last):
    """Rows of cells; first and last night are both included."""
    a, b = first.toordinal(), last.toordinal()
    in_season = sum(max(0, min(b, end) - max(a, start) + 1) for start, end, _ in site.periods)
    sold = dict.fromkeys(site.categories, 0)
    income = dict.fromkeys(site.categories, 0)
    for pitch, nights in allocation.taken_nights(entries).items():
        name = site.pitches[pitch]
        for night in nights:
            if first <= night <= last:
                sold[name] += 1
                income[name] += site.categories[name].prices[site.season_of(night)]
    rows = []
    for name, category in site.categories.items():
        rows.append((name, len(category.pitches) * in_season, sold[name], income[name]))
    rows.append(("total",) + tuple(sum(row[i] for row in rows) for i in (1, 2, 3)))
    return rows


def lines(site, entries, first, last, csv):
    cells = [["category", "offered", "sold", "percent", "income"]]
    for name, offered, sold, income in table(site, entries, first, last):
        cells.append([name, str(offered), str(sold), percent(sold, offered),
                      "%d.%02d" % divmod(income, 100)])
    if csv:
        return [",".join(row) for row in cells]
    return [row[0].ljust(14) + "".join(c.rjust(10) for c in row[1:]) for row in cells]
