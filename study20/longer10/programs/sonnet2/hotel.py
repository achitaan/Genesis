#!/usr/bin/env python3
"""Run the desk of a hotel: rooms, prices, bookings and closed rooms."""

import re
import sys
from dataclasses import dataclass, field

LAST_DAY = 400
MAX_PLAN_NIGHTS = 100


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


@dataclass
class Stay:
    """A booking; its room is None while it is on the waiting list."""

    name: str
    guests: int
    first: int
    nights: int
    features: list
    room: int = None
    pinned: bool = False

    @property
    def span(self):
        return range(self.first, self.first + self.nights)


@dataclass
class Room:
    number: int
    beds: int
    price: int
    features: set
    closed: set = field(default_factory=set)
    # night -> Stay, also for stays that have ended
    occupied: dict = field(default_factory=dict)

    def is_free(self, night):
        return night not in self.occupied and night not in self.closed

    def is_free_for(self, nights):
        return all(map(self.is_free, nights))

    def suits(self, stay):
        return (self.beds >= stay.guests
                and self.features.issuperset(stay.features))

    def preference(self):
        return self.beds, len(self.features), self.number


@dataclass
class Condition:
    kind: str
    arguments: tuple

    def holds(self, room, stay, night):
        first = self.arguments[0]
        if self.kind == "nights":
            return first <= night <= self.arguments[1]
        if self.kind == "every":
            return night % first == self.arguments[1]
        if self.kind == "stay":
            return stay.nights >= first
        if self.kind == "from":
            return night - stay.first + 1 >= first
        if self.kind == "guests":
            return stay.guests >= first
        if self.kind == "beds":
            return room.beds == first
        return first in room.features


@dataclass
class Rule:
    effect: str
    amount: int
    final: bool
    conditions: list

    def applies(self, room, stay, night):
        return all(c.holds(room, stay, night) for c in self.conditions)

    def apply(self, price):
        if self.effect == "plus":
            return price + self.amount
        if self.effect == "minus":
            return max(price - self.amount, 0)
        if self.effect == "percent":
            return price * self.amount // 100
        return self.amount


# --- parsing of fields -------------------------------------------------------

def parse_number(text, low, high):
    """The value of a string of digits if it lies in the range, else None."""
    if not re.fullmatch("[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)) or not low <= int(digits) <= high:
        return None
    return int(digits)


def parse_word(text):
    return text if re.fullmatch("[a-z]+", text) else None


def number(low, high):
    return lambda text: parse_number(text, low, high)


ROOM = number(1, 9999)
SMALL = number(1, 9)
PRICE = number(1, 100000)
DAY = number(1, LAST_DAY)
WORD = parse_word

# Parsers of the arguments of each condition, in order.
CONDITIONS = {
    "nights": (DAY, DAY), "every": (number(2, 400), number(0, 399)),
    "stay": (DAY,), "from": (DAY,), "guests": (SMALL,), "beds": (SMALL,),
    "with": (WORD,),
}


def parse_rule(words):
    """A Rule from the words after its name, or None if malformed."""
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
        if len(rest) < 2 or rest[0] != joiner or rest[1] not in CONDITIONS:
            return None
        parsers = CONDITIONS[rest[1]]
        texts = rest[2:2 + len(parsers)]
        if len(texts) != len(parsers):
            return None
        arguments = tuple(parse(text) for parse, text in zip(parsers, texts))
        if None in arguments:
            return None
        if rest[1] == "nights" and arguments[0] > arguments[1]:
            return None
        if rest[1] == "every" and arguments[1] >= arguments[0]:
            return None
        conditions.append(Condition(rest[1], arguments))
        rest = rest[2 + len(parsers):]
        joiner = "and"
    return Rule(effect, amount, final, conditions)


def check_no_repeats(features):
    """Fail at the first feature that appears a second time."""
    seen = set()
    for feature in features:
        if feature in seen:
            raise CommandError(f"feature {feature} is given twice")
        seen.add(feature)


# --- the hotel ---------------------------------------------------------------

class Hotel:
    # Parsers of the fields; a final "*" allows any number of features.
    SIGNATURES = {
        "room": (ROOM, SMALL, PRICE, "*"),
        "drop": (WORD,),
        "book": (WORD, SMALL, DAY, DAY, "*"),
        "change": (WORD, DAY, DAY),
        "pin": (WORD,), "cancel": (WORD,), "leave": (WORD,), "bill": (WORD,),
        "close": (ROOM, DAY, DAY), "open": (ROOM,), "day": (DAY,),
        "waiting": (), "free": (DAY, DAY), "plan": (DAY, DAY),
        "report": (DAY, DAY),
    }

    def __init__(self):
        self.today = 0
        self.rooms = {}
        self.rules = {}     # name -> Rule, in the order given
        self.bookings = {}  # name -> Stay, without those that have ended
        self.waiting = []
        self.output = []

    def execute(self, words):
        """Run one command and return the lines to print."""
        self.output = []
        command, fields = words[0], words[1:]
        if command == "rule":
            self._do_rule(fields)
        else:
            values = self._parse(command, fields)
            getattr(self, "_do_" + command)(*values)
        return self.output

    def _parse(self, command, fields):
        if command not in self.SIGNATURES:
            raise CommandError(f"unknown command {command}")
        parsers = list(self.SIGNATURES[command])
        if parsers[-1:] == ["*"]:
            parsers.pop()
            fixed = len(parsers)
            parsers += [WORD] * (len(fields) - fixed)
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for parse, text in zip(parsers, fields):
            value = parse(text)
            if value is None:
                raise CommandError(f"bad field {text}")
            values.append(value)
        return values

    def say(self, text):
        self.output.append(text)

    # Lookups and checks

    def _booking(self, name):
        if name not in self.bookings:
            raise CommandError(f"unknown booking {name}")
        return self.bookings[name]

    def _roomed_booking(self, name):
        stay = self._booking(name)
        if stay.room is None:
            raise CommandError(f"{name} is waiting")
        return stay

    def _room(self, room_number):
        if room_number not in self.rooms:
            raise CommandError(f"unknown room {room_number}")
        return self.rooms[room_number]

    def _arrived(self, stay):
        return stay.room is not None and stay.first <= self.today

    def _check_nights(self, first, nights):
        if first <= self.today:
            raise CommandError(f"too late for night {first}")
        if first + nights - 1 > LAST_DAY:
            raise CommandError(f"beyond night {LAST_DAY}")

    # Prices

    def price_of(self, stay, night, room):
        """The price of one night and the names of the rules applied."""
        price = room.price
        applied = []
        for name, rule in self.rules.items():
            if rule.applies(room, stay, night):
                price = rule.apply(price)
                applied.append(name)
                if rule.final:
                    break
        return price, tuple(applied)

    def total(self, stay):
        room = self.rooms[stay.room]
        return sum(self.price_of(stay, night, room)[0] for night in stay.span)

    # Giving out rooms

    def _gap(self, room, stay):
        gap = 0
        for night, step in ((stay.first - 1, -1), (stay.span.stop, 1)):
            while self.today < night <= LAST_DAY and room.is_free(night):
                gap += 1
                night += step
        return gap

    def _best_room(self, stay, excluded=None):
        candidates = [
            room for room in self.rooms.values()
            if room.number != excluded and room.suits(stay)
            and room.is_free_for(stay.span)
        ]
        return min(
            candidates,
            key=lambda r: (r.beds, len(r.features), self._gap(r, stay),
                           r.number),
            default=None)

    def _assign(self, stay, room):
        stay.room = room.number
        for night in stay.span:
            room.occupied[night] = stay

    def _release(self, stay):
        room = self.rooms[stay.room]
        for night in stay.span:
            del room.occupied[night]
        stay.room = None

    def _announce(self, stay):
        self.say(f"{stay.name}: room {stay.room}, total {self.total(stay)}")

    def _move(self, stay, room):
        self._assign(stay, room)
        self.say(f"{stay.name} moves to room {room.number}")

    def _put_on_waiting_list(self, stay):
        stay.pinned = False
        self.waiting.append(stay)
        self.say(f"{stay.name} waits")

    def _serve_waiting_list(self):
        for stay in list(self.waiting):
            room = self._best_room(stay)
            if room:
                self.waiting.remove(stay)
                self._assign(stay, room)
                self._announce(stay)

    def _make_way_for(self, stay):
        """Move one other booking so that a room becomes free, if possible."""
        for room in sorted(self.rooms.values(), key=Room.preference):
            if not room.suits(stay) or room.closed.intersection(stay.span):
                continue
            others = {room.occupied[n].name: room.occupied[n]
                      for n in stay.span if n in room.occupied}
            if len(others) != 1:
                continue
            other, = others.values()
            if self._arrived(other) or other.pinned:
                continue
            target = self._best_room(other, excluded=room.number)
            if target:
                self._release(other)
                self._move(other, target)
                return room
        return None

    # Commands

    def _do_room(self, room_number, beds, price, *features):
        if room_number in self.rooms:
            raise CommandError(f"room {room_number} already exists")
        check_no_repeats(features)
        self.rooms[room_number] = Room(room_number, beds, price, set(features))
        self._serve_waiting_list()

    def _do_rule(self, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        name = fields[0]
        if not parse_word(name):
            raise CommandError(f"bad field {name}")
        rule = parse_rule(fields[1:])
        if rule is None:
            raise CommandError("malformed rule")
        if name in self.rules:
            raise CommandError(f"rule {name} already exists")
        self.rules[name] = rule

    def _do_drop(self, name):
        if name not in self.rules:
            raise CommandError(f"unknown rule {name}")
        del self.rules[name]

    def _do_book(self, name, guests, first, nights, *features):
        self._check_nights(first, nights)
        if name in self.bookings:
            raise CommandError(f"{name} already has a booking")
        check_no_repeats(features)
        stay = Stay(name, guests, first, nights, list(features))
        if not any(room.suits(stay) for room in self.rooms.values()):
            raise CommandError("no such room")
        self.bookings[name] = stay
        room = self._best_room(stay) or self._make_way_for(stay)
        if room:
            self._assign(stay, room)
            self._announce(stay)
        else:
            self._put_on_waiting_list(stay)

    def _do_change(self, name, first, nights):
        stay = self._roomed_booking(name)
        if self._arrived(stay):
            raise CommandError(f"{name} has arrived")
        self._check_nights(first, nights)
        old_room = self.rooms[stay.room]
        old_nights = stay.first, stay.nights
        self._release(stay)
        stay.first, stay.nights = first, nights
        if old_room.is_free_for(stay.span):
            room = old_room
        else:
            room = self._best_room(stay)
        if room is None:
            stay.first, stay.nights = old_nights
            self._assign(stay, old_room)
            raise CommandError(f"no room for {name}")
        self._assign(stay, room)
        self._announce(stay)
        self._serve_waiting_list()

    def _do_pin(self, name):
        self._roomed_booking(name).pinned = True

    def _do_cancel(self, name):
        stay = self._booking(name)
        if self._arrived(stay):
            raise CommandError(f"{name} has arrived")
        if stay.room is None:
            self.waiting.remove(stay)
        else:
            self._release(stay)
        del self.bookings[name]
        self.say(f"{name} is cancelled")
        self._serve_waiting_list()

    def _do_leave(self, name):
        stay = self._booking(name)
        if not self._arrived(stay):
            raise CommandError(f"{name} has not arrived")
        room = self.rooms[stay.room]
        # The first night always remains.
        nights = max(1, self.today - stay.first)
        for night in stay.span[nights:]:
            del room.occupied[night]
        stay.nights = nights
        del self.bookings[name]
        self.say(f"{name} leaves room {stay.room} and pays {self.total(stay)}")
        self._serve_waiting_list()

    def _do_close(self, room_number, first, nights):
        room = self._room(room_number)
        self._check_nights(first, nights)
        span = range(first, first + nights)
        for night in span:
            if night in room.closed:
                raise CommandError(f"room {room_number} is closed in night {night}")
        # One entry per booking, in the order of the first nights.
        affected = list({room.occupied[n].name: room.occupied[n]
                         for n in span if n in room.occupied}.values())
        for stay in affected:
            if self._arrived(stay):
                raise CommandError(f"{stay.name} is in room {room_number}")
        affected.sort(key=lambda stay: stay.first)
        room.closed.update(span)
        for stay in affected:
            self._release(stay)
        for stay in affected:
            target = self._best_room(stay)
            if target:
                self._move(stay, target)
            else:
                self._put_on_waiting_list(stay)
        self._serve_waiting_list()

    def _do_open(self, room_number):
        room = self._room(room_number)
        future = {night for night in room.closed if night > self.today}
        if not future:
            raise CommandError(f"room {room_number} is not closed")
        room.closed -= future
        self._serve_waiting_list()

    def _do_day(self, day):
        if day <= self.today:
            raise CommandError(f"it is day {self.today} already")
        while self.today < day:
            self.today += 1
            self._pass_morning()

    def _pass_morning(self):
        today = self.today
        roomed = sorted(
            (s for s in self.bookings.values() if s.room is not None),
            key=lambda s: s.room)
        for stay in roomed:
            if stay.span.stop == today:
                del self.bookings[stay.name]
                self.say(f"day {today}: {stay.name} leaves room {stay.room} "
                         f"and pays {self.total(stay)}")
        for stay in list(self.waiting):
            if stay.first == today:
                self.waiting.remove(stay)
                del self.bookings[stay.name]
                self.say(f"day {today}: {stay.name} gives up")
        for stay in roomed:
            if stay.first == today:
                self.say(f"day {today}: {stay.name} arrives in "
                         f"room {stay.room}")

    def _do_bill(self, name):
        stay = self._roomed_booking(name)
        room = self.rooms[stay.room]
        self.say(f"{name}: room {stay.room}, {stay.nights} nights")
        groups = []  # [first night, last night, (price, rules)]
        for night in stay.span:
            charge = self.price_of(stay, night, room)
            if groups and groups[-1][2] == charge:
                groups[-1][1] = night
            else:
                groups.append([night, night, charge])
        total = 0
        for first, last, (price, rules) in groups:
            count = last - first + 1
            label = str(first) if count == 1 else f"{first}-{last}"
            line = f"  {label}: {count} x {price} = {count * price}"
            if rules:
                line += f" ({', '.join(rules)})"
            self.say(line)
            total += count * price
        self.say(f"  total {total}")

    def _do_waiting(self):
        for stay in self.waiting:
            line = (f"{stay.name}: {stay.guests} guests, "
                    f"nights {stay.first}-{stay.span[-1]}")
            if stay.features:
                line += f", wants {' '.join(stay.features)}"
            self.say(line)
        if not self.waiting:
            self.say("nobody waits")

    def _do_free(self, first, nights):
        self._check_nights(first, nights)
        span = range(first, first + nights)
        free = [str(n) for n, room in sorted(self.rooms.items())
                if room.is_free_for(span)]
        self.say(f"free: {', '.join(free)}" if free else "no room is free")

    def _do_plan(self, first, last):
        if last < first or last - first + 1 > MAX_PLAN_NIGHTS:
            raise CommandError("bad range")
        for room_number, room in sorted(self.rooms.items()):
            marks = "".join(self._plan_mark(room, night)
                            for night in range(first, last + 1))
            self.say(f"{room_number} {marks}")
        if not self.rooms:
            self.say("no rooms")

    def _plan_mark(self, room, night):
        if night in room.closed:
            return "#"
        stay = room.occupied.get(night)
        if stay is None:
            return "."
        initial = stay.name[0]
        return initial.upper() if stay.first <= self.today else initial

    def _do_report(self, first, last):
        if last < first:
            raise CommandError("bad range")
        sold = available = income = 0
        for room in self.rooms.values():
            for night in range(first, last + 1):
                available += night not in room.closed
                stay = room.occupied.get(night)
                if stay:
                    sold += 1
                    income += self.price_of(stay, night, room)[0]
        percent = 100 * sold // available if available else 0
        self.say(f"{sold} of {available} nights sold ({percent}%), "
                 f"income {income}")


def main():
    hotel = Hotel()
    for line_number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        words = [word for word in raw.rstrip("\r").split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in hotel.execute(words):
                print(output)
        except CommandError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
