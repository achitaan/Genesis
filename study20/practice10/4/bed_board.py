"""Hospital bed board: admissions, transfers, discharges and cleaning.

One command per line; words may be quoted. Blank lines and "#" comments are
ignored. Times are HH:MM on a single day and must never go backwards.

    ward NAME BEDS [isolation=N] [sex=mixed|single]
    at HH:MM
    admit ID "FULL NAME" F|M [ward=NAME] [infectious] [priority=1..3]
    transfer ID WARD
    discharge ID
    clean WARD BED
    close WARD BED "REASON"
    open WARD BED
    board [WARD]
    waiting
    history ID

Without ward= a patient may go to any ward. A patient who cannot be placed
joins the waiting list, which is served by priority (1 is most urgent) and
then by arrival, whenever a bed becomes available. The first N beds of a ward
are side rooms: infectious patients need one. In a single-sex ward the first
occupant decides who else may come in.
"""

import shlex
import sys

FREE = "free"
BUSY = "occupied"
DIRTY = "cleaning"
CLOSED = "closed"


class CommandError(Exception):
    pass


class Bed:
    def __init__(self, ward, number, isolation):
        self.ward = ward
        self.number = number
        self.isolation = isolation
        self.state = FREE
        self.patient = None
        self.reason = ""

    @property
    def label(self):
        return f"{self.ward.name}-{self.number}"

    def describe(self):
        kind = "side" if self.isolation else "bay"
        if self.state == BUSY:
            who = self.patient
            flag = " *" if who.infectious else ""
            detail = f"{who.ident} {who.name} ({who.sex}){flag}"
        elif self.state == CLOSED:
            detail = f"closed: {self.reason}"
        else:
            detail = self.state
        return f"  {self.number:>2} {kind:<4} {detail}"


class Ward:
    def __init__(self, name, size, isolation, single_sex):
        self.name = name
        self.single_sex = single_sex
        self.beds = [Bed(self, n, n <= isolation) for n in range(1, size + 1)]

    def bed(self, text):
        number = parse_count(text, "bed number")
        if not 1 <= number <= len(self.beds):
            raise CommandError(f"{self.name} has no bed {number}")
        return self.beds[number - 1]

    def occupants(self):
        return [bed.patient for bed in self.beds if bed.state == BUSY]

    def accepts(self, patient):
        if not self.single_sex:
            return True
        return all(other.sex == patient.sex for other in self.occupants()
                   if other is not patient)

    def find_bed(self, patient):
        """Return the best free bed for the patient, or None."""
        if not self.accepts(patient):
            return None
        free = [bed for bed in self.beds if bed.state == FREE]
        if patient.infectious:
            free = [bed for bed in free if bed.isolation]
        # Keep side rooms for those who need them.
        return min(free, key=lambda bed: (bed.isolation, bed.number), default=None)


class Patient:
    def __init__(self, ident, name, sex, wanted, infectious, priority, arrival):
        self.ident = ident
        self.name = name
        self.sex = sex
        self.wanted = wanted
        self.infectious = infectious
        self.priority = priority
        self.arrival = arrival
        self.bed = None
        self.discharged = False
        self.events = []

    def log(self, clock, text):
        self.events.append((clock, text))


def parse_count(text, what):
    if not (text.isascii() and text.isdigit()):
        raise CommandError(f"{what} must be a number, not {text!r}")
    return int(text)


def parse_time(text):
    hours, colon, minutes = text.partition(":")
    valid = colon and len(hours) == 2 and len(minutes) == 2
    if not (valid and text.isascii() and (hours + minutes).isdigit()):
        raise CommandError(f"bad time {text!r}")
    if int(hours) > 23 or int(minutes) > 59:
        raise CommandError(f"bad time {text!r}")
    return int(hours) * 60 + int(minutes)


def show_time(minutes):
    return "{:02}:{:02}".format(*divmod(minutes, 60))


def split_options(words, allowed):
    """Turn trailing 'key=value' and bare flag words into a dictionary."""
    options = {}
    for word in words:
        key, equals, value = word.partition("=")
        if key not in allowed:
            raise CommandError(f"unknown option {key!r}")
        if key in options:
            raise CommandError(f"option {key!r} given twice")
        if allowed[key] != bool(equals):
            needs = "needs a value" if allowed[key] else "takes no value"
            raise CommandError(f"option {key!r} {needs}")
        options[key] = value if equals else True
    return options


class Hospital:
    def __init__(self):
        self.wards = {}
        self.patients = {}
        self.waiting = []
        self.clock = 0
        self.arrivals = 0
        self.commands = {
            # name: (handler, minimum arguments, maximum arguments)
            "ward": (self.add_ward, 2, 4),
            "at": (self.set_time, 1, 1),
            "admit": (self.admit, 3, 6),
            "transfer": (self.transfer, 2, 2),
            "discharge": (self.discharge, 1, 1),
            "clean": (self.clean, 2, 2),
            "close": (self.close, 3, 3),
            "open": (self.reopen, 2, 2),
            "board": (self.board, 0, 1),
            "waiting": (self.show_waiting, 0, 0),
            "history": (self.history, 1, 1),
        }

    def run(self, line):
        try:
            words = shlex.split(line, comments=True)
        except ValueError as error:
            raise CommandError(str(error).lower()) from None
        if not words:
            return
        name, *args = words
        if name not in self.commands:
            raise CommandError(f"unknown command {name!r}")
        handler, low, high = self.commands[name]
        if not low <= len(args) <= high:
            raise CommandError(f"wrong number of arguments for {name!r}")
        handler(*args)

    def say(self, message):
        print(f"{show_time(self.clock)}  {message}")

    def ward(self, name):
        try:
            return self.wards[name]
        except KeyError:
            raise CommandError(f"no ward called {name!r}") from None

    def patient(self, ident):
        try:
            return self.patients[ident]
        except KeyError:
            raise CommandError(f"no patient {ident!r}") from None

    def add_ward(self, name, size, *extra):
        if name in self.wards:
            raise CommandError(f"ward {name!r} already exists")
        beds = parse_count(size, "bed count")
        if not 1 <= beds <= 40:
            raise CommandError("a ward has 1 to 40 beds")
        options = split_options(extra, {"isolation": True, "sex": True})
        isolation = parse_count(options.get("isolation", "0"), "isolation")
        if isolation > beds:
            raise CommandError("more side rooms than beds")
        policy = options.get("sex", "mixed")
        if policy not in ("mixed", "single"):
            raise CommandError("sex must be mixed or single")
        self.wards[name] = Ward(name, beds, isolation, policy == "single")

    def set_time(self, text):
        minutes = parse_time(text)
        if minutes < self.clock:
            raise CommandError(f"time goes back from {show_time(self.clock)}")
        self.clock = minutes

    def admit(self, ident, name, sex, *extra):
        current = self.patients.get(ident)
        if current and not current.discharged:
            raise CommandError(f"{ident} is already here")
        if sex not in ("F", "M"):
            raise CommandError("sex must be F or M")
        options = split_options(
            extra, {"ward": True, "infectious": False, "priority": True})
        wanted = options.get("ward")
        if wanted is not None:
            self.ward(wanted)
        priority = parse_count(options.get("priority", "2"), "priority")
        if priority not in (1, 2, 3):
            raise CommandError("priority must be 1, 2 or 3")

        self.arrivals += 1
        patient = Patient(ident, name, sex, wanted, "infectious" in options,
                          priority, self.arrivals)
        if current:
            patient.events = current.events
        self.patients[ident] = patient
        patient.log(self.clock, "arrived")
        if not self.place(patient):
            self.waiting.append(patient)
            patient.log(self.clock, "joined the waiting list")
            self.say(f"{ident} waits for a bed")

    def place(self, patient):
        if patient.wanted:
            wards = [self.wards[patient.wanted]]
        else:
            wards = list(self.wards.values())
        for ward in wards:
            bed = ward.find_bed(patient)
            if bed:
                self.occupy(patient, bed)
                return True
        return False

    def occupy(self, patient, bed):
        bed.state = BUSY
        bed.patient = patient
        patient.bed = bed
        patient.log(self.clock, f"to bed {bed.label}")
        self.say(f"{patient.ident} -> {bed.label}")

    def vacate(self, bed):
        bed.patient.bed = None
        bed.patient = None
        bed.state = DIRTY

    def serve_queue(self):
        ordered = sorted(self.waiting, key=lambda p: (p.priority, p.arrival))
        for patient in ordered:
            if self.place(patient):
                self.waiting.remove(patient)

    def transfer(self, ident, ward_name):
        patient = self.patient(ident)
        ward = self.ward(ward_name)
        old = patient.bed
        if old is None:
            raise CommandError(f"{ident} is not in a bed")
        if old.ward is ward:
            raise CommandError(f"{ident} is already in {ward_name}")
        new = ward.find_bed(patient)
        if new is None:
            raise CommandError(f"no suitable bed in {ward_name} for {ident}")
        self.vacate(old)
        patient.wanted = ward_name
        self.occupy(patient, new)
        # Leaving may change which sex a single-sex ward can take.
        self.serve_queue()

    def discharge(self, ident):
        patient = self.patient(ident)
        if patient.discharged:
            raise CommandError(f"{ident} has already left")
        if patient.bed:
            label = patient.bed.label
            self.vacate(patient.bed)
            self.say(f"{ident} leaves {label}")
        else:
            self.waiting.remove(patient)
            self.say(f"{ident} leaves the waiting list")
        patient.discharged = True
        patient.log(self.clock, "discharged")
        self.serve_queue()

    def clean(self, ward_name, number):
        bed = self.ward(ward_name).bed(number)
        if bed.state != DIRTY:
            raise CommandError(f"{bed.label} is {bed.state}, not awaiting cleaning")
        bed.state = FREE
        self.say(f"{bed.label} ready")
        self.serve_queue()

    def close(self, ward_name, number, reason):
        bed = self.ward(ward_name).bed(number)
        if bed.state == BUSY:
            raise CommandError(f"{bed.label} is occupied")
        if bed.state == CLOSED:
            raise CommandError(f"{bed.label} is already closed")
        bed.state = CLOSED
        bed.reason = reason
        self.say(f"{bed.label} closed")

    def reopen(self, ward_name, number):
        bed = self.ward(ward_name).bed(number)
        if bed.state != CLOSED:
            raise CommandError(f"{bed.label} is not closed")
        # A reopened bed is cleaned before anyone uses it.
        bed.state = DIRTY
        bed.reason = ""
        self.say(f"{bed.label} reopened, needs cleaning")

    def board(self, ward_name=None):
        chosen = [self.ward(ward_name)] if ward_name else self.wards.values()
        for ward in chosen:
            free = sum(bed.state == FREE for bed in ward.beds)
            print(f"== {ward.name}: {free} of {len(ward.beds)} free")
            for bed in ward.beds:
                print(bed.describe())

    def show_waiting(self):
        if not self.waiting:
            print("waiting list is empty")
            return
        print(f"waiting: {len(self.waiting)}")
        ordered = sorted(self.waiting, key=lambda p: (p.priority, p.arrival))
        for place, patient in enumerate(ordered, 1):
            need = patient.wanted or "any ward"
            if patient.infectious:
                need += ", side room"
            print(f"  {place}. {patient.ident} {patient.name} "
                  f"priority {patient.priority} ({need})")

    def history(self, ident):
        patient = self.patient(ident)
        print(f"history of {ident} {patient.name}")
        for clock, text in patient.events:
            print(f"  {show_time(clock)} {text}")


def main():
    hospital = Hospital()
    for number, line in enumerate(sys.stdin, 1):
        try:
            hospital.run(line)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
