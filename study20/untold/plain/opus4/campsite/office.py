"""What the booking office does: one method for each command.

The methods return the lines to print, or raise Refused.
"""
from errors import Refused
from pricing import Stay, check_stay, format_line, format_quote, quote_stay
from report import report_lines
from words import format_date, format_money, is_pitch, percent_of


class Office:
    def __init__(self, site, booking_list):
        self.site = site
        self.booking_list = booking_list

    def quote(self, category, first, end, guests, extras):
        if category not in self.site.categories:
            raise Refused("unknown category " + category)
        stay = Stay(category, first, end, guests, extras)
        check_stay(self.site, stay)
        return format_quote(quote_stay(self.site, stay))

    def book(self, guest, place, first, end, guests, extras):
        if is_pitch(place):
            if place not in self.site.pitches:
                raise Refused("unknown pitch " + place)
            category, pitches = self.site.pitches[place], [place]
        else:
            if place not in self.site.categories:
                raise Refused("unknown category " + place)
            category, pitches = place, self.site.pitches_of(place)
        stay = Stay(category, first, end, guests, extras)
        check_stay(self.site, stay)
        free = [p for p in pitches if self.booking_list.is_free(p, first, end)]
        if not free:
            raise Refused("no free pitch")
        pitch = min(free, key=lambda p: self.booking_list.gap(self.site, p, first, end))
        booking = self.booking_list.add(guest, pitch, first, end, guests, extras)
        return ["booking %d: %s, total %s" % (
            booking.number, pitch, format_money(quote_stay(self.site, stay).total))]

    def cancel(self, number, day):
        booking = self.booking_list.get(number)
        if booking.cancelled is not None:
            raise Refused("booking %d is cancelled" % number)
        if day > booking.first:
            raise Refused("too late")
        booking.cancelled = day
        return ["booking %d: cancelled, fee %s" % (
            number, format_money(self._owed(booking)))]

    def pay(self, number, amount):
        booking = self.booking_list.get(number)
        booking.paid += amount
        return ["booking %d: paid %s, due %s" % (
            number, format_money(booking.paid),
            format_money(self._owed(booking) - booking.paid))]

    def invoice(self, number):
        booking = self.booking_list.get(number)
        lines = ["invoice %d: %s, %s" % (number, booking.guest, booking.pitch)]
        lines += format_quote(self._quote_booking(booking))
        owed = self._owed(booking)
        if booking.cancelled is not None:
            text = "cancelled %s, %d%%" % (format_date(booking.cancelled),
                                           self._fee_percent(booking))
            lines.append(format_line(text, format_money(owed)))
        lines.append(format_line("paid", format_money(booking.paid)))
        lines.append(format_line("due", format_money(owed - booking.paid)))
        return lines

    def report(self, first, last, as_csv):
        if last < first:
            raise Refused("end before start")
        return report_lines(self.site, self.booking_list, first, last + 1, as_csv)

    def _quote_booking(self, booking):
        category = self.site.pitches[booking.pitch]
        return quote_stay(self.site, Stay(category, booking.first, booking.end,
                                          booking.guests, booking.extras))

    def _fee_percent(self, booking):
        return self.site.cancel_percent(booking.first - booking.cancelled)

    def _owed(self, booking):
        """The total, or the fee if the booking is cancelled."""
        total = self._quote_booking(booking).total
        if booking.cancelled is None:
            return total
        return percent_of(total, self._fee_percent(booking))
