"""Which pitch is booked in which night."""

from model import ONE_DAY


class Occupancy:
    def __init__(self, site, bookings):
        self.site = site
        self.nights = {}  # (pitch, day) -> Booking
        for booking in bookings:
            if not booking.cancelled:
                for day in booking.stay.days():
                    self.nights[booking.pitch, day] = booking

    def booking_on(self, pitch, day):
        return self.nights.get((pitch, day))

    def is_free(self, pitch, stay):
        return all((pitch, day) not in self.nights for day in stay.days())

    def gap(self, pitch, stay):
        """Count the free nights in one run around and with the stay."""
        return (stay.nights + self._run(pitch, stay.arrival - ONE_DAY, -ONE_DAY)
                + self._run(pitch, stay.departure, ONE_DAY))

    def _run(self, pitch, day, step):
        count = 0
        while self.site.season_of(day) and (pitch, day) not in self.nights:
            count += 1
            day += step
        return count

    def best_pitch(self, pitches, stay):
        """Return the free pitch with the smallest gap, or None."""
        free = [pitch for pitch in pitches if self.is_free(pitch, stay)]
        return min(free, key=lambda pitch: self.gap(pitch, stay), default=None)
