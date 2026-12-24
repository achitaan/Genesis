#!/usr/bin/env python3
"""Run the desk of a hotel (commands are read from stdin)."""

import re
import sys
from dataclasses import dataclass, field
from itertools import groupby

LAST_NIGHT = 400
MAX_PLAN_NIGHTS = 100


class CommandError(Exception):
    """A command that cannot be carried out; the message is what gets printed."""


# --------------------------------------------------------------------------
# Data.


@dataclass
class Room:
    number: int
    beds: int
    price: int
    features: frozenset
    closed: set = field(default_factory=set)  # nights

    @property
    def rank(self):
        return self.beds, len(self.features)


@dataclass
class Booking:
    name: str
    guests: int
    first: int
    nights: int
    features: list  # wanted, in the order given
    room: Room | None = None  # None while waiting
    pinned: bool = False

    @property
    def stay(self):
        return range(self.first, self.first + self.nights)

    def overlaps(self, nights):
        return self.first < nights.stop and nights.start < self.first + self.nights

    def suits(self, room):
        return room.beds >= self.guests and room.features.issuperset(self.features)


@dataclass(frozen=True)
class Condition:
    kind: str
    args: tuple

    def holds(self, night, booking, room):
        if self.kind == "nights":
            return self.args[0] <= night <= self.args[1]
        if self.kind == "every":
            return night % self.args[0] == self.args[1]
        if self.kind == "stay":
            return booking.nights >= self.args[0]
        if self.kind == "from":
            return night - booking.first + 1 >= self.args[0]
        if self.kind == "guests":
            return booking.guests >= self.args[0]
        if self.kind == "beds":
            return room.beds == self.args[0]
        return self.args[0] in room.features


@dataclass(frozen=True)
class Rule:
    name: str
    effect: str
    amount: int
    final: bool
    conditions: tuple

    def apply(self, price):
        if self.effect == "plus":
            return price + self.amount
        if self.effect == "minus":
            return max(0, price - self.amount)
        if self.effect == "percent":
            return price * self.amount // 100
        return self.amount


# --------------------------------------------------------------------------
# Reading fields.


def number_in(text, low, high):
    """The value of a number from low to high, or None."""
    if not re.fullmatch("[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)):
        return None
    value = int(digits)
    return value if low <= value <= high else None


def word(text):
    return text if re.fullmatch("[a-z]+", text) else None


def numbers(low, high):
    return lambda text: number_in(text, low, high)


ROOM = numbers(1, 9999)
SMALL = numbers(1, 9)
PRICE = numbers(1, 100000)
DAY = numbers(1, LAST_NIGHT)

# Command -> (readers of the fixed fields, reader of further fields or None).
SIGNATURES = {
    "room": ((ROOM, SMALL, PRICE), word),
    "drop": ((word,), None),
    "book": ((word, SMALL, DAY, DAY), word),
    "change": ((word, DAY, DAY), None),
    "pin": ((word,), None),
    "cancel": ((word,), None),
    "leave": ((word,), None),
    "close": ((ROOM, DAY, DAY), None),
    "open": ((ROOM,), None),
    "day": ((DAY,), None),
    "bill": ((word,), None),
    "waiting": ((), None),
    "free": ((DAY, DAY), None),
    "plan": ((DAY, DAY), None),
    "report": ((DAY, DAY), None),
}


def parse_condition(words):
    """One condition from the start of `words`; returns it and the rest."""
    readers = {
        "nights": (DAY, DAY), "every": (numbers(2, LAST_NIGHT), numbers(0, 399)),
        "stay": (DAY,), "from": (DAY,), "guests": (SMALL,), "beds": (SMALL,),
        "with": (word,),
    }
    if not words or words[0] not in readers:
        return None
    kind = words[0]
    count = len(readers[kind])
    if len(words) <= count:
        return None
    args = tuple(read(text) for read, text in zip(readers[kind], words[1:]))
    if None in args:
        return None
    if kind == "nights" and args[0] > args[1]:
        return None
    if kind == "every" and args[1] >= args[0]:
        return None
    return Condition(kind, args), words[count + 1:]


def parse_rule(name, words):
    """The rule described by the words after its name, or None if malformed."""
    if len(words) < 2 or words[0] not in ("plus", "minus", "percent", "price"):
        return None
    effect, amount = words[0], PRICE(words[1])
    if amount is None:
        return None
    rest = words[2:]
    final = rest[:1] == ["final"]
    if final:
        rest = rest[1:]
    conditions = []
    joiner = "if"
    while rest:
        if rest[0] != joiner:
            return None
        parsed = parse_condition(rest[1:])
        if parsed is None:
            return None
        condition, rest = parsed
        conditions.append(condition)
        joiner = "and"
    return Rule(name, effect, amount, final, tuple(conditions))


# --------------------------------------------------------------------------
# The hotel.


class Hotel:
    def __init__(self):
        self.today = 0
        self.rooms = {}  # number -> Room
        self.rules = {}  # name -> Rule, in the order given
        self.bookings = {}  # name -> Booking, including waiting ones
        self.waiting = []  # Booking objects
        self.past = []  # bookings whose guests have left

    # -- prices ----------------------------------------------------------------

    def night_price(self, booking, night):
        """The price of a night and the names of the rules applied."""
        room = booking.room
        price = room.price
        applied = []
        for rule in self.rules.values():
            if all(c.holds(night, booking, room) for c in rule.conditions):
                price = rule.apply(price)
                applied.append(rule.name)
                if rule.final:
                    break
        return price, tuple(applied)

    def total(self, booking):
        return sum(self.night_price(booking, night)[0] for night in booking.stay)

    def confirmation(self, booking):
        return (f"{booking.name}: room {booking.room.number}, "
                f"total {self.total(booking)}")

    # -- occupancy ---------------------------------------------------------------

    def arrived(self, booking):
        return booking.room is not None and booking.first <= self.today

    def occupants(self, room, nights, ignore=None):
        return [b for b in self.bookings.values()
                if b.room is room and b is not ignore and b.overlaps(nights)]

    def is_free(self, room, nights, ignore=None):
        return (room.closed.isdisjoint(nights)
                and not self.occupants(room, nights, ignore))

    def gap(self, room, booking):
        """Free nights directly before and after the booking's stay."""
        taken = set(room.closed)
        for other in self.bookings.values():
            if other.room is room and other is not booking:
                taken.update(other.stay)
        total = 0
        before = booking.first - 1
        while before > self.today and before not in taken:
            total += 1
            before -= 1
        after = booking.first + booking.nights
        while after <= LAST_NIGHT and after not in taken:
            total += 1
            after += 1
        return total

    def best_room(self, booking, exclude=None):
        """The best free room, ignoring the booking's own present nights."""
        candidates = [
            room for room in self.rooms.values()
            if room is not exclude and booking.suits(room)
            and self.is_free(room, booking.stay, ignore=booking)]
        return min(candidates, default=None,
                   key=lambda r: (*r.rank, self.gap(r, booking), r.number))

    def make_space(self, booking):
        """Move one other booking so that this one gets a room, if possible.

        Returns the line about the move, or None.
        """
        suitable = sorted((r for r in self.rooms.values() if booking.suits(r)),
                          key=lambda r: (*r.rank, r.number))
        for room in suitable:
            if not room.closed.isdisjoint(booking.stay):
                continue
            others = self.occupants(room, booking.stay)
            if len(others) != 1:
                continue
            other = others[0]
            if self.arrived(other) or other.pinned:
                continue
            target = self.best_room(other, exclude=room)
            if target is None:
                continue
            other.room = target
            booking.room = room
            return f"{other.name} moves to room {target.number}"
        return None

    def serve_waiting(self):
        output = []
        for booking in list(self.waiting):
            room = self.best_room(booking)
            if room is not None:
                booking.room = room
                self.waiting.remove(booking)
                output.append(self.confirmation(booking))
        return output

    def check_out(self, booking):
        del self.bookings[booking.name]
        self.past.append(booking)

    # -- checks ------------------------------------------------------------------

    def check_nights(self, first, nights):
        if first <= self.today:
            raise CommandError(f"too late for night {first}")
        if first + nights - 1 > LAST_NIGHT:
            raise CommandError("beyond night 400")

    def booking(self, name):
        if name not in self.bookings:
            raise CommandError(f"unknown booking {name}")
        return self.bookings[name]

    def booking_with_room(self, name):
        booking = self.booking(name)
        if booking.room is None:
            raise CommandError(f"{name} is waiting")
        return booking

    def room(self, number):
        if number not in self.rooms:
            raise CommandError(f"unknown room {number}")
        return self.rooms[number]

    @staticmethod
    def check_features(features):
        seen = set()
        for feature in features:
            if feature in seen:
                raise CommandError(f"feature {feature} is given twice")
            seen.add(feature)

    # -- commands ----------------------------------------------------------------

    def execute(self, line):
        command, *words = line.split()
        if command == "rule":
            return self.do_rule(words)
        if command not in SIGNATURES:
            raise CommandError(f"unknown command {command}")
        fixed, further = SIGNATURES[command]
        if len(words) < len(fixed) or (further is None and len(words) > len(fixed)):
            raise CommandError("wrong number of fields")
        readers = list(fixed) + [further] * (len(words) - len(fixed))
        values = []
        for read, text in zip(readers, words):
            value = read(text)
            if value is None:
                raise CommandError(f"bad field {text}")
            values.append(value)
        return getattr(self, "do_" + command)(*values)

    def do_room(self, number, beds, price, *features):
        if number in self.rooms:
            raise CommandError(f"room {number} already exists")
        self.check_features(features)
        self.rooms[number] = Room(number, beds, price, frozenset(features))
        return self.serve_waiting()

    def do_rule(self, words):
        if not words:
            raise CommandError("wrong number of fields")
        name, *rest = words
        if not word(name):
            raise CommandError(f"bad field {name}")
        rule = parse_rule(name, rest)
        if rule is None:
            raise CommandError("malformed rule")
        if name in self.rules:
            raise CommandError(f"rule {name} already exists")
        self.rules[name] = rule
        return []

    def do_drop(self, name):
        if name not in self.rules:
            raise CommandError(f"unknown rule {name}")
        del self.rules[name]
        return []

    def do_book(self, name, guests, first, nights, *features):
        self.check_nights(first, nights)
        if name in self.bookings:
            raise CommandError(f"{name} already has a booking")
        self.check_features(features)
        booking = Booking(name, guests, first, nights, list(features))
        if not any(booking.suits(room) for room in self.rooms.values()):
            raise CommandError("no such room")
        output = []
        booking.room = self.best_room(booking)
        if booking.room is None:
            moved = self.make_space(booking)
            if moved:
                output.append(moved)
        self.bookings[name] = booking
        if booking.room is None:
            self.waiting.append(booking)
            return [f"{name} waits"]
        return output + [self.confirmation(booking)]

    def do_change(self, name, first, nights):
        booking = self.booking_with_room(name)
        if self.arrived(booking):
            raise CommandError(f"{name} has arrived")
        self.check_nights(first, nights)
        old = booking.first, booking.nights
        booking.first, booking.nights = first, nights
        if not self.is_free(booking.room, booking.stay, ignore=booking):
            room = self.best_room(booking)
            if room is None:
                booking.first, booking.nights = old
                raise CommandError(f"no room for {name}")
            booking.room = room
        return [self.confirmation(booking)] + self.serve_waiting()

    def do_pin(self, name):
        self.booking_with_room(name).pinned = True
        return []

    def do_cancel(self, name):
        booking = self.booking(name)
        if self.arrived(booking):
            raise CommandError(f"{name} has arrived")
        del self.bookings[name]
        if booking.room is None:
            self.waiting.remove(booking)
        return [f"{name} is cancelled"] + self.serve_waiting()

    def do_leave(self, name):
        booking = self.booking(name)
        if not self.arrived(booking):
            raise CommandError(f"{name} has not arrived")
        booking.nights = max(1, self.today - booking.first)
        self.check_out(booking)
        line = (f"{name} leaves room {booking.room.number} "
                f"and pays {self.total(booking)}")
        return [line] + self.serve_waiting()

    def do_close(self, number, first, nights):
        room = self.room(number)
        self.check_nights(first, nights)
        span = range(first, first + nights)
        for night in span:
            if night in room.closed:
                raise CommandError(f"room {number} is closed in night {night}")
        affected = sorted(self.occupants(room, span), key=lambda b: b.first)
        for booking in affected:
            if self.arrived(booking):
                raise CommandError(f"{booking.name} is in room {number}")
        room.closed.update(span)
        for booking in affected:
            booking.room = None
        output = []
        for booking in affected:
            booking.room = self.best_room(booking)
            if booking.room is None:
                booking.pinned = False
                self.waiting.append(booking)
                output.append(f"{booking.name} waits")
            else:
                output.append(f"{booking.name} moves to room {booking.room.number}")
        return output + self.serve_waiting()

    def do_open(self, number):
        room = self.room(number)
        past = {night for night in room.closed if night <= self.today}
        if past == room.closed:
            raise CommandError(f"room {number} is not closed")
        room.closed = past
        return self.serve_waiting()

    def do_day(self, day):
        if day <= self.today:
            raise CommandError(f"it is day {self.today} already")
        output = []
        while self.today < day:
            self.today += 1
            output += self.pass_day()
        return output

    def pass_day(self):
        """Everything that happens on the current day."""
        today = self.today
        output = []
        with_room = sorted((b for b in self.bookings.values() if b.room),
                           key=lambda b: b.room.number)
        for booking in with_room:
            if booking.first + booking.nights == today:
                output.append(
                    f"day {today}: {booking.name} leaves room "
                    f"{booking.room.number} and pays {self.total(booking)}")
                self.check_out(booking)
        for booking in [b for b in self.waiting if b.first == today]:
            self.waiting.remove(booking)
            del self.bookings[booking.name]
            output.append(f"day {today}: {booking.name} gives up")
        output += [f"day {today}: {b.name} arrives in room {b.room.number}"
                   for b in with_room if b.first == today]
        return output

    def do_bill(self, name):
        booking = self.booking_with_room(name)
        output = [f"{name}: room {booking.room.number}, {booking.nights} nights"]
        total = 0
        for (price, rules), group in groupby(
                booking.stay, key=lambda night: self.night_price(booking, night)):
            nights = list(group)
            count = len(nights)
            span = str(nights[0]) if count == 1 else f"{nights[0]}-{nights[-1]}"
            line = f"  {span}: {count} x {price} = {count * price}"
            if rules:
                line += f" ({', '.join(rules)})"
            output.append(line)
            total += count * price
        return output + [f"  total {total}"]

    def do_waiting(self):
        output = []
        for booking in self.waiting:
            line = (f"{booking.name}: {booking.guests} guests, "
                    f"nights {booking.first}-{booking.stay[-1]}")
            if booking.features:
                line += ", wants " + " ".join(booking.features)
            output.append(line)
        return output or ["nobody waits"]

    def do_free(self, first, nights):
        self.check_nights(first, nights)
        span = range(first, first + nights)
        free = [str(n) for n in sorted(self.rooms)
                if self.is_free(self.rooms[n], span)]
        return ["free: " + ", ".join(free) if free else "no room is free"]

    def occupied_nights(self):
        """(room number, night) -> booking, for present and past stays."""
        result = {}
        current = (b for b in self.bookings.values() if b.room)
        for booking in (*self.past, *current):
            for night in booking.stay:
                result[booking.room.number, night] = booking
        return result

    def do_plan(self, first, last):
        if last < first or last - first + 1 > MAX_PLAN_NIGHTS:
            raise CommandError("bad range")
        occupied = self.occupied_nights()
        output = []
        for number in sorted(self.rooms):
            marks = []
            for night in range(first, last + 1):
                booking = occupied.get((number, night))
                if booking is not None:
                    letter = booking.name[0]
                    marks.append(letter.upper() if booking.first <= self.today
                                 else letter)
                else:
                    closed = night in self.rooms[number].closed
                    marks.append("#" if closed else ".")
            output.append(f"{number} {''.join(marks)}")
        return output or ["no rooms"]

    def do_report(self, first, last):
        if last < first:
            raise CommandError("bad range")
        span = range(first, last + 1)
        available = sum(len(span) - len(room.closed.intersection(span))
                        for room in self.rooms.values())
        sold = income = 0
        for (_, night), booking in self.occupied_nights().items():
            if night in span:
                sold += 1
                income += self.night_price(booking, night)[0]
        percent = sold * 100 // available if available else 0
        return [f"{sold} of {available} nights sold ({percent}%), income {income}"]


def main():
    hotel = Hotel()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            for output in hotel.execute(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
