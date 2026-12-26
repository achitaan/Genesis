"""Keep the register of a museum's collection."""
import re
import sys
from dataclasses import dataclass, field

KINDS = ("painting", "sculpture", "paper", "textile")
DELICATE_KINDS = ("paper", "textile")
ROOM_CLIMATES = ("dry", "normal", "humid")
MAX_EXPOSURE = 90
REST_DAYS = 180

# where an object is
STORE, ROOM, WORKSHOP, LOAN = "store", "room", "workshop", "loan"


class CommandError(Exception):
    """A command failed; it changes nothing."""


# --- model -----------------------------------------------------------------

@dataclass(eq=False)
class Room:
    name: str
    capacity: int
    climate: str
    objects: list = field(default_factory=list)  # in the order hung


@dataclass(eq=False)
class Partner:
    name: str
    limit: int
    damaged: int = 0


@dataclass(eq=False)
class Exhibit:
    ident: str
    kind: str
    value: int
    climate: str
    title: str
    grade: int = 5
    exposure: int = 0
    place: str = STORE
    room: Room = None
    partner: Partner = None
    until: int = 0        # end of the workshop time or of the loan
    store_since: int = 0  # day it last came to the store
    history: list = field(default_factory=list)

    @property
    def delicate(self):
        return self.kind in DELICATE_KINDS

    def record(self, day, event):
        self.history.append(f"  day {day}: {event}")

    def move(self, place):
        """Leave the current place, including any room, for another."""
        if self.room:
            self.room.objects.remove(self)
        self.room = self.partner = None
        self.place = place

    def to_store(self, day):
        self.move(STORE)
        self.store_since = day

    def where(self):
        return {
            STORE: "in the store",
            ROOM: f"in {self.room and self.room.name}",
            WORKSHOP: f"in the workshop until day {self.until}",
            LOAN: (f"on loan to {self.partner and self.partner.name} "
                   f"until day {self.until}"),
        }[self.place]


class Museum:
    def __init__(self):
        self.today = 1
        self.rooms = {}     # each dict is in order of creation
        self.partners = {}
        self.objects = {}

    # lookups

    def find_object(self, ident):
        if ident not in self.objects:
            raise CommandError(f"unknown object {ident}")
        return self.objects[ident]

    def find_room(self, name):
        if name not in self.rooms:
            raise CommandError(f"unknown room {name}")
        return self.rooms[name]

    def find_partner(self, name):
        if name not in self.partners:
            raise CommandError(f"unknown partner {name}")
        return self.partners[name]

    @staticmethod
    def require_here(item):
        if item.place == LOAN:
            raise CommandError(f"{item.ident} is on loan")
        if item.place == WORKSHOP:
            raise CommandError(f"{item.ident} is in the workshop")

    def loans_to(self, partner):
        return [o for o in self.objects.values() if o.partner is partner]

    def overdue_loans(self):
        return [o for o in self.objects.values()
                if o.place == LOAN and o.until < self.today]

    # commands; each returns the lines to print

    def add_room(self, name, capacity, climate):
        if name in self.rooms:
            raise CommandError(f"room {name} already exists")
        self.rooms[name] = Room(name, capacity, climate)
        return []

    def add_partner(self, name, limit):
        if name in self.partners:
            raise CommandError(f"partner {name} already exists")
        self.partners[name] = Partner(name, limit)
        return []

    def add_object(self, ident, kind, value, climate, *title):
        if ident in self.objects:
            raise CommandError(f"object {ident} already exists")
        item = Exhibit(ident, kind, value, climate, " ".join(title),
                       store_since=self.today)
        item.record(self.today, "registered")
        self.objects[ident] = item
        return []

    def hang(self, ident, room_name):
        item, room = self.find_object(ident), self.find_room(room_name)
        self.require_here(item)
        if item.room is room:
            raise CommandError(f"{ident} is already in {room.name}")
        if item.grade < 3:
            raise CommandError(f"{ident} is in poor condition")
        if item.climate not in ("any", room.climate):
            raise CommandError(f"{room.name} has the wrong climate")
        if item.exposure >= MAX_EXPOSURE:
            raise CommandError(f"{ident} needs rest")
        if len(room.objects) >= room.capacity:
            raise CommandError(f"{room.name} is full")
        item.move(ROOM)
        item.room = room
        room.objects.append(item)
        item.record(self.today, f"hung in {room.name}")
        return []

    def store(self, ident):
        item = self.find_object(ident)
        self.require_here(item)
        if item.place == STORE:
            raise CommandError(f"{ident} is already in the store")
        item.to_store(self.today)
        item.record(self.today, "moved to the store")
        return []

    def inspect(self, ident, grade):
        item = self.find_object(ident)
        self.require_here(item)
        item.grade = grade
        item.record(self.today, f"inspected, grade {grade}")
        if grade >= 3 or item.place != ROOM:
            return []
        item.to_store(self.today)
        item.record(self.today, "moved to the store")
        return [f"{ident} moved to the store"]

    def repair(self, ident, days):
        item = self.find_object(ident)
        self.require_here(item)
        if item.grade == 5:
            raise CommandError(f"{ident} needs no repair")
        item.move(WORKSHOP)
        item.until = self.today + days
        item.record(self.today, f"to the workshop until day {item.until}")
        return []

    def lend(self, ident, partner_name, until):
        item = self.find_object(ident)
        partner = self.find_partner(partner_name)
        self.require_here(item)
        if item.grade < 3:
            raise CommandError(f"{ident} is in poor condition")
        if until <= self.today:
            raise CommandError("the return day must be in the future")
        held = self.loans_to(partner)
        if any(o.until < self.today for o in held):
            raise CommandError(f"{partner.name} has overdue objects")
        if sum(o.value for o in held) + item.value > partner.limit:
            raise CommandError(f"{partner.name} would exceed the limit")
        item.move(LOAN)
        item.partner, item.until = partner, until
        item.record(self.today, f"lent to {partner.name} until day {until}")
        return []

    def take_back(self, ident, grade):
        item = self.find_object(ident)
        if item.place != LOAN:
            raise CommandError(f"{ident} is not on loan")
        partner, old_grade = item.partner, item.grade
        item.to_store(self.today)
        item.grade = grade
        item.record(self.today, f"returned by {partner.name}, grade {grade}")
        if grade >= old_grade:
            return []
        partner.damaged += 1
        return [f"{ident} came back damaged, {old_grade} to {grade}"]

    def advance(self, target):
        if target <= self.today:
            raise CommandError("the day must move forward")
        notices = []
        for day in range(self.today + 1, target + 1):
            self.today = day
            notices += self._pass_day(day)
        return notices

    def _pass_day(self, day):
        items = self.objects.values()
        for item in items:  # repairs end
            if item.place == WORKSHOP and item.until == day:
                item.to_store(day)
                item.grade = 5
                item.record(day, "repaired")
                yield f"day {day}: {item.ident} is repaired"
        for item in items:  # exposure to light
            if item.place == ROOM and item.delicate:
                item.exposure += 1
                if item.exposure == MAX_EXPOSURE:
                    item.to_store(day)
                    item.record(day, "taken down to rest")
                    yield f"day {day}: {item.ident} is taken down to rest"
        for item in items:  # rest is complete
            if (item.place == STORE and item.exposure
                    and day - item.store_since == REST_DAYS):
                item.exposure = 0
                item.record(day, "rested")
        for item in items:  # loans run out
            if item.place == LOAN and item.until == day - 1:
                yield (f"day {day}: {item.ident} is overdue "
                       f"from {item.partner.name}")

    # reports

    def show(self, ident):
        item = self.find_object(ident)
        state = f"  {item.where()}, grade {item.grade}"
        if item.delicate:
            state += f", exposure {item.exposure}"
        return [f"{ident} {item.title} ({item.kind}, value {item.value})",
                state, *item.history]

    def find(self, text):
        wanted = text.lower()
        return [f"{o.ident} {o.title}" for o in self.objects.values()
                if wanted in o.title.lower()] or ["nothing found"]

    def list_rooms(self):
        lines = []
        for room in self.rooms.values():
            value = sum(o.value for o in room.objects)
            lines.append(f"{room.name} ({room.climate}): "
                         f"{len(room.objects)} of {room.capacity}, "
                         f"value {value}")
            lines += [f"  {o.ident} {o.title}" for o in room.objects]
        return lines or ["no rooms"]

    def list_partners(self):
        lines = []
        for partner in self.partners.values():
            held = self.loans_to(partner)
            lines.append(f"{partner.name}: {len(held)} objects, "
                         f"value {sum(o.value for o in held)} "
                         f"of {partner.limit}, {partner.damaged} damaged")
        return lines or ["no partners"]

    def list_kinds(self):
        lines = []
        for kind in KINDS:
            items = [o for o in self.objects.values() if o.kind == kind]
            lines.append(
                f"{kind}: {len(items)} objects, "
                f"{sum(o.place == ROOM for o in items)} on show, "
                f"{sum(o.grade < 3 for o in items)} poor, "
                f"value {sum(o.value for o in items)}")
        return lines

    def list_overdue(self):
        # the sort is stable, so ties stay in order of registration
        late = sorted(self.overdue_loans(), key=lambda o: o.until)
        return [f"{o.ident} from {o.partner.name}, {self.today - o.until} days"
                for o in late] or ["nothing overdue"]


# --- command language ------------------------------------------------------

def matching(pattern):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise ValueError
        return text
    return parse


def number_field(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError
        return int(text)
    return parse


def one_of(choices):
    def parse(text):
        if text not in choices:
            raise ValueError
        return text
    return parse


name_field = matching(r"[a-z]+")
id_field = matching(r"[A-Z][0-9]{1,4}")
word_field = matching(r".+")
grade_field = number_field(1, 5)
day_field = number_field(1, 99999)

# command -> (field parsers, parser for any further fields, method)
COMMANDS = {
    "room": ((name_field, number_field(1, 99), one_of(ROOM_CLIMATES)),
             None, Museum.add_room),
    "partner": ((name_field, number_field(0, 999999)),
                None, Museum.add_partner),
    "object": ((id_field, one_of(KINDS), number_field(1, 999999),
                one_of(ROOM_CLIMATES + ("any",)), word_field),
               word_field, Museum.add_object),
    "day": ((day_field,), None, Museum.advance),
    "hang": ((id_field, name_field), None, Museum.hang),
    "store": ((id_field,), None, Museum.store),
    "inspect": ((id_field, grade_field), None, Museum.inspect),
    "repair": ((id_field, number_field(1, 999)), None, Museum.repair),
    "lend": ((id_field, name_field, day_field), None, Museum.lend),
    "return": ((id_field, grade_field), None, Museum.take_back),
    "show": ((id_field,), None, Museum.show),
    "find": ((word_field,), None, Museum.find),
    "rooms": ((), None, Museum.list_rooms),
    "partners": ((), None, Museum.list_partners),
    "kinds": ((), None, Museum.list_kinds),
    "overdue": ((), None, Museum.list_overdue),
}


def execute(museum, words):
    command, *fields = words
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    parsers, extra, method = COMMANDS[command]
    if len(fields) < len(parsers) or (not extra and len(fields) > len(parsers)):
        raise CommandError("wrong number of fields")
    parsers = list(parsers) + [extra] * (len(fields) - len(parsers))
    values = []
    for text, parse in zip(fields, parsers):
        try:
            values.append(parse(text))
        except ValueError:
            raise CommandError(f"bad field {text}") from None
    return method(museum, *values)


def main():
    museum = Museum()
    for number, text in enumerate(sys.stdin.read().split("\n"), 1):
        words = [w for w in text.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in execute(museum, words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
