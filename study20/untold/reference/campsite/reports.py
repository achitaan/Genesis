"""Everything that is printed as a table."""

from model import ONE_DAY, days_between
from words import format_money


def amount_line(text, amount):
    return f"  {text:<28}{amount:>10}"


def stay_lines(category, stay, price):
    head = (f"{stay.arrival} to {stay.departure}, nights: {stay.nights}, "
            f"{category.name}, guests: {stay.guests}")
    lines = [amount_line(item.text, "-" * item.deducted + format_money(item.cents))
             for item in price.items]
    return [head, *lines, amount_line("total", format_money(price.total))]


def report_rows(site, occupancy, first, last):
    """Return the cells of the report, all as text."""
    seasons = {day: site.season_of(day) for day in days_between(first, last + ONE_DAY)}
    open_nights = sum(1 for season in seasons.values() if season)
    figures = []
    for category in site.categories.values():
        sold = [category.prices[season.name] for day, season in seasons.items()
                for pitch in category.pitches if occupancy.booking_on(pitch, day)]
        figures.append((category.name, open_nights * len(category.pitches),
                        len(sold), sum(sold)))
    figures.append(("total", *(sum(row[i] for row in figures) for i in (1, 2, 3))))
    rows = [("category", "offered", "sold", "percent", "income")]
    for name, offered, sold, income in figures:
        rows.append((name, str(offered), str(sold), _percent(sold, offered),
                     format_money(income)))
    return rows


def _percent(sold, offered):
    if not offered:
        return "-"
    tenths = (2000 * sold + offered) // (2 * offered)
    return f"{tenths // 10}.{tenths % 10}"


def text_table(rows):
    return [f"{row[0]:<14}" + "".join(f"{cell:>10}" for cell in row[1:]) for row in rows]


def csv_table(rows):
    return [",".join(row) for row in rows]
