"""Run the desk of a hotel: rooms, prices, bookings and a waiting list.

Reads commands from standard input and prints their results.

Night D is the night that begins on day D. Each room has a calendar that holds
for every night None (free), CLOSED or the booking that has the room.
"""

import re
import sys
from dataclasses import dataclass, field
from itertools import groupby

LAST_NIGHT = 400
MAX_ROOM = 9999
MAX_PERSONS = 9
MAX_AMOUNT = 100000
MAX_PLAN_NIGHTS = 100

CLOSED = "closed"


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


# ---------------------------------------------------------------------------
# Rooms and bookings

@dataclass(eq=False)
class Booking:
    name: str
    guests: int
    first: int
    nights: int
    wants: list[str]
    room: "Room | None" = None      # None while it is on the waiting list
    pinned: bool = False
    arrived: bool = False           # stays true when the guest has left

    @property
    def last(self):
        return self.first + self.nights - 1

    @property
    def stay(self):
        return range(self.first, self.last + 1)


@dataclass(eq=False)
class Room:
    number: int
    beds: int
    price: int
    features: list[str]
    calendar: list = field(default_factory=lambda: [None] * (LAST_NIGHT + 1))

    @property
    def rank(self):
        """Rooms that come first in this order are given away first."""
        return self.beds, len(self.features), self.number

    def suits(self, booking):
        return (self.beds >= booking.guests
                and all(feature in self.features for feature in booking.wants))

    def is_free(self, nights):
        return all(self.calendar[night] is None for night in nights)

    def fill(self, nights, content):
        for night in nights:
            self.calendar[night] = content

    def bookings_in(self, nights):
        """The bookings for some nights, each once, by their first nights."""
        entries = (self.calendar[night] for night in nights)
        return list(dict.fromkeys(e for e in entries if isinstance(e, Booking)))

    def gap(self, nights, today):
        """How many nights around the given ones are free without a break."""
        before = nights.start - 1
        while before > today and self.calendar[before] is None:
            before -= 1
        after = nights.stop
        while after <= LAST_NIGHT and self.calendar[after] is None:
            after += 1
        return (nights.start - 1 - before) + (after - nights.stop)


# ---------------------------------------------------------------------------
# Prices

@dataclass(frozen=True)
class Occasion:
    """A night of a booking, as the conditions of the rules see it."""
    night: int
    booking: Booking

    @property
    def number(self):
        """1 for the first night of the stay, and so on."""
        return self.night - self.booking.first + 1


EFFECTS = {
    "plus": lambda price, n: price + n,
    "minus": lambda price, n: max(price - n, 0),
    "percent": lambda price, n: price * n // 100,
    "price": lambda price, n: n,
}

# Conditions with one number: its largest value and the test.
NUMBER_CONDITIONS = {
    "stay": (LAST_NIGHT, lambda occasion, n: occasion.booking.nights >= n),
    "from": (LAST_NIGHT, lambda occasion, n: occasion.number >= n),
    "guests": (MAX_PERSONS, lambda occasion, n: occasion.booking.guests >= n),
    "beds": (MAX_PERSONS, lambda occasion, n: occasion.booking.room.beds == n),
}


@dataclass(eq=False)
class Rule:
    name: str
    effect: str
    amount: int
    final: bool
    conditions: list    # functions that say whether they hold for an Occasion

    def holds(self, occasion):
        return all(condition(occasion) for condition in self.conditions)

    def apply(self, price):
        return EFFECTS[self.effect](price, self.amount)


def to_number(text, low, high):
    """The number written in a field, or None if it is none from low to high."""
    if re.fullmatch("[0-9]+", text) and low <= int(text) <= high:
        return int(text)
    return None


def is_name(text):
    return re.fullmatch("[a-z]+", text) is not None


class RuleParser:
    """Reads what follows the name of a rule, word by word."""

    def __init__(self, words):
        self.words = words
        self.position = 0

    def take(self):
        if self.position == len(self.words):
            raise CommandError("malformed rule")
        self.position += 1
        return self.words[self.position - 1]

    def take_if(self, word):
        """Whether the next word is the given one, which is then taken."""
        if self.words[self.position:self.position + 1] != [word]:
            return False
        self.position += 1
        return True

    def take_number(self, low, high):
        number = to_number(self.take(), low, high)
        if number is None:
            raise CommandError("malformed rule")
        return number

    def parse(self, name):
        effect = self.take()
        if effect not in EFFECTS:
            raise CommandError("malformed rule")
        amount = self.take_number(1, MAX_AMOUNT)
        final = self.take_if("final")
        conditions = []
        if self.take_if("if"):
            conditions.append(self.parse_condition())
            while self.take_if("and"):
                conditions.append(self.parse_condition())
        if self.position < len(self.words):
            raise CommandError("malformed rule")
        return Rule(name, effect, amount, final, conditions)

    def parse_condition(self):
        kind = self.take()
        if kind == "nights":
            first = self.take_number(1, LAST_NIGHT)
            last = self.take_number(first, LAST_NIGHT)
            return lambda occasion: first <= occasion.night <= last
        if kind == "every":
            divisor = self.take_number(2, LAST_NIGHT)
            remainder = self.take_number(0, divisor - 1)
            return lambda occasion: occasion.night % divisor == remainder
        if kind == "with":
            feature = self.take()
            if is_name(feature):
                return lambda occasion: feature in occasion.booking.room.features
        if kind in NUMBER_CONDITIONS:
            highest, test = NUMBER_CONDITIONS[kind]
            number = self.take_number(1, highest)
            return lambda occasion: test(occasion, number)
        raise CommandError("malformed rule")


class PriceList:
    """The rules, in the order in which they were given."""

    def __init__(self):
        self.rules = {}

    def night(self, booking, night):
        """The price of a night and the names of the rules applied."""
        price = booking.room.price
        applied = []
        occasion = Occasion(night, booking)
        for rule in self.rules.values():
            if rule.holds(occasion):
                price = rule.apply(price)
                applied.append(rule.name)
                if rule.final:
                    break
        return price, applied

    def total(self, booking):
        return sum(self.night(booking, night)[0] for night in booking.stay)


# ---------------------------------------------------------------------------
# Reading fields

# kind of field: (lowest value, highest value); other fields are names
NUMBER_FIELDS = {
    "ROOM": (1, MAX_ROOM),
    "BEDS": (1, MAX_PERSONS),
    "GUESTS": (1, MAX_PERSONS),
    "PRICE": (1, MAX_AMOUNT),
    "DAY": (1, LAST_NIGHT),
}


def parse_field(text, kind):
    if kind in NUMBER_FIELDS:
        number = to_number(text, *NUMBER_FIELDS[kind])
        if number is not None:
            return number
    elif is_name(text):
        return text
    raise CommandError(f"bad field {text}")


def check_nights_exist(first, nights, today):
    """The two errors for nights."""
    if first <= today:
        raise CommandError(f"too late for night {first}")
    if first + nights - 1 > LAST_NIGHT:
        raise CommandError(f"beyond night {LAST_NIGHT}")


def check_features_differ(features):
    seen = set()
    for feature in features:
        if feature in seen:
            raise CommandError(f"feature {feature} is given twice")
        seen.add(feature)


# ---------------------------------------------------------------------------
# The hotel

class Hotel:
    """The state of the hotel and the commands that change or print it.

    Commands add what they print to self.output.
    """

    def __init__(self):
        self.today = 0
        self.rooms = {}
        self.prices = PriceList()
        self.bookings = {}      # by name; without those who have left
        self.waiting_list = []
        self.output = []
        # command: (function, kinds of its fields); * means any number of them
        self.commands = {
            "room": (self.add_room, "ROOM BEDS PRICE FEATURE*"),
            "drop": (self.drop_rule, "NAME"),
            "book": (self.book, "NAME GUESTS DAY DAY FEATURE*"),
            "change": (self.change, "NAME DAY DAY"),
            "pin": (self.pin, "NAME"),
            "cancel": (self.cancel, "NAME"),
            "leave": (self.leave, "NAME"),
            "close": (self.close, "ROOM DAY DAY"),
            "open": (self.open, "ROOM"),
            "day": (self.go_to_day, "DAY"),
            "bill": (self.bill, "NAME"),
            "waiting": (self.show_waiting, ""),
            "free": (self.show_free, "DAY DAY"),
            "plan": (self.plan, "DAY DAY"),
            "report": (self.report, "DAY DAY"),
        }

    def execute(self, line):
        """Carry out a line that is not blank; returns the lines to print."""
        self.output = []
        word, *fields = line.split()
        if word == "rule":
            if not fields:
                raise CommandError("wrong number of fields")
            self.add_rule(parse_field(fields[0], "NAME"), fields[1:])
            return self.output
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        function, form = self.commands[word]
        kinds = form.split()
        if kinds and kinds[-1].endswith("*"):
            repeated = kinds.pop()[:-1]
            kinds += [repeated] * (len(fields) - len(kinds))
        if len(fields) != len(kinds):
            raise CommandError("wrong number of fields")
        function(*[parse_field(text, kind) for text, kind in zip(fields, kinds)])
        return self.output

    def find_room(self, number):
        if number not in self.rooms:
            raise CommandError(f"unknown room {number}")
        return self.rooms[number]

    def find_booking(self, name):
        if name not in self.bookings:
            raise CommandError(f"unknown booking {name}")
        return self.bookings[name]

    def find_booking_with_room(self, name):
        booking = self.find_booking(name)
        if booking.room is None:
            raise CommandError(f"{name} is waiting")
        return booking

    def rooms_by_number(self):
        return [self.rooms[number] for number in sorted(self.rooms)]

    # Giving rooms to bookings

    def best_room(self, booking):
        """The best free room for a booking, or None."""
        candidates = [room for room in self.rooms.values()
                      if room.suits(booking) and room.is_free(booking.stay)]
        return min(candidates, default=None,
                   key=lambda room: (room.beds, len(room.features),
                                     room.gap(booking.stay, self.today), room.number))

    @staticmethod
    def give_room(booking, room):
        booking.room = room
        room.fill(booking.stay, booking)

    @staticmethod
    def take_room(booking):
        booking.room.fill(booking.stay, None)
        booking.room = None

    def move(self, booking, room):
        self.give_room(booking, room)
        self.output.append(f"{booking.name} moves to room {room.number}")

    def put_on_waiting_list(self, booking):
        self.waiting_list.append(booking)
        self.output.append(f"{booking.name} waits")

    def confirm(self, booking):
        self.output.append(f"{booking.name}: room {booking.room.number}, "
                           f"total {self.prices.total(booking)}")

    def serve_waiting_list(self):
        still_waiting = []
        for booking in self.waiting_list:
            room = self.best_room(booking)
            if room:
                self.give_room(booking, room)
                self.confirm(booking)
            else:
                still_waiting.append(booking)
        self.waiting_list = still_waiting

    def make_room(self, booking):
        """Move one other booking to get a room; returns this room or None."""
        for room in sorted(self.rooms.values(), key=lambda room: room.rank):
            if not room.suits(booking):
                continue
            if any(room.calendar[night] is CLOSED for night in booking.stay):
                continue
            others = room.bookings_in(booking.stay)
            if len(others) != 1 or others[0].arrived or others[0].pinned:
                continue
            other = others[0]
            # The present room of the other booking is not free for it.
            new_room = self.best_room(other)
            if new_room:
                self.take_room(other)
                self.move(other, new_room)
                return room
        return None

    # Commands for rooms and rules

    def add_room(self, number, beds, price, *features):
        if number in self.rooms:
            raise CommandError(f"room {number} already exists")
        check_features_differ(features)
        self.rooms[number] = Room(number, beds, price, list(features))
        self.serve_waiting_list()

    def add_rule(self, name, words):
        rule = RuleParser(words).parse(name)
        if name in self.prices.rules:
            raise CommandError(f"rule {name} already exists")
        self.prices.rules[name] = rule

    def drop_rule(self, name):
        if name not in self.prices.rules:
            raise CommandError(f"unknown rule {name}")
        del self.prices.rules[name]

    def close(self, number, first, nights):
        room = self.find_room(number)
        check_nights_exist(first, nights, self.today)
        closing = range(first, first + nights)
        for night in closing:
            if room.calendar[night] is CLOSED:
                raise CommandError(f"room {number} is closed in night {night}")
        displaced = room.bookings_in(closing)
        for booking in displaced:
            if booking.arrived:
                raise CommandError(f"{booking.name} is in room {number}")

        for booking in displaced:
            self.take_room(booking)
        room.fill(closing, CLOSED)
        for booking in displaced:
            new_room = self.best_room(booking)
            if new_room:
                self.move(booking, new_room)
            else:
                booking.pinned = False
                self.put_on_waiting_list(booking)
        self.serve_waiting_list()

    def open(self, number):
        room = self.find_room(number)
        closed = [night for night in range(self.today + 1, LAST_NIGHT + 1)
                  if room.calendar[night] is CLOSED]
        if not closed:
            raise CommandError(f"room {number} is not closed")
        room.fill(closed, None)
        self.serve_waiting_list()

    # Commands for bookings

    def book(self, name, guests, first, nights, *wants):
        check_nights_exist(first, nights, self.today)
        if name in self.bookings:
            raise CommandError(f"{name} already has a booking")
        check_features_differ(wants)
        booking = Booking(name, guests, first, nights, list(wants))
        if not any(room.suits(booking) for room in self.rooms.values()):
            raise CommandError("no such room")
        self.bookings[name] = booking
        room = self.best_room(booking) or self.make_room(booking)
        if room:
            self.give_room(booking, room)
            self.confirm(booking)
        else:
            self.put_on_waiting_list(booking)

    def change(self, name, first, nights):
        booking = self.find_booking_with_room(name)
        if booking.arrived:
            raise CommandError(f"{name} has arrived")
        check_nights_exist(first, nights, self.today)

        old_room, old_first, old_nights = booking.room, booking.first, booking.nights
        self.take_room(booking)
        booking.first, booking.nights = first, nights
        if old_room.is_free(booking.stay):
            new_room = old_room
        else:
            new_room = self.best_room(booking)
        if new_room is None:
            booking.first, booking.nights = old_first, old_nights
            self.give_room(booking, old_room)
            raise CommandError(f"no room for {name}")
        self.give_room(booking, new_room)
        self.confirm(booking)
        self.serve_waiting_list()

    def pin(self, name):
        self.find_booking_with_room(name).pinned = True

    def cancel(self, name):
        booking = self.find_booking(name)
        if booking.arrived:
            raise CommandError(f"{name} has arrived")
        if booking.room:
            self.take_room(booking)
        else:
            self.waiting_list.remove(booking)
        del self.bookings[name]
        self.output.append(f"{name} is cancelled")
        self.serve_waiting_list()

    def leave(self, name):
        booking = self.find_booking(name)
        if not booking.arrived:
            raise CommandError(f"{name} has not arrived")
        room = booking.room
        self.take_room(booking)
        booking.nights = max(self.today - booking.first, 1)
        self.give_room(booking, room)
        self.check_out(booking)
        self.serve_waiting_list()

    def check_out(self, booking, prefix=""):
        """The guest pays and leaves; the calendar keeps the nights slept."""
        del self.bookings[booking.name]
        self.output.append(f"{prefix}{booking.name} leaves room {booking.room.number}"
                           f" and pays {self.prices.total(booking)}")

    def go_to_day(self, day):
        if day <= self.today:
            raise CommandError(f"it is day {self.today} already")
        while self.today < day:
            self.today += 1
            self.begin_day()

    def begin_day(self):
        today = self.today
        prefix = f"day {today}: "
        housed = sorted((b for b in self.bookings.values() if b.room),
                        key=lambda booking: booking.room.number)
        for booking in housed:
            if booking.last == today - 1:
                self.check_out(booking, prefix)
        for booking in self.waiting_list:
            if booking.first == today:
                del self.bookings[booking.name]
                self.output.append(f"{prefix}{booking.name} gives up")
        self.waiting_list = [b for b in self.waiting_list if b.first != today]
        for booking in housed:
            if booking.first == today:
                booking.arrived = True
                self.output.append(
                    f"{prefix}{booking.name} arrives in room {booking.room.number}")

    # Commands that only print

    def bill(self, name):
        booking = self.find_booking_with_room(name)
        self.output.append(
            f"{name}: room {booking.room.number}, {booking.nights} nights")
        for (price, applied), group in groupby(
                booking.stay, key=lambda night: self.prices.night(booking, night)):
            nights = list(group)
            when = f"{nights[0]}-{nights[-1]}" if len(nights) > 1 else f"{nights[0]}"
            rules = f" ({', '.join(applied)})" if applied else ""
            self.output.append(f"  {when}: {len(nights)} x {price}"
                               f" = {len(nights) * price}{rules}")
        self.output.append(f"  total {self.prices.total(booking)}")

    def show_waiting(self):
        for booking in self.waiting_list:
            wants = f", wants {' '.join(booking.wants)}" if booking.wants else ""
            self.output.append(f"{booking.name}: {booking.guests} guests, "
                               f"nights {booking.first}-{booking.last}{wants}")
        if not self.waiting_list:
            self.output.append("nobody waits")

    def show_free(self, first, nights):
        check_nights_exist(first, nights, self.today)
        wanted = range(first, first + nights)
        free = [str(room.number) for room in self.rooms_by_number()
                if room.is_free(wanted)]
        self.output.append(f"free: {', '.join(free)}" if free else "no room is free")

    def plan(self, first, last):
        if last < first or last - first + 1 > MAX_PLAN_NIGHTS:
            raise CommandError("bad range")
        for room in self.rooms_by_number():
            signs = "".join(map(plan_sign, room.calendar[first:last + 1]))
            self.output.append(f"{room.number} {signs}")
        if not self.rooms:
            self.output.append("no rooms")

    def report(self, first, last):
        if last < first:
            raise CommandError("bad range")
        sold = available = income = 0
        for room in self.rooms.values():
            for night in range(first, last + 1):
                entry = room.calendar[night]
                if entry is CLOSED:
                    continue
                available += 1
                if entry is not None:
                    sold += 1
                    income += self.prices.night(entry, night)[0]
        percent = sold * 100 // available if available else 0
        self.output.append(f"{sold} of {available} nights sold ({percent}%), "
                           f"income {income}")


def plan_sign(entry):
    if entry is None:
        return "."
    if entry is CLOSED:
        return "#"
    return entry.name[0].upper() if entry.arrived else entry.name[0]


def main():
    sys.set_int_max_str_digits(0)   # numbers may have any number of digits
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
