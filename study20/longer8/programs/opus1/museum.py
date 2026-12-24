"""Keep the register of a museum's collection.

What happens to an object as time passes depends only on the object itself.
So moving to a later day does not visit every day: each object names its next
change (Item.next_change), and the notices are put in order afterwards.
"""
import re
import sys
from typing import NamedTuple

KINDS = ("painting", "sculpture", "paper", "textile")
DELICATE_KINDS = ("paper", "textile")
CLIMATES = ("dry", "normal", "humid")
ANY_CLIMATE = "any"
BEST_GRADE = 5
LOWEST_GOOD_GRADE = 3
MAX_EXPOSURE = 90
DAYS_OF_REST = 180


class MuseumError(Exception):
    """An error in one command; the text is the message to print."""


# ---------------------------------------------------------------- places

class Store(NamedTuple):
    since: int

    def describe(self):
        return "in the store"


class Workshop(NamedTuple):
    until: int

    def describe(self):
        return f"in the workshop until day {self.until}"


class Loan(NamedTuple):
    partner: "Partner"
    until: int

    def describe(self):
        return f"on loan to {self.partner.name} until day {self.until}"


class Hanging(NamedTuple):
    room: "Room"
    since: int

    def describe(self):
        return f"in {self.room.name}"


# ---------------------------------------------------------------- register

class Holder:
    """A room or partner, with the objects it has in order of their coming."""

    def __init__(self, name):
        self.name = name
        self.items = []

    def value(self):
        return sum(item.value for item in self.items)


class Room(Holder):
    def __init__(self, name, capacity, climate):
        super().__init__(name)
        self.capacity = capacity
        self.climate = climate

    def is_full(self):
        return len(self.items) >= self.capacity


class Partner(Holder):
    def __init__(self, name, limit):
        super().__init__(name)
        self.limit = limit
        self.damaged = 0

    def has_overdue_items(self, today):
        return any(item.place.until < today for item in self.items)


class Change(NamedTuple):
    """Something that happens to an object by itself; steps order the changes
    of one day."""
    day: int
    step: int
    action: str  # name of the Item method that carries it out


class Item:
    """An object of the collection."""

    def __init__(self, ident, kind, value, climate, title, today):
        self.ident = ident
        self.kind = kind
        self.value = value
        self.climate = climate
        self.title = title
        self.grade = BEST_GRADE
        self.place = Store(today)
        self.history = []
        self._exposure = 0  # without the days in the present room
        self.record(today, "registered")

    @property
    def is_delicate(self):
        return self.kind in DELICATE_KINDS

    @property
    def is_poor(self):
        return self.grade < LOWEST_GOOD_GRADE

    def is_in(self, place_type):
        return isinstance(self.place, place_type)

    def exposure(self, today):
        if self.is_delicate and self.is_in(Hanging):
            return self._exposure + today - self.place.since
        return self._exposure

    def record(self, day, event):
        self.history.append(f"day {day}: {event}")

    def move(self, place, today):
        """Change the place, keeping rooms, partners and exposure up to date."""
        self._exposure = self.exposure(today)
        old_holder, new_holder = holder_of(self.place), holder_of(place)
        if old_holder:
            old_holder.items.remove(self)
        if new_holder:
            new_holder.items.append(self)
        self.place = place

    # Changes that come with time

    def next_change(self):
        """Return the change that is due if nobody touches the object."""
        place = self.place
        if self.is_in(Workshop):
            return Change(place.until, 1, "finish_repair")
        if self.is_in(Hanging) and self.is_delicate:
            return Change(place.since + MAX_EXPOSURE - self._exposure, 2, "take_down")
        if self.is_in(Store) and self._exposure > 0:
            return Change(place.since + DAYS_OF_REST, 3, "finish_rest")
        if self.is_in(Loan):
            return Change(place.until + 1, 4, "become_overdue")
        return None

    def pass_time(self, today, new_day):
        """Carry out all changes after today up to new_day; yield each with
        its notice, which may be None."""
        done_until = today
        while True:
            change = self.next_change()
            if change is None or not done_until < change.day <= new_day:
                return
            yield change, getattr(self, change.action)(change.day)
            done_until = change.day

    def finish_repair(self, day):
        self.move(Store(day), day)
        self.grade = BEST_GRADE
        self.record(day, "repaired")
        return "is repaired"

    def take_down(self, day):
        self.move(Store(day), day)
        self.record(day, "taken down to rest")
        return "is taken down to rest"

    def finish_rest(self, day):
        self._exposure = 0
        self.record(day, "rested")
        return None

    def become_overdue(self, day):
        return f"is overdue from {self.place.partner.name}"


def holder_of(place):
    if isinstance(place, Hanging):
        return place.room
    if isinstance(place, Loan):
        return place.partner
    return None


# ---------------------------------------------------------------- fields

def number_field(low, high):
    def parse(text):
        match = re.fullmatch(r"0*([0-9]{1,6})", text)
        if match and low <= int(match[1]) <= high:
            return int(match[1])
        raise ValueError(text)
    return parse


def pattern_field(pattern):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise ValueError(text)
        return text
    return parse


def choice_field(*choices):
    return pattern_field("|".join(choices))


NAME = pattern_field("[a-z]+")
IDENT = pattern_field("[A-Z][0-9]{1,4}")
WORD = pattern_field(".+")
GRADE = number_field(1, BEST_GRADE)
DAY = number_field(1, 99999)


# ---------------------------------------------------------------- commands

class Museum:
    """The register; every command is a method that returns its output lines."""

    FIELDS = {
        "room": [NAME, number_field(1, 99), choice_field(*CLIMATES)],
        "partner": [NAME, number_field(0, 999999)],
        "object": [IDENT, choice_field(*KINDS), number_field(1, 999999),
                   choice_field(*CLIMATES, ANY_CLIMATE), WORD],
        "day": [DAY],
        "hang": [IDENT, NAME],
        "store": [IDENT],
        "inspect": [IDENT, GRADE],
        "repair": [IDENT, number_field(1, 999)],
        "lend": [IDENT, NAME, DAY],
        "return": [IDENT, GRADE],
        "show": [IDENT],
        "find": [WORD],
        "rooms": [],
        "partners": [],
        "kinds": [],
        "overdue": [],
    }

    def __init__(self):
        self.today = 1
        self.rooms = {}
        self.partners = {}
        self.items = {}

    def run_line(self, line):
        command, *words = line.split()
        if command not in self.FIELDS:
            raise MuseumError(f"unknown command {command}")
        parsers = self.FIELDS[command]
        if command == "object" and len(words) > len(parsers):
            title_start = len(parsers) - 1
            words = words[:title_start] + [" ".join(words[title_start:])]
        if len(words) != len(parsers):
            raise MuseumError("wrong number of fields")
        values = []
        for parse, word in zip(parsers, words):
            try:
                values.append(parse(word))
            except ValueError:
                raise MuseumError(f"bad field {word}") from None
        return getattr(self, f"_run_{command}")(*values) or []

    # Lookups and checks

    def _item(self, ident):
        if ident not in self.items:
            raise MuseumError(f"unknown object {ident}")
        return self.items[ident]

    def _room(self, name):
        if name not in self.rooms:
            raise MuseumError(f"unknown room {name}")
        return self.rooms[name]

    def _partner(self, name):
        if name not in self.partners:
            raise MuseumError(f"unknown partner {name}")
        return self.partners[name]

    @staticmethod
    def _require_here(item):
        if item.is_in(Loan):
            raise MuseumError(f"{item.ident} is on loan")
        if item.is_in(Workshop):
            raise MuseumError(f"{item.ident} is in the workshop")

    @staticmethod
    def _require_good_condition(item):
        if item.is_poor:
            raise MuseumError(f"{item.ident} is in poor condition")

    # Commands that change the register

    def _run_room(self, name, capacity, climate):
        if name in self.rooms:
            raise MuseumError(f"room {name} already exists")
        self.rooms[name] = Room(name, capacity, climate)

    def _run_partner(self, name, limit):
        if name in self.partners:
            raise MuseumError(f"partner {name} already exists")
        self.partners[name] = Partner(name, limit)

    def _run_object(self, ident, kind, value, climate, title):
        if ident in self.items:
            raise MuseumError(f"object {ident} already exists")
        self.items[ident] = Item(ident, kind, value, climate, title, self.today)

    def _run_day(self, new_day):
        if new_day <= self.today:
            raise MuseumError("the day must move forward")
        notices = []
        for item in self.items.values():
            for change, text in item.pass_time(self.today, new_day):
                if text:
                    notices.append((change.day, change.step, f"{item.ident} {text}"))
        self.today = new_day
        # The sort is stable, so equal steps stay in order of registration.
        notices.sort(key=lambda notice: notice[:2])
        return [f"day {day}: {text}" for day, _, text in notices]

    def _run_hang(self, ident, room_name):
        item, room = self._item(ident), self._room(room_name)
        self._require_here(item)
        if item.is_in(Hanging) and item.place.room is room:
            raise MuseumError(f"{ident} is already in {room.name}")
        self._require_good_condition(item)
        if item.climate not in (ANY_CLIMATE, room.climate):
            raise MuseumError(f"{room.name} has the wrong climate")
        if item.exposure(self.today) >= MAX_EXPOSURE:
            raise MuseumError(f"{ident} needs rest")
        if room.is_full():
            raise MuseumError(f"{room.name} is full")
        item.move(Hanging(room, self.today), self.today)
        item.record(self.today, f"hung in {room.name}")

    def _move_to_store(self, item):
        item.move(Store(self.today), self.today)
        item.record(self.today, "moved to the store")

    def _run_store(self, ident):
        item = self._item(ident)
        self._require_here(item)
        if item.is_in(Store):
            raise MuseumError(f"{ident} is already in the store")
        self._move_to_store(item)

    def _run_inspect(self, ident, grade):
        item = self._item(ident)
        self._require_here(item)
        item.grade = grade
        item.record(self.today, f"inspected, grade {grade}")
        if item.is_poor and item.is_in(Hanging):
            self._move_to_store(item)
            return [f"{ident} moved to the store"]
        return []

    def _run_repair(self, ident, days):
        item = self._item(ident)
        self._require_here(item)
        if item.grade == BEST_GRADE:
            raise MuseumError(f"{ident} needs no repair")
        until = self.today + days
        item.move(Workshop(until), self.today)
        item.record(self.today, f"to the workshop until day {until}")

    def _run_lend(self, ident, partner_name, until):
        item, partner = self._item(ident), self._partner(partner_name)
        self._require_here(item)
        self._require_good_condition(item)
        if until <= self.today:
            raise MuseumError("the return day must be in the future")
        if partner.has_overdue_items(self.today):
            raise MuseumError(f"{partner.name} has overdue objects")
        if partner.value() + item.value > partner.limit:
            raise MuseumError(f"{partner.name} would exceed the limit")
        item.move(Loan(partner, until), self.today)
        item.record(self.today, f"lent to {partner.name} until day {until}")

    def _run_return(self, ident, grade):
        item = self._item(ident)
        if not item.is_in(Loan):
            raise MuseumError(f"{ident} is not on loan")
        partner, old_grade = item.place.partner, item.grade
        item.move(Store(self.today), self.today)
        item.grade = grade
        item.record(self.today, f"returned by {partner.name}, grade {grade}")
        if grade < old_grade:
            partner.damaged += 1
            return [f"{ident} came back damaged, {old_grade} to {grade}"]
        return []

    # Reports

    def _run_show(self, ident):
        item = self._item(ident)
        state = f"  {item.place.describe()}, grade {item.grade}"
        if item.is_delicate:
            state += f", exposure {item.exposure(self.today)}"
        return [f"{ident} {item.title} ({item.kind}, value {item.value})", state,
                *(f"  {event}" for event in item.history)]

    def _run_find(self, text):
        found = [f"{item.ident} {item.title}" for item in self.items.values()
                 if text.lower() in item.title.lower()]
        return found or ["nothing found"]

    def _run_rooms(self):
        output = []
        for room in self.rooms.values():
            output.append(f"{room.name} ({room.climate}): {len(room.items)} "
                          f"of {room.capacity}, value {room.value()}")
            output += [f"  {item.ident} {item.title}" for item in room.items]
        return output or ["no rooms"]

    def _run_partners(self):
        return [f"{partner.name}: {len(partner.items)} objects, value {partner.value()} "
                f"of {partner.limit}, {partner.damaged} damaged"
                for partner in self.partners.values()] or ["no partners"]

    def _run_kinds(self):
        output = []
        for kind in KINDS:
            items = [item for item in self.items.values() if item.kind == kind]
            on_show = sum(item.is_in(Hanging) for item in items)
            poor = sum(item.is_poor for item in items)
            value = sum(item.value for item in items)
            output.append(f"{kind}: {len(items)} objects, {on_show} on show, "
                          f"{poor} poor, value {value}")
        return output

    def _run_overdue(self):
        overdue = [item for item in self.items.values()
                   if item.is_in(Loan) and item.place.until < self.today]
        overdue.sort(key=lambda item: item.place.until)
        return [f"{item.ident} from {item.place.partner.name}, "
                f"{self.today - item.place.until} days"
                for item in overdue] or ["nothing overdue"]


def main():
    museum = Museum()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            for output in museum.run_line(line):
                print(output)
        except MuseumError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
