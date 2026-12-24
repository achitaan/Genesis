import heapq
import re
import sys
from collections import Counter, defaultdict
from enum import IntEnum


class Urgency(IntEnum):
    EMERGENCY = 0
    URGENT = 1
    ROUTINE = 2
    CHECKUP = 3


DURATIONS = {
    "consult": 20,
    "vaccine": 10,
    "bloods": 15,
    "physical": 40,
    "suture": 30,
}

TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_time(text):
    match = TIME_PATTERN.match(text)
    if not match:
        raise ValueError(f"bad time '{text}'")
    hours, minutes = map(int, match.groups())
    return hours * 60 + minutes


def clock(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


class Doctor:
    def __init__(self, code, name, start, end, skills):
        self.code = code
        self.name = name
        self.start = start
        self.end = end
        self.skills = frozenset(skills)
        self.breaks = []
        self.free_at = start
        self.log = []

    def add_break(self, begin, length):
        if not self.start <= begin < self.end or length <= 0:
            raise ValueError(f"break outside {self.code}'s shift")
        self.breaks.append((begin, begin + length))
        self.breaks.sort()

    def next_slot(self, earliest, length):
        """Earliest start at or after `earliest` that avoids breaks and fits the shift."""
        begin = max(earliest, self.free_at, self.start)
        for low, high in self.breaks:
            if begin < high and begin + length > low:
                begin = high
        if begin + length > self.end:
            return None
        return begin

    def busy_minutes(self):
        return sum(visit.length for visit in self.log)


class Visit:
    def __init__(self, order, patient, arrival, kind, urgency, preferred):
        self.order = order
        self.patient = patient
        self.arrival = arrival
        self.kind = kind
        self.urgency = urgency
        self.preferred = preferred
        self.length = DURATIONS[kind]
        self.start = None
        self.doctor = None

    def __lt__(self, other):
        return (self.urgency, self.arrival, self.order) < (other.urgency, other.arrival, other.order)

    @property
    def wait(self):
        return self.start - self.arrival


class Clinic:
    def __init__(self):
        self.doctors = {}
        self.arrivals = []
        self.cancelled = set()
        self.patients = {}
        self.unseen = []
        self.seen = []

    def load(self, lines):
        errors = []
        readers = {
            "DOCTOR": self.read_doctor,
            "BREAK": self.read_break,
            "PATIENT": self.read_patient,
            "ARRIVE": self.read_arrival,
            "CANCEL": self.read_cancel,
        }
        for number, line in enumerate(lines, 1):
            fields = line.split("|")
            fields = [f.strip() for f in fields]
            if not fields[0] or fields[0].startswith(";"):
                continue
            keyword = fields[0].upper()
            try:
                reader = readers[keyword]
            except KeyError:
                errors.append((number, f"unknown record {keyword}"))
                continue
            try:
                reader(*fields[1:])
            except TypeError:
                errors.append((number, f"wrong number of fields for {keyword}"))
            except ValueError as problem:
                errors.append((number, str(problem)))
        return errors

    def read_doctor(self, code, name, start, end, skills):
        begin, finish = parse_time(start), parse_time(end)
        if finish <= begin:
            raise ValueError("shift ends before it starts")
        if code in self.doctors:
            raise ValueError(f"doctor {code} listed twice")
        wanted = [s.strip() for s in skills.split(",") if s.strip()]
        unknown = set(wanted) - DURATIONS.keys()
        if unknown:
            raise ValueError("unknown skill " + ", ".join(sorted(unknown)))
        self.doctors[code] = Doctor(code, name, begin, finish, wanted)

    def read_break(self, code, start, length):
        if code not in self.doctors:
            raise ValueError(f"no doctor {code}")
        self.doctors[code].add_break(parse_time(start), int(length))

    def read_patient(self, pid, name, born):
        year = int(born)
        if not 1900 <= year <= 2026:
            raise ValueError(f"implausible birth year {year}")
        self.patients[pid] = (name, year)

    def read_arrival(self, time, pid, kind, urgency, preferred="-"):
        if pid not in self.patients:
            raise ValueError(f"unregistered patient {pid}")
        if kind not in DURATIONS:
            raise ValueError(f"unknown visit type {kind}")
        try:
            level = Urgency[urgency.upper()]
        except KeyError:
            raise ValueError(f"unknown urgency {urgency}") from None
        if preferred != "-" and preferred not in self.doctors:
            raise ValueError(f"no doctor {preferred}")
        age = 2026 - self.patients[pid][1]
        if level == Urgency.ROUTINE and (age >= 75 or age <= 2):
            level = Urgency.URGENT
        visit = Visit(len(self.arrivals), pid, parse_time(time), kind, level,
                      None if preferred == "-" else preferred)
        self.arrivals.append(visit)

    def read_cancel(self, pid):
        if pid not in self.patients:
            raise ValueError(f"unregistered patient {pid}")
        self.cancelled.add(pid)

    def candidates(self, visit, now):
        for doctor in self.doctors.values():
            if visit.kind not in doctor.skills:
                continue
            slot = doctor.next_slot(now, visit.length)
            if slot is not None:
                yield slot, doctor

    def choose(self, visit, now):
        options = list(self.candidates(visit, now))
        if not options:
            return None
        soonest = min(slot for slot, _ in options)
        for slot, doctor in options:
            if doctor.code == visit.preferred and slot - soonest <= 20:
                return slot, doctor
        return min(options, key=lambda o: (o[0], o[1].busy_minutes(), o[1].code))

    def run(self):
        pending = sorted((v for v in self.arrivals if v.patient not in self.cancelled),
                         key=lambda v: (v.arrival, v.order))
        waiting = []
        index = 0
        now = 0
        while index < len(pending) or waiting:
            if not waiting:
                now = max(now, pending[index].arrival)
            while index < len(pending) and pending[index].arrival <= now:
                heapq.heappush(waiting, pending[index])
                index += 1
            deferred = []
            while waiting:
                visit = heapq.heappop(waiting)
                choice = self.choose(visit, now)
                if choice is None:
                    self.unseen.append(visit)
                    continue
                slot, doctor = choice
                # Only commit when the doctor can take the patient right now.
                if slot > now:
                    deferred.append(visit)
                    continue
                visit.start = slot
                visit.doctor = doctor
                doctor.free_at = slot + visit.length
                doctor.log.append(visit)
                self.seen.append(visit)
            for visit in deferred:
                heapq.heappush(waiting, visit)
            now += 5

    def name_of(self, visit):
        return self.patients[visit.patient][0]


def print_schedules(clinic):
    for code in sorted(clinic.doctors):
        doctor = clinic.doctors[code]
        print(f"== {doctor.name} [{clock(doctor.start)}-{clock(doctor.end)}] ==")
        events = [(v.start, f"{v.kind:<9}{clinic.name_of(v)} ({v.urgency.name.lower()})", v.length)
                  for v in doctor.log]
        events += [(low, "-- break --", high - low) for low, high in doctor.breaks]
        if not doctor.log:
            print("  no patients")
        for start, label, length in sorted(events):
            print(f"  {clock(start)}-{clock(start + length)}  {label}")
        shift = doctor.end - doctor.start - sum(h - l for l, h in doctor.breaks)
        if shift > 0:
            print(f"  utilisation {doctor.busy_minutes() / shift:.1%}")


def print_statistics(clinic):
    print("== Waiting times ==")
    by_urgency = defaultdict(list)
    for visit in clinic.seen:
        by_urgency[visit.urgency].append(visit.wait)
    for level in Urgency:
        waits = by_urgency.get(level)
        if waits:
            print(f"  {level.name:<10} n={len(waits):<3} avg {sum(waits) / len(waits):5.1f}  max {max(waits)}")
    if clinic.seen:
        worst = max(clinic.seen, key=lambda v: (v.wait, -v.order))
        print(f"  longest wait: {clinic.name_of(worst)}, {worst.wait} min")
    kinds = Counter(v.kind for v in clinic.seen)
    print("  visits:", ", ".join(f"{k} x{n}" for k, n in sorted(kinds.items(), key=lambda p: (-p[1], p[0]))))
    moved = [v for v in clinic.seen if v.preferred and v.preferred != v.doctor.code]
    for visit in moved:
        print(f"  {clinic.name_of(visit)} asked for {visit.preferred}, saw {visit.doctor.code}")


def main():
    clinic = Clinic()
    errors = clinic.load(sys.stdin.read().splitlines())
    if not clinic.doctors:
        print("No doctors on duty.")
    else:
        clinic.run()
        print_schedules(clinic)
        print_statistics(clinic)
    if clinic.unseen:
        print("== Could not be seen ==")
        for visit in sorted(clinic.unseen):
            print(f"  {clinic.name_of(visit)}: {visit.kind} (arrived {clock(visit.arrival)})")
    if clinic.cancelled:
        print("Cancelled:", ", ".join(sorted(clinic.patients[p][0] for p in clinic.cancelled)))
    for number, message in errors:
        print(f"input line {number}: {message}", file=sys.stdout)


if __name__ == "__main__":
    main()
