"""Occupancy and income by category."""


def overlap(first, last, a, b):
    """The days that lie in both of two ranges with inclusive ends."""
    return range(max(first, a), min(last, b) + 1)


def percent_text(sold, offered):
    if not offered:
        return '-'
    tenths = (sold * 2000 + offered) // (2 * offered)
    return '%d.%d' % divmod(tenths, 10)


def rows(site, all_bookings, first, last):
    """(name, offered, sold, income) for each category."""
    open_nights = sum(len(overlap(first, last, a, b)) for a, b, _ in site.periods)
    result = []
    for name, category in site.categories.items():
        pitches = {p for p, c in site.pitches.items() if c == name}
        sold = income = 0
        for booking in all_bookings.values():
            if booking.pitch not in pitches or booking.cancelled is not None:
                continue
            for day in overlap(first, last, booking.start, booking.end - 1):
                sold += 1
                income += category.prices[site.season_of(day)]
        result.append((name, len(pitches) * open_nights, sold, income))
    return result
