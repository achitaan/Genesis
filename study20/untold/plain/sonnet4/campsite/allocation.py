"""Which pitch a booking gets."""
import datetime

LAST_DAY = datetime.date.max.toordinal()


def taken_nights(all_bookings, pitch):
    return [(b.start, b.end) for b in all_bookings.values()
            if b.pitch == pitch and b.cancelled is None]


def is_free(taken, start, end):
    return all(end <= a or start >= b for a, b in taken)


def gap(site, taken, start, end):
    """Nights in the longest run of open nights around a free stay."""
    def open_night(day):
        return (1 <= day <= LAST_DAY and site.season_of(day) is not None
                and is_free(taken, day, day + 1))

    first, after = start, end
    while open_night(first - 1):
        first -= 1
    while open_night(after):
        after += 1
    return after - first


def choose(site, all_bookings, pitches, start, end):
    """The free pitch with the smallest gap, the first if equal; else None."""
    candidates = []
    for pitch in pitches:
        taken = taken_nights(all_bookings, pitch)
        if is_free(taken, start, end):
            candidates.append((pitch, taken))
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0][0]
    return min(candidates, key=lambda c: gap(site, c[1], start, end))[0]
