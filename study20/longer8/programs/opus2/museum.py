"""Keep the register of a museum's collection."""

import re
import sys
from typing import NamedTuple

KINDS = ("painting", "sculpture", "paper", "textile")
DELICATE_KINDS = ("paper", "textile")
ROOM_CLIMATES = ("dry", "normal", "humid")
ANY_CLIMATE = "any"
BEST_GRADE = 5
LOWEST_GOOD_GRADE = 3
MAX_EXPOSURE = 90
REST_DAYS = 180


class RegisterError(Exception):
    """An error to be reported for the current input line."""


# --- Rooms, partners, places and objects ----------------------------------


class Room:
    def __init__(self, name, capacity, climate):
        self.name = name
        self.capacity = capacity
        self.climate = climate
        self.objects = []  # in the order they were hung


class Partner:
    def __init__(self, name, limit):
        self.name = name
        self.limit = limit
        self.objects = []
        self.damaged = 0


class InStore(NamedTuple):
    since: int

    def __str__(self):
        return "in the store"


class InRoom(NamedTuple):
    room: Room

    def __str__(self):
        return f"in {self.room.name}"


class InWorkshop(NamedTuple):
    until: int

    def __str__(self):
        return f"in the workshop until day {self.until}"


class OnLoan(NamedTuple):
    partner: Partner
    until: int

    def __str__(self):
        return f"on loan to {self.partner.name} until day {self.until}"


class MuseumObject:
    def __init__(self, ident, kind, value, climate, title, day):
        self.ident = ident
        self.kind = kind
        self.value = value
        self.climate = climate
        self.title = title
        self.grade = BEST_GRADE
        self.exposure = 0
        self.place = InStore(day)
        self.history = []  # (day, event)

    @property
    def label(self):
        return f"{self.ident} {self.title}"

    @property
    def is_delicate(self):
        return self.kind in DELICATE_KINDS

    @property
    def is_poor(self):
        return self.grade < LOWEST_GOOD_GRADE

    def move(self, place):
        """Change the place, keeping the lists of rooms and partners right."""
        for old in holders(self.place):
            old.objects.remove(self)
        self.place = place
        for new in holders(place):
            new.objects.append(self)

    def is_overdue(self, today):
        return isinstance(self.place, OnLoan) and self.place.until < today


def holders(place):
    """Return the room or partner that lists the objects at a place."""
    if isinstance(place, InRoom):
        return [place.room]
    if isinstance(place, OnLoan):
        return [place.partner]
    return []


def total_value(objects):
    return sum(item.value for item in objects)


def require(condition, message):
    if not condition:
        raise RegisterError(message)


def require_here(item):
    require(not isinstance(item.place, OnLoan), f"{item.ident} is on loan")
    require(not isinstance(item.place, InWorkshop),
            f"{item.ident} is in the workshop")


# --- The register ---------------------------------------------------------


class Register:
    """The collection and its commands.

    Every command method returns an iterable of output lines or None. Those
    that change something check all their conditions first.
    """

    def __init__(self):
        self.today = 1
        self.rooms = {}
        self.partners = {}
        self.objects = {}

    def record(self, item, event):
        item.history.append((self.today, event))

    def move_to_store(self, item):
        item.move(InStore(self.today))

    # Commands that change the register

    def add_room(self, name, capacity, climate):
        require(name not in self.rooms, f"room {name} already exists")
        self.rooms[name] = Room(name, capacity, climate)

    def add_partner(self, name, limit):
        require(name not in self.partners, f"partner {name} already exists")
        self.partners[name] = Partner(name, limit)

    def add_object(self, ident, kind, value, climate, *title):
        require(ident not in self.objects, f"object {ident} already exists")
        item = MuseumObject(ident, kind, value, climate, " ".join(title),
                            self.today)
        self.objects[ident] = item
        self.record(item, "registered")

    def hang(self, item, room):
        require_here(item)
        require(item.place != InRoom(room),
                f"{item.ident} is already in {room.name}")
        require(not item.is_poor, f"{item.ident} is in poor condition")
        require(item.climate in (ANY_CLIMATE, room.climate),
                f"{room.name} has the wrong climate")
        require(item.exposure < MAX_EXPOSURE, f"{item.ident} needs rest")
        require(len(room.objects) < room.capacity, f"{room.name} is full")
        item.move(InRoom(room))
        self.record(item, f"hung in {room.name}")

    def store(self, item):
        require_here(item)
        require(not isinstance(item.place, InStore),
                f"{item.ident} is already in the store")
        self.move_to_store(item)
        self.record(item, "moved to the store")

    def inspect(self, item, grade):
        require_here(item)
        item.grade = grade
        self.record(item, f"inspected, grade {grade}")
        if item.is_poor and isinstance(item.place, InRoom):
            self.move_to_store(item)
            self.record(item, "moved to the store")
            return [f"{item.ident} moved to the store"]
        return None

    def repair(self, item, days):
        require_here(item)
        require(item.grade != BEST_GRADE, f"{item.ident} needs no repair")
        until = self.today + days
        item.move(InWorkshop(until))
        self.record(item, f"to the workshop until day {until}")

    def lend(self, item, partner, until):
        require_here(item)
        require(not item.is_poor, f"{item.ident} is in poor condition")
        require(until > self.today, "the return day must be in the future")
        require(not any(held.is_overdue(self.today)
                        for held in partner.objects),
                f"{partner.name} has overdue objects")
        require(total_value(partner.objects) + item.value <= partner.limit,
                f"{partner.name} would exceed the limit")
        item.move(OnLoan(partner, until))
        self.record(item, f"lent to {partner.name} until day {until}")

    def take_back(self, item, grade):
        require(isinstance(item.place, OnLoan), f"{item.ident} is not on loan")
        partner = item.place.partner
        old_grade = item.grade
        item.grade = grade
        self.move_to_store(item)
        self.record(item, f"returned by {partner.name}, grade {grade}")
        if grade < old_grade:
            partner.damaged += 1
            return [f"{item.ident} came back damaged, {old_grade} to {grade}"]
        return None

    # The passing of days

    def move_on(self, day):
        require(day > self.today, "the day must move forward")
        notices = []
        while self.today < day:
            self.today += 1
            for step in (self.finish_repairs, self.expose_delicate,
                         self.rest_stored, self.notice_overdue):
                notices.extend(f"day {self.today}: {notice}"
                               for notice in step())
        return notices

    def finish_repairs(self):
        for item in self.objects.values():
            if item.place == InWorkshop(self.today):
                item.grade = BEST_GRADE
                self.move_to_store(item)
                self.record(item, "repaired")
                yield f"{item.ident} is repaired"

    def expose_delicate(self):
        for item in self.objects.values():
            if item.is_delicate and isinstance(item.place, InRoom):
                item.exposure += 1
                if item.exposure == MAX_EXPOSURE:
                    self.move_to_store(item)
                    self.record(item, "taken down to rest")
                    yield f"{item.ident} is taken down to rest"

    def rest_stored(self):
        """Reset the exposure of rested objects; there are no notices."""
        for item in self.objects.values():
            if (item.exposure and isinstance(item.place, InStore)
                    and item.place.since == self.today - REST_DAYS):
                item.exposure = 0
                self.record(item, "rested")
        return ()

    def notice_overdue(self):
        for item in self.objects.values():
            if (isinstance(item.place, OnLoan)
                    and item.place.until == self.today - 1):
                yield (f"{item.ident} is overdue "
                       f"from {item.place.partner.name}")

    # Reports

    def show(self, item):
        yield f"{item.label} ({item.kind}, value {item.value})"
        exposure = f", exposure {item.exposure}" if item.is_delicate else ""
        yield f"  {item.place}, grade {item.grade}{exposure}"
        for day, event in item.history:
            yield f"  day {day}: {event}"

    def find(self, text):
        found = [item.label for item in self.objects.values()
                 if text.lower() in item.title.lower()]
        return found or ["nothing found"]

    def list_rooms(self):
        if not self.rooms:
            yield "no rooms"
        for room in self.rooms.values():
            yield (f"{room.name} ({room.climate}): {len(room.objects)} of "
                   f"{room.capacity}, value {total_value(room.objects)}")
            for item in room.objects:
                yield f"  {item.label}"

    def list_partners(self):
        if not self.partners:
            yield "no partners"
        for partner in self.partners.values():
            yield (f"{partner.name}: {len(partner.objects)} objects, "
                   f"value {total_value(partner.objects)} of {partner.limit}, "
                   f"{partner.damaged} damaged")

    def list_kinds(self):
        for kind in KINDS:
            items = [i for i in self.objects.values() if i.kind == kind]
            on_show = sum(isinstance(i.place, InRoom) for i in items)
            poor = sum(i.is_poor for i in items)
            yield (f"{kind}: {len(items)} objects, {on_show} on show, "
                   f"{poor} poor, value {total_value(items)}")

    def list_overdue(self):
        late = [i for i in self.objects.values() if i.is_overdue(self.today)]
        late.sort(key=lambda item: item.place.until)  # stable
        if not late:
            yield "nothing overdue"
        for item in late:
            yield (f"{item.ident} from {item.place.partner.name}, "
                   f"{self.today - item.place.until} days")


# --- Reading commands -----------------------------------------------------
#
# A field reader turns a field into its value or raises ValueError.


def number(low, high):
    def read(field):
        if not re.fullmatch("[0-9]+", field):
            raise ValueError
        value = int(field)
        if not low <= value <= high:
            raise ValueError
        return value
    return read


def matching(pattern):
    def read(field):
        if not re.fullmatch(pattern, field):
            raise ValueError
        return field
    return read


def one_of(*choices):
    def read(field):
        if field not in choices:
            raise ValueError
        return field
    return read


def word(field):
    return field


class Reference(NamedTuple):
    """A field that names an existing object, room or partner."""

    noun: str
    read: object
    table: str  # the attribute of Register to look in

    def __call__(self, field):
        return self.read(field)

    def look_up(self, register, key):
        table = getattr(register, self.table)
        require(key in table, f"unknown {self.noun} {key}")
        return table[key]


name = matching("[a-z]+")
ident = matching("[A-Z][0-9]{1,4}")
grade = number(1, BEST_GRADE)
day_number = number(1, 99999)
known_object = Reference("object", ident, "objects")
known_room = Reference("room", name, "rooms")
known_partner = Reference("partner", name, "partners")


class Command(NamedTuple):
    action: object
    readers: tuple = ()
    repeat_last: bool = False  # the last field may be given several times


COMMANDS = {
    "room": Command(Register.add_room,
                    (name, number(1, 99), one_of(*ROOM_CLIMATES))),
    "partner": Command(Register.add_partner, (name, number(0, 999999))),
    "object": Command(Register.add_object,
                      (ident, one_of(*KINDS), number(1, 999999),
                       one_of(*ROOM_CLIMATES, ANY_CLIMATE), word),
                      repeat_last=True),
    "day": Command(Register.move_on, (day_number,)),
    "hang": Command(Register.hang, (known_object, known_room)),
    "store": Command(Register.store, (known_object,)),
    "inspect": Command(Register.inspect, (known_object, grade)),
    "repair": Command(Register.repair, (known_object, number(1, 999))),
    "lend": Command(Register.lend, (known_object, known_partner, day_number)),
    "return": Command(Register.take_back, (known_object, grade)),
    "show": Command(Register.show, (known_object,)),
    "find": Command(Register.find, (word,)),
    "rooms": Command(Register.list_rooms),
    "partners": Command(Register.list_partners),
    "kinds": Command(Register.list_kinds),
    "overdue": Command(Register.list_overdue),
}


def execute(register, words):
    """Run one command and return its output lines."""
    keyword, *fields = words
    require(keyword in COMMANDS, f"unknown command {keyword}")
    command = COMMANDS[keyword]
    readers = command.readers
    extra = len(fields) - len(readers)
    require(extra == 0 or (extra > 0 and command.repeat_last),
            "wrong number of fields")
    readers += readers[-1:] * extra
    values = []
    for reader, field in zip(readers, fields):
        try:
            values.append(reader(field))
        except ValueError:
            raise RegisterError(f"bad field {field}") from None
    # References are looked up only when all fields have the right form.
    arguments = [reader.look_up(register, value)
                 if isinstance(reader, Reference) else value
                 for reader, value in zip(readers, values)]
    return command.action(register, *arguments) or ()


def main():
    sys.set_int_max_str_digits(0)
    register = Register()
    for line_number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [text for text in line.split(" ") if text]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in execute(register, words):
                print(output)
        except RegisterError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
