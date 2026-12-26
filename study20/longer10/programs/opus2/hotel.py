"""Run the desk of a hotel (commands on stdin)."""

import re
import sys
from collections import namedtuple

LAST_NIGHT = 400
MAX_PLAN_NIGHTS = 100
MAX_ROOM = 9999
MAX_BEDS = 9
MAX_AMOUNT = 100000


class CommandError(Exception):
    """A command that fails; the message is shown with the line number."""


# --------------------------------------------------------------------------
# Fields

WORD = re.compile("[a-z]+")
NUMBER = re.compile("[0-9]+")


def parse_number(field, low, high):
    """The value of a number field, or None if it is not one in the range."""
    if NUMBER.fullmatch(field) and low <= int(field) <= high:
        return int(field)
    return None


def number_field(low, high):
    def parse(field):
        value = parse_number(field, low, high)
        if value is None:
            raise CommandError(f"bad field {field}")
        return value
    return parse


def word_field(field):
    if not WORD.fullmatch(field):
        raise CommandError(f"bad field {field}")
    return field


ROOM_FIELD = number_field(1, MAX_ROOM)
BEDS_FIELD = number_field(1, MAX_BEDS)
PRICE_FIELD = number_field(1, MAX_AMOUNT)
DAY_FIELD = number_field(1, LAST_NIGHT)


# --------------------------------------------------------------------------
# Rules for prices

# Conditions about the stay as a whole or its room, and those that differ
# from night to night. Each function gets the numbers or the feature of the
# condition last.
STAY_CONDITIONS = {
    "stay": lambda booking, nights: booking.nights >= nights,
    "guests": lambda booking, guests: booking.guests >= guests,
    "beds": lambda booking, beds: booking.room.beds == beds,
    "with": lambda booking, feature: feature in booking.room.features,
}
NIGHT_CONDITIONS = {
    "nights": lambda booking, night, first, last: first <= night <= last,
    "every": lambda booking, night, step, rest: night % step == rest,
    "from": lambda booking, night, count: night - booking.first + 1 >= count,
}

EFFECTS = {
    "plus": lambda price, amount: price + amount,
    "minus": lambda price, amount: max(0, price - amount),
    "percent": lambda price, amount: price * amount // 100,
    "price": lambda price, amount: amount,
}

Condition = namedtuple("Condition", "kind values")


class Rule:
    def __init__(self, name, effect, amount, is_final, conditions):
        self.name = name
        self.effect = EFFECTS[effect]
        self.amount = amount
        self.is_final = is_final
        self.stay_conditions = [
            (STAY_CONDITIONS[kind], values)
            for kind, values in conditions if kind in STAY_CONDITIONS]
        self.night_conditions = [
            (NIGHT_CONDITIONS[kind], values)
            for kind, values in conditions if kind in NIGHT_CONDITIONS]

    def fits_stay(self, booking):
        return all(holds(booking, *values)
                   for holds, values in self.stay_conditions)

    def fits_night(self, booking, night):
        return all(holds(booking, night, *values)
                   for holds, values in self.night_conditions)


class RuleParser:
    """Reads the words that follow the name of a rule."""

    def __init__(self, words):
        self.words = words
        self.position = 0

    def take(self):
        if self.position == len(self.words):
            raise CommandError("malformed rule")
        self.position += 1
        return self.words[self.position - 1]

    def take_if(self, word):
        """Take the next word if it is the given one."""
        if self.words[self.position:self.position + 1] != (word,):
            return False
        self.position += 1
        return True

    def number(self, low, high):
        value = parse_number(self.take(), low, high)
        if value is None:
            raise CommandError("malformed rule")
        return value

    def rule(self, name):
        effect = self.take()
        if effect not in EFFECTS:
            raise CommandError("malformed rule")
        amount = self.number(1, MAX_AMOUNT)
        is_final = self.take_if("final")
        conditions = []
        if self.take_if("if"):
            conditions.append(self.condition())
            while self.take_if("and"):
                conditions.append(self.condition())
        if self.position < len(self.words):
            raise CommandError("malformed rule")
        return Rule(name, effect, amount, is_final, conditions)

    def condition(self):
        kind = self.take()
        if kind == "nights":
            first = self.number(1, LAST_NIGHT)
            values = (first, self.number(first, LAST_NIGHT))
        elif kind == "every":
            step = self.number(2, LAST_NIGHT)
            values = (step, self.number(0, step - 1))
        elif kind in ("stay", "from"):
            values = (self.number(1, LAST_NIGHT),)
        elif kind in ("guests", "beds"):
            values = (self.number(1, MAX_BEDS),)
        elif kind == "with":
            feature = self.take()
            if not WORD.fullmatch(feature):
                raise CommandError("malformed rule")
            values = (feature,)
        else:
            raise CommandError("malformed rule")
        return Condition(kind, values)


class PriceList:
    """The rules, in the order in which they were given."""

    def __init__(self):
        self.rules = {}

    def night_prices(self, booking, nights=None):
        """For each night, its price and the names of the rules applied.

        Without a range of nights, all nights of the booking are meant.
        """
        rules = [rule for rule in self.rules.values()
                 if rule.fits_stay(booking)]
        result = []
        for night in booking.stay if nights is None else nights:
            price = booking.room.price
            applied = []
            for rule in rules:
                if rule.fits_night(booking, night):
                    price = rule.effect(price, rule.amount)
                    applied.append(rule.name)
                    if rule.is_final:
                        break
            result.append((price, applied))
        return result

    def total(self, booking):
        return sum(price for price, _ in self.night_prices(booking))


# --------------------------------------------------------------------------
# Rooms and bookings


class Booking:
    def __init__(self, name, guests, first, nights, wishes):
        self.name = name
        self.guests = guests
        self.first = first
        self.nights = nights
        self.wishes = wishes
        self.room = None  # None while it is on the waiting list
        self.is_pinned = False
        self.has_arrived = False

    @property
    def stay(self):
        return range(self.first, self.first + self.nights)

    @property
    def last(self):
        return self.first + self.nights - 1


CLOSED = "closed"


class Room:
    def __init__(self, number, beds, price, features):
        self.number = number
        self.beds = beds
        self.price = price
        self.features = features
        # For each night None if the room is free, CLOSED, or the Booking.
        # Those of guests who have left stay here.
        self.nights = [None] * (LAST_NIGHT + 1)

    @property
    def rank(self):
        """Rooms that come first in this order are given away first."""
        return self.beds, len(self.features), self.number

    def suits(self, booking):
        return (self.beds >= booking.guests
                and self.features.issuperset(booking.wishes))

    def is_free(self, nights):
        return all(self.nights[night] is None for night in nights)

    def take(self, booking):
        booking.room = self
        for night in booking.stay:
            self.nights[night] = booking

    def release(self, booking):
        booking.room = None
        for night in booking.stay:
            self.nights[night] = None

    def gap(self, stay, today):
        """Number of free nights directly before and after a stay."""
        before = self.count_free(range(stay.start - 1, today, -1))
        return before + self.count_free(range(stay.stop, LAST_NIGHT + 1))

    def count_free(self, nights):
        """How many of the nights are free before the first that is not."""
        count = 0
        for night in nights:
            if self.nights[night] is not None:
                break
            count += 1
        return count


def night_range(first, last):
    return str(first) if first == last else f"{first}-{last}"


def check_repeated_features(features):
    seen = set()
    for feature in features:
        if feature in seen:
            raise CommandError(f"feature {feature} is given twice")
        seen.add(feature)


# --------------------------------------------------------------------------
# The desk


class Hotel:
    """The state of the hotel.

    The methods do not write to stdout themselves; they add the lines for the
    current command to self.output.
    """

    def __init__(self):
        self.today = 0
        self.rooms = {}
        self.prices = PriceList()
        self.bookings = {}  # all that wait, are to come or are in the hotel
        self.waiting_list = []
        self.output = []

        # The parsers for the fields of each command, and the parser for any
        # number of further fields, if they are allowed.
        self.commands = {
            "room": (self.add_room,
                     (ROOM_FIELD, BEDS_FIELD, PRICE_FIELD), word_field),
            "rule": (self.add_rule, (word_field,), str),
            "drop": (self.drop_rule, (word_field,), None),
            "book": (self.book, (word_field, BEDS_FIELD, DAY_FIELD, DAY_FIELD),
                     word_field),
            "change": (self.change, (word_field, DAY_FIELD, DAY_FIELD), None),
            "pin": (self.pin, (word_field,), None),
            "cancel": (self.cancel, (word_field,), None),
            "leave": (self.leave, (word_field,), None),
            "close": (self.close, (ROOM_FIELD, DAY_FIELD, DAY_FIELD), None),
            "open": (self.open, (ROOM_FIELD,), None),
            "day": (self.go_to_day, (DAY_FIELD,), None),
            "bill": (self.bill, (word_field,), None),
            "waiting": (self.show_waiting, (), None),
            "free": (self.show_free, (DAY_FIELD, DAY_FIELD), None),
            "plan": (self.plan, (DAY_FIELD, DAY_FIELD), None),
            "report": (self.report, (DAY_FIELD, DAY_FIELD), None),
        }

    def execute(self, line):
        """Carry out the command in a line; returns the lines to print."""
        word, *fields = line.split()
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        command, parsers, more_parser = self.commands[word]
        extra = len(fields) - len(parsers)
        if extra < 0 or (extra > 0 and more_parser is None):
            raise CommandError("wrong number of fields")
        parsers += (more_parser,) * extra
        self.output = []
        command(*(parse(field) for parse, field in zip(parsers, fields)))
        return self.output

    def print(self, text):
        self.output.append(text)

    # Checks and look-ups

    def check_nights(self, first, nights):
        if first <= self.today:
            raise CommandError(f"too late for night {first}")
        if first + nights - 1 > LAST_NIGHT:
            raise CommandError(f"beyond night {LAST_NIGHT}")

    def find_booking(self, name):
        if name not in self.bookings:
            raise CommandError(f"unknown booking {name}")
        return self.bookings[name]

    def find_placed_booking(self, name):
        booking = self.find_booking(name)
        if booking.room is None:
            raise CommandError(f"{name} is waiting")
        return booking

    def find_room(self, number):
        if number not in self.rooms:
            raise CommandError(f"unknown room {number}")
        return self.rooms[number]

    def rooms_by_number(self):
        return [room for _, room in sorted(self.rooms.items())]

    def suitable_rooms(self, booking):
        return [room for room in self.rooms.values() if room.suits(booking)]

    def best_room(self, booking):
        """The best free room for a booking, or None.

        If the booking has a room now, that room is not free.
        """
        def order(room):
            return (room.beds, len(room.features),
                    room.gap(booking.stay, self.today), room.number)

        return min((room for room in self.suitable_rooms(booking)
                    if room.is_free(booking.stay)), key=order, default=None)

    # Giving rooms to bookings

    def print_placed(self, booking):
        self.print(f"{booking.name}: room {booking.room.number}, "
                   f"total {self.prices.total(booking)}")

    def put_on_waiting_list(self, booking):
        self.waiting_list.append(booking)
        self.print(f"{booking.name} waits")

    def serve_waiting_list(self):
        still_waiting = []
        for booking in self.waiting_list:
            room = self.best_room(booking)
            if room is None:
                still_waiting.append(booking)
            else:
                room.take(booking)
                self.print_placed(booking)
        self.waiting_list = still_waiting

    def make_room(self, booking):
        """Move one other booking so that a room gets free for this one.

        Returns the room, or None if that is not possible.
        """
        for room in sorted(self.suitable_rooms(booking),
                           key=lambda room: room.rank):
            users = {room.nights[night] for night in booking.stay} - {None}
            if len(users) != 1 or CLOSED in users:
                continue
            other = users.pop()
            if other.has_arrived or other.is_pinned:
                continue
            new_room = self.best_room(other)
            if new_room is not None:
                room.release(other)
                new_room.take(other)
                self.print(f"{other.name} moves to room {new_room.number}")
                return room
        return None

    # Commands about rooms and rules

    def add_room(self, number, beds, price, *features):
        if number in self.rooms:
            raise CommandError(f"room {number} already exists")
        check_repeated_features(features)
        self.rooms[number] = Room(number, beds, price, frozenset(features))
        self.serve_waiting_list()

    def add_rule(self, name, *words):
        rule = RuleParser(words).rule(name)
        if name in self.prices.rules:
            raise CommandError(f"rule {name} already exists")
        self.prices.rules[name] = rule

    def drop_rule(self, name):
        if name not in self.prices.rules:
            raise CommandError(f"unknown rule {name}")
        del self.prices.rules[name]

    def close(self, number, first, nights):
        room = self.find_room(number)
        self.check_nights(first, nights)
        closing = range(first, first + nights)
        for night in closing:
            if room.nights[night] is CLOSED:
                raise CommandError(f"room {number} is closed in night {night}")
        # In the order of their first nights, each booking once
        users = list(dict.fromkeys(room.nights[night] for night in closing
                                   if room.nights[night] is not None))
        for booking in users:
            if booking.has_arrived:
                raise CommandError(f"{booking.name} is in room {number}")

        for booking in users:
            room.release(booking)
        for night in closing:
            room.nights[night] = CLOSED
        for booking in users:
            new_room = self.best_room(booking)
            if new_room is None:
                booking.is_pinned = False
                self.put_on_waiting_list(booking)
            else:
                new_room.take(booking)
                self.print(f"{booking.name} moves to room {new_room.number}")
        self.serve_waiting_list()

    def open(self, number):
        room = self.find_room(number)
        closed = [night for night in range(self.today + 1, LAST_NIGHT + 1)
                  if room.nights[night] is CLOSED]
        if not closed:
            raise CommandError(f"room {number} is not closed")
        for night in closed:
            room.nights[night] = None
        self.serve_waiting_list()

    # Commands about bookings

    def book(self, name, guests, first, nights, *wishes):
        self.check_nights(first, nights)
        if name in self.bookings:
            raise CommandError(f"{name} already has a booking")
        check_repeated_features(wishes)
        booking = Booking(name, guests, first, nights, wishes)
        if not self.suitable_rooms(booking):
            raise CommandError("no such room")

        self.bookings[name] = booking
        room = self.best_room(booking) or self.make_room(booking)
        if room is None:
            self.put_on_waiting_list(booking)
        else:
            room.take(booking)
            self.print_placed(booking)

    def change(self, name, first, nights):
        booking = self.find_placed_booking(name)
        if booking.has_arrived:
            raise CommandError(f"{name} has arrived")
        self.check_nights(first, nights)

        old_room, old_first, old_nights = (booking.room, booking.first,
                                           booking.nights)
        old_room.release(booking)
        booking.first, booking.nights = first, nights
        if old_room.is_free(booking.stay):
            room = old_room
        else:
            room = self.best_room(booking)
        if room is None:
            booking.first, booking.nights = old_first, old_nights
            old_room.take(booking)
            raise CommandError(f"no room for {name}")
        room.take(booking)
        self.print_placed(booking)
        self.serve_waiting_list()

    def pin(self, name):
        self.find_placed_booking(name).is_pinned = True

    def cancel(self, name):
        booking = self.find_booking(name)
        if booking.has_arrived:
            raise CommandError(f"{name} has arrived")
        if booking.room is None:
            self.waiting_list.remove(booking)
        else:
            booking.room.release(booking)
        del self.bookings[name]
        self.print(f"{name} is cancelled")
        self.serve_waiting_list()

    def leave(self, name):
        booking = self.find_booking(name)
        if not booking.has_arrived:
            raise CommandError(f"{name} has not arrived")
        room = booking.room
        room.release(booking)
        booking.nights = max(1, self.today - booking.first)
        room.take(booking)
        self.check_out(booking)
        self.serve_waiting_list()

    def check_out(self, booking, prefix=""):
        del self.bookings[booking.name]
        self.print(f"{prefix}{booking.name} leaves room {booking.room.number} "
                   f"and pays {self.prices.total(booking)}")

    def go_to_day(self, day):
        if day <= self.today:
            raise CommandError(f"it is day {self.today} already")
        while self.today < day:
            self.today += 1
            self.start_day()

    def start_day(self):
        prefix = f"day {self.today}: "
        placed = sorted((booking for booking in self.bookings.values()
                         if booking.room is not None),
                        key=lambda booking: booking.room.number)
        for booking in placed:
            if booking.last == self.today - 1:
                self.check_out(booking, prefix)

        for booking in self.waiting_list:
            if booking.first == self.today:
                del self.bookings[booking.name]
                self.print(f"{prefix}{booking.name} gives up")
        self.waiting_list = [booking for booking in self.waiting_list
                             if booking.first != self.today]

        for booking in placed:
            if booking.first == self.today:
                booking.has_arrived = True
                self.print(f"{prefix}{booking.name} arrives in room "
                           f"{booking.room.number}")

    # Commands that only show something

    def bill(self, name):
        booking = self.find_placed_booking(name)
        self.print(f"{name}: room {booking.room.number}, "
                   f"{booking.nights} nights")
        groups = []  # lists of first night, last night, price and rules
        night_prices = self.prices.night_prices(booking)
        for night, (price, rules) in zip(booking.stay, night_prices):
            if groups and groups[-1][2:] == [price, rules]:
                groups[-1][1] = night
            else:
                groups.append([night, night, price, rules])

        total = 0
        for first, last, price, rules in groups:
            count = last - first + 1
            total += count * price
            text = (f"  {night_range(first, last)}: "
                    f"{count} x {price} = {count * price}")
            if rules:
                text += f" ({', '.join(rules)})"
            self.print(text)
        self.print(f"  total {total}")

    def show_waiting(self):
        if not self.waiting_list:
            self.print("nobody waits")
        for booking in self.waiting_list:
            text = (f"{booking.name}: {booking.guests} guests, "
                    f"nights {booking.first}-{booking.last}")
            if booking.wishes:
                text += ", wants " + " ".join(booking.wishes)
            self.print(text)

    def show_free(self, first, nights):
        self.check_nights(first, nights)
        wanted = range(first, first + nights)
        numbers = [str(room.number) for room in self.rooms_by_number()
                   if room.is_free(wanted)]
        if numbers:
            self.print("free: " + ", ".join(numbers))
        else:
            self.print("no room is free")

    def plan(self, first, last):
        if last < first or last - first + 1 > MAX_PLAN_NIGHTS:
            raise CommandError("bad range")
        if not self.rooms:
            self.print("no rooms")
        for room in self.rooms_by_number():
            signs = map(plan_sign, room.nights[first:last + 1])
            self.print(f"{room.number} {''.join(signs)}")

    def report(self, first, last):
        if last < first:
            raise CommandError("bad range")
        sold = {}  # the nights of each booking that lie in the range
        available = 0
        for room in self.rooms.values():
            for night in range(first, last + 1):
                use = room.nights[night]
                if use is not CLOSED:
                    available += 1
                    if use is not None:
                        sold.setdefault(use, []).append(night)

        count = sum(map(len, sold.values()))
        income = sum(price for booking, nights in sold.items()
                     for price, _ in self.prices.night_prices(booking, nights))
        percentage = count * 100 // available if available else 0
        self.print(f"{count} of {available} nights sold ({percentage}%), "
                   f"income {income}")


def plan_sign(use):
    """The character for a night of a room in the plan."""
    if use is None:
        return "."
    if use is CLOSED:
        return "#"
    initial = use.name[0]
    return initial.upper() if use.has_arrived else initial


def main():
    sys.set_int_max_str_digits(0)  # numbers and prices may have many digits
    hotel = Hotel()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = hotel.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
