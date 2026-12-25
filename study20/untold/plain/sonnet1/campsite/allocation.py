"""Which pitch a new booking gets."""
from site_file import DAY


def taken_nights(entries):
    """pitch -> the nights booked and not cancelled."""
    taken = {}
    for entry in entries.values():
        if entry.cancelled is None:
            day = entry.start
            while day < entry.end:
                taken.setdefault(entry.pitch, set()).add(day)
                day += DAY
    return taken


def run_length(site, taken, stay):
    """Nights in the longest free run in season that contains the (free) stay."""
    length = stay.nights
    for edge, step in ((stay.start, -DAY), (stay.end - DAY, DAY)):
        day = edge
        while True:
            try:
                day += step
            except OverflowError:
                break
            if day in taken or site.season_of(day) is None:
                break
            length += 1
    return length


def choose(site, entries, stay, candidates):
    """The free pitch with the smallest gap, or None."""
    taken = taken_nights(entries)
    nights = set(stay.dates())
    free = [p for p in candidates if not nights & taken.get(p, set())]
    if not free:
        return None
    return min(free, key=lambda p: run_length(site, taken.get(p, set()), stay))
