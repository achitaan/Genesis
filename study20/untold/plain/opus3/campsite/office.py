"""The booking office: carries out the single commands on the site and its bookings.

Every command returns the lines to print, or raises Refused.
"""

from bookings import Booking
from pricing import Stay, amount_line, pitch_income, price_of, quote_lines
from words import format_amount, format_date, is_pitch, percentage_of


class Refused(Exception):
    """A check of a command failed; the text says which."""


class Office:
    def __init__(self, site, bookings):
        self.site = site
        self.bookings = bookings

    # Commands

    def quote(self, category, arrival, departure, guests, extras):
        stay = self._checked_stay(self._category(category), arrival, departure, guests, extras)
        return quote_lines(stay, price_of(self.site, stay))

    def book(self, guest, place, arrival, departure, guests, extras):
        if not is_pitch(place):
            category = self._category(place)
            candidates = category.pitches
        elif place in self.site.pitches:
            category = self.site.pitches[place]
            candidates = [place]
        else:
            raise Refused(f"unknown pitch {place}")
        stay = self._checked_stay(category, arrival, departure, guests, extras)
        pitch = self._best_free_pitch(candidates, stay)
        booking = Booking(len(self.bookings) + 1, guest, pitch, arrival, departure, guests, extras)
        self.bookings.append(booking)
        total = price_of(self.site, stay).total
        return [f"booking {booking.number}: {pitch}, total {format_amount(total)}"]

    def cancel(self, number, day):
        booking = self._booking(number)
        if booking.cancelled is not None:
            raise Refused(f"booking {number} is cancelled")
        if day > booking.arrival:
            raise Refused("too late")
        booking.cancelled = day
        return [f"booking {number}: cancelled, fee {format_amount(self._owed(booking))}"]

    def pay(self, number, amount):
        booking = self._booking(number)
        booking.paid += amount
        due = self._owed(booking) - booking.paid
        return [f"booking {number}: paid {format_amount(booking.paid)}, due {format_amount(due)}"]

    def invoice(self, number):
        booking = self._booking(number)
        stay = self._stay_of(booking)
        lines = [f"invoice {number}: {booking.guest}, {booking.pitch}"]
        lines += quote_lines(stay, price_of(self.site, stay))
        owed = self._owed(booking)
        if booking.cancelled is not None:
            text = f"cancelled {format_date(booking.cancelled)}, {self._fee_percent(booking)}%"
            lines.append(amount_line(text, owed))
        lines.append(amount_line("paid", booking.paid))
        lines.append(amount_line("due", owed - booking.paid))
        return lines

    def report(self, first, last, as_csv):
        if last < first:
            raise Refused("end before start")
        open_nights = self.site.open_nights(first, last)
        sold = dict.fromkeys(self.site.categories, 0)
        income = dict.fromkeys(self.site.categories, 0)
        for booking in self.bookings:
            nights = booking.nights_within(first, last)
            if booking.cancelled is None and nights:
                category = self.site.pitches[booking.pitch]
                sold[category.name] += nights[1] - nights[0] + 1
                income[category.name] += pitch_income(self.site, category, *nights)

        figures = [(name, len(category.pitches) * open_nights, sold[name], income[name])
                   for name, category in self.site.categories.items()]
        figures.append(("total", *(sum(row[column] for row in figures) for column in (1, 2, 3))))
        rows = [("category", "offered", "sold", "percent", "income")]
        rows += [(name, str(offered), str(count), _share(count, offered), format_amount(money))
                 for name, offered, count, money in figures]
        if as_csv:
            return [",".join(row) for row in rows]
        return [f"{row[0]:<14}" + "".join(f"{cell:>10}" for cell in row[1:]) for row in rows]

    # Checks and look-ups

    def _category(self, name):
        if name not in self.site.categories:
            raise Refused(f"unknown category {name}")
        return self.site.categories[name]

    def _booking(self, number):
        if number > len(self.bookings):
            raise Refused(f"no booking {number}")
        return self.bookings[number - 1]

    def _checked_stay(self, category, arrival, departure, guests, extras):
        for name, _ in extras:
            if name not in self.site.extras:
                raise Refused(f"unknown extra {name}")
        if departure <= arrival:
            raise Refused("departure must be after arrival")
        for night in range(arrival, departure):
            if self.site.season_of(night) not in category.prices:
                raise Refused(f"not bookable on {format_date(night)}")
        if guests > category.most_guests:
            raise Refused(f"at most {category.most_guests} guests")
        return self._stay(category, arrival, departure, guests, extras)

    def _stay(self, category, arrival, departure, guests, extras):
        return Stay(category, arrival, departure, guests,
                    [(self.site.extras[name], count) for name, count in extras],
                    self.site.season_of(arrival))

    def _stay_of(self, booking):
        return self._stay(self.site.pitches[booking.pitch], booking.arrival, booking.departure,
                          booking.guests, booking.extras)

    # Fees

    def _fee_percent(self, booking):
        return self.site.cancel_percent(booking.arrival - booking.cancelled)

    def _owed(self, booking):
        """The total, or the fee if the booking is cancelled."""
        total = price_of(self.site, self._stay_of(booking)).total
        if booking.cancelled is None:
            return total
        return percentage_of(total, self._fee_percent(booking))

    # Free pitches

    def _best_free_pitch(self, candidates, stay):
        """The free pitch on which the stay fills the smallest gap."""
        gaps = {pitch: list(self.site.open_run(stay.arrival)) for pitch in candidates}
        for booking in self.bookings:
            gap = gaps.get(booking.pitch)
            if gap is None or booking.cancelled is not None:
                continue
            if booking.departure <= stay.arrival:
                gap[0] = max(gap[0], booking.departure)
            elif booking.arrival >= stay.departure:
                gap[1] = min(gap[1], booking.arrival - 1)
            else:
                del gaps[booking.pitch]
        if not gaps:
            raise Refused("no free pitch")
        return min(gaps, key=lambda pitch: gaps[pitch][1] - gaps[pitch][0])


def _share(sold, offered):
    """sold in percent of offered, with one decimal, half up."""
    if not offered:
        return "-"
    tenths = (2000 * sold + offered) // (2 * offered)
    return f"{tenths // 10}.{tenths % 10}"
