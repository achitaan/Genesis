"""Keep the register of a museum's collection.

Museum holds rooms, partners and objects; each command is a do_* method, and
COMMANDS describes the fields each one takes.
"""

import re
import sys
from dataclasses import dataclass, field

KINDS = ("painting", "sculpture", "paper", "textile")
DELICATE = ("paper", "textile")
ROOM_CLIMATES = ("dry", "normal", "humid")
OBJECT_CLIMATES = ROOM_CLIMATES + ("any",)
MAX_EXPOSURE = 90
REST_DAYS = 180


class RegisterError(Exception):
    """A failed command."""


# --------------------------------------------------------------------- model

@dataclass(eq=False)
class Room:
    name: str
    capacity: int
    climate: str
    objects: list = field(default_factory=list)     # in order of hanging


@dataclass(eq=False)
class Partner:
    name: str
    limit: int
    damaged: int = 0


@dataclass(eq=False)
class Exhibit:
    """An object of the collection. Exactly one of the places applies."""
    id: str
    kind: str
    value: int
    climate: str
    title: str
    grade: int = 5
    exposure: int = 0
    room: Room = None
    borrower: Partner = None
    loan_until: int = None
    workshop_until: int = None
    stored_since: int = None
    history: list = field(default_factory=list)     # (day, event)

    @property
    def delicate(self):
        return self.kind in DELICATE

    def place(self):
        if self.room:
            return f"in {self.room.name}"
        if self.borrower:
            return f"on loan to {self.borrower.name} until day {self.loan_until}"
        if self.workshop_until is not None:
            return f"in the workshop until day {self.workshop_until}"
        return "in the store"

    def leave_place(self):
        """Take the object out of wherever it is."""
        if self.room:
            self.room.objects.remove(self)
        self.room = None
        self.borrower = None
        self.loan_until = None
        self.workshop_until = None
        self.stored_since = None


class Museum:
    def __init__(self):
        self.today = 1
        self.rooms = {}
        self.partners = {}
        self.objects = {}   # in order of registration
        self.output = []

    # helpers

    def note(self, exhibit, event):
        exhibit.history.append((self.today, event))

    def to_store(self, exhibit, event):
        exhibit.leave_place()
        exhibit.stored_since = self.today
        self.note(exhibit, event)

    def exhibit(self, object_id):
        if object_id not in self.objects:
            raise RegisterError(f"unknown object {object_id}")
        return self.objects[object_id]

    def present(self, object_id):
        """The object, which must be in the museum and not being repaired."""
        exhibit = self.exhibit(object_id)
        if exhibit.borrower:
            raise RegisterError(f"{object_id} is on loan")
        if exhibit.workshop_until is not None:
            raise RegisterError(f"{object_id} is in the workshop")
        return exhibit

    def held_by(self, partner):
        return [x for x in self.objects.values() if x.borrower is partner]

    def add(self, table, what, key, item):
        if key in table:
            raise RegisterError(f"{what} {key} already exists")
        table[key] = item

    # registration

    def do_room(self, name, capacity, climate):
        self.add(self.rooms, "room", name, Room(name, capacity, climate))

    def do_partner(self, name, limit):
        self.add(self.partners, "partner", name, Partner(name, limit))

    def do_object(self, object_id, kind, value, climate, *title):
        exhibit = Exhibit(object_id, kind, value, climate, " ".join(title),
                          stored_since=self.today)
        self.add(self.objects, "object", object_id, exhibit)
        self.note(exhibit, "registered")

    # movements

    def do_hang(self, object_id, room_name):
        exhibit = self.exhibit(object_id)
        if room_name not in self.rooms:
            raise RegisterError(f"unknown room {room_name}")
        room = self.rooms[room_name]
        self.present(object_id)
        if exhibit.room is room:
            raise RegisterError(f"{object_id} is already in {room_name}")
        if exhibit.grade < 3:
            raise RegisterError(f"{object_id} is in poor condition")
        if exhibit.climate not in ("any", room.climate):
            raise RegisterError(f"{room_name} has the wrong climate")
        if exhibit.exposure >= MAX_EXPOSURE:
            raise RegisterError(f"{object_id} needs rest")
        if len(room.objects) >= room.capacity:
            raise RegisterError(f"{room_name} is full")
        exhibit.leave_place()
        exhibit.room = room
        room.objects.append(exhibit)
        self.note(exhibit, f"hung in {room_name}")

    def do_store(self, object_id):
        exhibit = self.present(object_id)
        if not exhibit.room:
            raise RegisterError(f"{object_id} is already in the store")
        self.to_store(exhibit, "moved to the store")

    def do_inspect(self, object_id, grade):
        exhibit = self.present(object_id)
        exhibit.grade = grade
        self.note(exhibit, f"inspected, grade {grade}")
        if grade < 3 and exhibit.room:
            self.to_store(exhibit, "moved to the store")
            self.output.append(f"{object_id} moved to the store")

    def do_repair(self, object_id, days):
        exhibit = self.present(object_id)
        if exhibit.grade == 5:
            raise RegisterError(f"{object_id} needs no repair")
        exhibit.leave_place()
        exhibit.workshop_until = self.today + days
        self.note(exhibit,
                  f"to the workshop until day {exhibit.workshop_until}")

    def do_lend(self, object_id, partner_name, until):
        exhibit = self.exhibit(object_id)
        if partner_name not in self.partners:
            raise RegisterError(f"unknown partner {partner_name}")
        partner = self.partners[partner_name]
        self.present(object_id)
        if exhibit.grade < 3:
            raise RegisterError(f"{object_id} is in poor condition")
        if until <= self.today:
            raise RegisterError("the return day must be in the future")
        held = self.held_by(partner)
        if any(x.loan_until < self.today for x in held):
            raise RegisterError(f"{partner_name} has overdue objects")
        if sum(x.value for x in held) + exhibit.value > partner.limit:
            raise RegisterError(f"{partner_name} would exceed the limit")
        exhibit.leave_place()
        exhibit.borrower = partner
        exhibit.loan_until = until
        self.note(exhibit, f"lent to {partner_name} until day {until}")

    def do_return(self, object_id, grade):
        exhibit = self.exhibit(object_id)
        partner = exhibit.borrower
        if not partner:
            raise RegisterError(f"{object_id} is not on loan")
        before, exhibit.grade = exhibit.grade, grade
        self.to_store(exhibit, f"returned by {partner.name}, grade {grade}")
        if grade < before:
            partner.damaged += 1
            self.output.append(
                f"{object_id} came back damaged, {before} to {grade}")

    # time

    def do_day(self, day):
        if day <= self.today:
            raise RegisterError("the day must move forward")
        while self.today < day:
            self.today += 1
            self.pass_day()

    def pass_day(self):
        today = self.today
        exhibits = self.objects.values()
        for x in exhibits:
            if x.workshop_until == today:
                x.grade = 5
                self.to_store(x, "repaired")
                self.output.append(f"day {today}: {x.id} is repaired")
        for x in exhibits:
            if x.delicate and x.room:
                x.exposure += 1
                if x.exposure == MAX_EXPOSURE:
                    self.to_store(x, "taken down to rest")
                    self.output.append(
                        f"day {today}: {x.id} is taken down to rest")
        for x in exhibits:
            if x.stored_since == today - REST_DAYS and x.exposure > 0:
                x.exposure = 0
                self.note(x, "rested")
        for x in exhibits:
            if x.loan_until == today - 1:
                self.output.append(
                    f"day {today}: {x.id} is overdue from {x.borrower.name}")

    # reports

    def do_show(self, object_id):
        x = self.exhibit(object_id)
        self.output.append(f"{x.id} {x.title} ({x.kind}, value {x.value})")
        state = f"  {x.place()}, grade {x.grade}"
        if x.delicate:
            state += f", exposure {x.exposure}"
        self.output.append(state)
        self.output.extend(f"  day {day}: {event}" for day, event in x.history)

    def do_find(self, text):
        found = [f"{x.id} {x.title}" for x in self.objects.values()
                 if text.lower() in x.title.lower()]
        self.output.extend(found or ["nothing found"])

    def do_rooms(self):
        for room in self.rooms.values():
            value = sum(x.value for x in room.objects)
            self.output.append(
                f"{room.name} ({room.climate}): {len(room.objects)} of "
                f"{room.capacity}, value {value}")
            self.output.extend(f"  {x.id} {x.title}" for x in room.objects)
        if not self.rooms:
            self.output.append("no rooms")

    def do_partners(self):
        for partner in self.partners.values():
            held = self.held_by(partner)
            value = sum(x.value for x in held)
            self.output.append(
                f"{partner.name}: {len(held)} objects, value {value} of "
                f"{partner.limit}, {partner.damaged} damaged")
        if not self.partners:
            self.output.append("no partners")

    def do_kinds(self):
        for kind in KINDS:
            members = [x for x in self.objects.values() if x.kind == kind]
            shown = sum(x.room is not None for x in members)
            poor = sum(x.grade < 3 for x in members)
            value = sum(x.value for x in members)
            self.output.append(f"{kind}: {len(members)} objects, {shown} on "
                               f"show, {poor} poor, value {value}")

    def do_overdue(self):
        late = [x for x in self.objects.values()
                if x.borrower and x.loan_until < self.today]
        late.sort(key=lambda x: x.loan_until)   # stable: registration order
        self.output.extend(
            f"{x.id} from {x.borrower.name}, {self.today - x.loan_until} days"
            for x in late)
        if not late:
            self.output.append("nothing overdue")


# ------------------------------------------------------------------- parsing

# A field parser returns the value, or None if the field is bad.

def matching(pattern):
    compiled = re.compile(pattern)
    return lambda text: text if compiled.fullmatch(text) else None


def one_of(choices):
    return lambda text: text if text in choices else None


def number(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def word(text):
    return text


NAME = matching(r"[a-z]+")
ID = matching(r"[A-Z][0-9]{1,4}")
GRADE = number(1, 5)
DAY = number(1, 99999)

COMMANDS = {
    "room": [NAME, number(1, 99), one_of(ROOM_CLIMATES)],
    "partner": [NAME, number(0, 999999)],
    "object": [ID, one_of(KINDS), number(1, 999999), one_of(OBJECT_CLIMATES),
               word],
    "day": [DAY],
    "hang": [ID, NAME],
    "store": [ID],
    "inspect": [ID, GRADE],
    "repair": [ID, number(1, 999)],
    "lend": [ID, NAME, DAY],
    "return": [ID, GRADE],
    "show": [ID],
    "find": [word],
    "rooms": [],
    "partners": [],
    "kinds": [],
    "overdue": [],
}
REPEATS_LAST = {"object"}   # the title may have several words


def execute(museum, words):
    command, args = words[0], words[1:]
    if command not in COMMANDS:
        raise RegisterError(f"unknown command {command}")
    parsers = COMMANDS[command]
    extra = len(args) - len(parsers)
    if extra < 0 or (extra > 0 and command not in REPEATS_LAST):
        raise RegisterError("wrong number of fields")
    if extra:
        parsers = parsers + [parsers[-1]] * extra
    values = []
    for text, parse in zip(args, parsers):
        value = parse(text)
        if value is None:
            raise RegisterError(f"bad field {text}")
        values.append(value)
    getattr(museum, "do_" + command)(*values)


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    museum = Museum()
    for line_number, line in enumerate(sys.stdin.read().split("\n"), 1):
        content = line.strip()
        if not content or content.startswith("#"):
            continue
        try:
            execute(museum, [w for w in line.rstrip("\r").split(" ") if w])
        except RegisterError as error:
            museum.output.append(f"line {line_number}: {error}")
        for text in museum.output:
            print(text)
        museum.output.clear()


if __name__ == "__main__":
    main()
