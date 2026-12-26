"""Which pitch a new booking gets."""
import datetime


def _gap(site, taken, first, after):
    """Length of the unbroken run of free season nights around first..after-1."""
    def free(ordinal):
        if not 1 <= ordinal <= datetime.date.max.toordinal() or ordinal in taken:
            return False
        return site.season_of(datetime.date.fromordinal(ordinal)) is not None

    low, high = first, after
    while free(low - 1):
        low -= 1
    while free(high):
        high += 1
    return high - low


def choose_pitch(site, bookings, candidates, start, end):
    """The free candidate with the smallest gap, or None."""
    first, after = start.toordinal(), end.toordinal()
    best = None
    for pitch in candidates:
        taken = bookings.booked_nights(pitch)
        if any(night in taken for night in range(first, after)):
            continue
        gap = _gap(site, taken, first, after)
        if best is None or gap < best[0]:
            best = (gap, pitch)
    return best and best[1]
