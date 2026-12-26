"""Meeting room bookings.

Commands:
  room NAME SEATS [projector] [video] [whiteboard]
  book ROOM DAY START-END PEOPLE OWNER [TITLE...]
  find DAY START-END PEOPLE [feature...]
  suggest DAY MINUTES PEOPLE [feature...]
  cancel ID OWNER
  extend ID MINUTES
  repeat ID WEEKS
  agenda DAY
  week ROOM
  usage

DAY is mon..fri, optionally followed by a week number (mon3 is Monday of
week 3; mon means mon1).  Times are HH:MM in quarter-hour steps.
"""

import bisect
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import count

DAYS = ("mon", "tue", "wed", "thu", "fri")
FEATURES = frozenset({"projector", "video", "whiteboard"})
OPENS, CLOSES = 8 * 60, 18 * 60
WEEKS = 8
TIME_RANGE = re.compile(r"(\d{1,2}):(\d\d)-(\d{1,2}):(\d\d)")
DAY_WORD = re.compile(r"([a-z]{3})(\d*)")


class Rejected(ValueError):
    """Raised when a request is malformed or cannot be honoured."""


@dataclass(frozen=True, order=True)
class Day:
    week: int
    index: int

    def __str__(self):
        return f"{DAYS[self.index]}{self.week}"

    def later(self, weeks):
        return Day(self.week + weeks, self.index)


@dataclass(frozen=True, order=True)
class Slot:
    start: int
    end: int

    def __str__(self):
        return f"{clock(self.start)}-{clock(self.end)}"

    @property
    def minutes(self):
        return self.end - self.start

    def overlaps(self, other):
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Room:
    name: str
    seats: int
    features: frozenset


@dataclass(frozen=True)
class Booking:
    slot: Slot
    ident: int
    room: str
    day: Day
    people: int
    owner: str
    title: str


def clock(minutes):
    hours, rest = divmod(minutes, 60)
    return f"{hours:02}:{rest:02}"


def parse_day(word):
    match = DAY_WORD.fullmatch(word.lower())
    if not match or match[1] not in DAYS:
        raise Rejected(f"bad day '{word}'")
    week = int(match[2] or 1)
    if not 1 <= week <= WEEKS:
        raise Rejected(f"week must be 1 to {WEEKS}")
    return Day(week, DAYS.index(match[1]))


def check_slot(slot):
    if slot.start >= slot.end:
        raise Rejected("a meeting must end after it starts")
    if slot.start < OPENS or slot.end > CLOSES:
        raise Rejected(f"rooms are open {clock(OPENS)}-{clock(CLOSES)}")
    if slot.start % 15 or slot.end % 15:
        raise Rejected("times must be on the quarter hour")
    return slot


def parse_slot(text):
    match = TIME_RANGE.fullmatch(text)
    if not match:
        raise Rejected(f"bad time range '{text}'")
    h1, m1, h2, m2 = map(int, match.groups())
    if m1 > 59 or m2 > 59:
        raise Rejected(f"bad time range '{text}'")
    return check_slot(Slot(h1 * 60 + m1, h2 * 60 + m2))


def positive(text):
    try:
        value = int(text)
    except ValueError:
        raise Rejected(f"'{text}' is not a number") from None
    if value <= 0:
        raise Rejected(f"'{text}' must be positive")
    return value


def parse_features(words):
    wanted = frozenset(w.lower() for w in words)
    if unknown := wanted - FEATURES:
        raise Rejected(f"unknown feature: {', '.join(sorted(unknown))}")
    return wanted


class Calendar:
    def __init__(self):
        self.rooms = {}
        self.diary = defaultdict(list)  # (room, day) -> bookings sorted by slot
        self.by_id = {}
        self.ids = count(1)

    def room(self, name):
        if name not in self.rooms:
            raise Rejected(f"no room called {name}")
        return self.rooms[name]

    def booking(self, text):
        ident = positive(text.lstrip("#"))
        if ident not in self.by_id:
            raise Rejected(f"no booking #{ident}")
        return self.by_id[ident]

    def clash(self, room, day, slot, ignore=None):
        for other in self.diary.get((room, day), []):
            if other.ident != ignore and other.slot.overlaps(slot):
                return other
        return None

    def insert(self, booking):
        bisect.insort(self.diary[booking.room, booking.day], booking, key=lambda b: b.slot)
        self.by_id[booking.ident] = booking

    def remove(self, booking):
        self.diary[booking.room, booking.day].remove(booking)
        del self.by_id[booking.ident]

    def book(self, room_name, day, slot, people, owner, title):
        room = self.room(room_name)
        if people > room.seats:
            raise Rejected(f"{room.name} seats only {room.seats}")
        if other := self.clash(room.name, day, slot):
            raise Rejected(f"{room.name} is taken {other.slot} by {other.owner} (#{other.ident})")
        booking = Booking(slot, next(self.ids), room.name, day, people, owner, title)
        self.insert(booking)
        return booking

    def candidates(self, people, features):
        """Suitable rooms, smallest first so big rooms stay available."""
        fitting = (r for r in self.rooms.values() if r.seats >= people and features <= r.features)
        return sorted(fitting, key=lambda r: (r.seats, len(r.features), r.name))

    def gaps(self, room, day):
        cursor = OPENS
        for booking in self.diary.get((room, day), []):
            if booking.slot.start > cursor:
                yield Slot(cursor, booking.slot.start)
            cursor = max(cursor, booking.slot.end)
        if cursor < CLOSES:
            yield Slot(cursor, CLOSES)

    def earliest(self, day, minutes, rooms):
        options = [
            (gap.start, position, room)
            for position, room in enumerate(rooms)
            for gap in self.gaps(room.name, day)
            if gap.minutes >= minutes
        ]
        if not options:
            return None
        start, _, room = min(options, key=lambda o: o[:2])
        return room, Slot(start, start + minutes)


def describe(booking):
    title = booking.title or "(no title)"
    return f"#{booking.ident} {booking.room} {booking.day} {booking.slot} {booking.owner} ({booking.people}) {title}"


def handle(calendar, words):
    match words:
        case ["room", name, seats, *features]:
            if name in calendar.rooms:
                raise Rejected(f"room {name} already exists")
            calendar.rooms[name] = Room(name, positive(seats), parse_features(features))
        case ["book", room, day, times, people, owner, *title]:
            booking = calendar.book(
                room, parse_day(day), parse_slot(times), positive(people), owner, " ".join(title)
            )
            print("booked", describe(booking))
        case ["find", day, times, people, *features]:
            when, slot = parse_day(day), parse_slot(times)
            free = [
                r.name
                for r in calendar.candidates(positive(people), parse_features(features))
                if not calendar.clash(r.name, when, slot)
            ]
            print(f"free {when} {slot}: {', '.join(free) or 'none'}")
        case ["suggest", day, minutes, people, *features]:
            when, length = parse_day(day), positive(minutes)
            if length % 15:
                raise Rejected("length must be a multiple of 15 minutes")
            rooms = calendar.candidates(positive(people), parse_features(features))
            if found := calendar.earliest(when, length, rooms):
                room, slot = found
                print(f"suggest {room.name} on {when} at {slot}")
            else:
                print(f"no room has {length} free minutes on {when}")
        case ["cancel", ident, owner]:
            booking = calendar.booking(ident)
            if booking.owner != owner:
                raise Rejected(f"booking #{booking.ident} belongs to {booking.owner}")
            calendar.remove(booking)
            print(f"cancelled #{booking.ident}")
        case ["extend", ident, minutes]:
            extend(calendar, calendar.booking(ident), positive(minutes))
        case ["repeat", ident, weeks]:
            repeat(calendar, calendar.booking(ident), positive(weeks))
        case ["agenda", day]:
            agenda(calendar, parse_day(day))
        case ["week", room]:
            week_view(calendar, calendar.room(room))
        case ["usage"]:
            usage(calendar)
        case [("room" | "book" | "find" | "suggest" | "cancel" | "extend" | "repeat" | "agenda" | "week" | "usage") as verb, *_]:
            raise Rejected(f"wrong arguments for '{verb}'")
        case [verb, *_]:
            raise Rejected(f"unknown command '{verb}'")


def extend(calendar, booking, minutes):
    longer = check_slot(Slot(booking.slot.start, booking.slot.end + minutes))
    if other := calendar.clash(booking.room, booking.day, longer, ignore=booking.ident):
        raise Rejected(f"cannot extend into #{other.ident} at {other.slot}")
    calendar.remove(booking)
    calendar.insert(replace(booking, slot=longer))
    print(f"extended #{booking.ident} to {longer}")


def repeat(calendar, booking, weeks):
    if booking.day.week + weeks > WEEKS:
        raise Rejected(f"the calendar only runs to week {WEEKS}")
    made, skipped = [], []
    for offset in range(1, weeks + 1):
        day = booking.day.later(offset)
        if calendar.clash(booking.room, day, booking.slot):
            skipped.append(str(day))
            continue
        copy = replace(booking, ident=next(calendar.ids), day=day)
        calendar.insert(copy)
        made.append(f"#{copy.ident} {day}")
    print(f"repeated #{booking.ident}: {', '.join(made) or 'nothing booked'}")
    if skipped:
        print(f"  clashes on {', '.join(skipped)}")


def agenda(calendar, day):
    print(f"Agenda for {day}")
    entries = [b for (_, d), items in calendar.diary.items() if d == day for b in items]
    if not entries:
        print("  nothing booked")
    for booking in sorted(entries, key=lambda b: (b.slot.start, b.room)):
        print("  " + describe(booking))


def week_view(calendar, room):
    print(f"{room.name}: {room.seats} seats; {', '.join(sorted(room.features)) or 'no equipment'}")
    weeks = sorted({d.week for (name, d), items in calendar.diary.items() if name == room.name and items})
    for week in weeks:
        for index in range(len(DAYS)):
            day = Day(week, index)
            row = ["."] * ((CLOSES - OPENS) // 15)
            for booking in calendar.diary.get((room.name, day), []):
                for quarter in range((booking.slot.start - OPENS) // 15, (booking.slot.end - OPENS) // 15):
                    row[quarter] = "#"
            print(f"  {str(day):<5}|{''.join(row)}|")


def usage(calendar):
    minutes = defaultdict(int)
    hosts = defaultdict(int)
    for booking in calendar.by_id.values():
        minutes[booking.room] += booking.slot.minutes
        hosts[booking.owner] += 1
    for name in sorted(calendar.rooms, key=lambda n: (-minutes[n], n)):
        print(f"{name:<10} {minutes[name] / 60:6.2f} h")
    if hosts:
        top, number = min(hosts.items(), key=lambda kv: (-kv[1], kv[0]))
        print(f"busiest organiser: {top} with {number} bookings")


def main():
    calendar = Calendar()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or line.lstrip().startswith("#"):
            continue
        try:
            handle(calendar, words)
        except Rejected as reason:
            print(f"line {number}: rejected: {reason}")


if __name__ == "__main__":
    main()
