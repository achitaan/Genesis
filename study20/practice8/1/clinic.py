"""Discrete event simulation of a walk-in clinic.

The input configures the clinic and lists the patients::

    doctors 2
    close 180
    seed 7
    patience 45
    break 60 15                      a doctor rests 15 minutes from minute 60
    patient Ana 5 urgent 20          arrives at 5, needs about 20 minutes
    walkins 10 90 12                 a random patient every ~12 minutes

Times are minutes after opening.
"""

import heapq
import itertools
import sys
from collections import defaultdict

PRIORITIES = {"urgent": 0, "normal": 1, "routine": 2}
DEFAULT_SETTINGS = {"doctors": 1, "close": 240, "seed": 1, "patience": 60}
LONG_WAIT = 30
MAX_MINUTES = 24 * 60


class ConfigError(Exception):
    """A line of the configuration cannot be used."""


class Random:
    """Small linear congruential generator, stable across Python versions."""

    MODULUS = 2**31 - 1
    MULTIPLIER = 48271

    def __init__(self, seed):
        self.state = seed % self.MODULUS or 1

    def below(self, limit):
        self.state = self.state * self.MULTIPLIER % self.MODULUS
        return self.state % limit

    def around(self, mean):
        """Return a whole number spread evenly over mean +/- 50%, at least 1."""
        spread = mean // 2
        return max(1, mean - spread + self.below(2 * spread + 1))


class EventQueue:
    """Callbacks ordered by time; ties run in the order they were added."""

    def __init__(self):
        self.now = 0
        self._heap = []
        self._sequence = itertools.count()

    def schedule(self, time, action, *args):
        if time < self.now:
            raise ValueError(f"cannot schedule at {time}, it is already {self.now}")
        heapq.heappush(self._heap, (time, next(self._sequence), action, args))

    def after(self, delay, action, *args):
        self.schedule(self.now + delay, action, *args)

    def run(self):
        while self._heap:
            self.now, _, action, args = heapq.heappop(self._heap)
            action(*args)


class Patient:
    def __init__(self, name, arrival, priority, need):
        self.name = name
        self.arrival = arrival
        self.priority = priority
        self.need = need
        self.started = None
        self.outcome = "waiting"

    def __lt__(self, other):
        return self.rank < other.rank

    @property
    def rank(self):
        return (PRIORITIES[self.priority], self.arrival, self.name)

    @property
    def wait(self):
        return self.started - self.arrival


class Config:
    """Settings, patients and breaks read from the input."""

    def __init__(self):
        self.settings = dict(DEFAULT_SETTINGS)
        self.patients = []
        self.walkins = []
        self.breaks = []

    def read_line(self, line):
        keyword, *args = line.split()
        if keyword in self.settings:
            self.settings[keyword] = self._numbers(args, 1)[0]
        elif keyword == "break":
            start, length = self._numbers(args, 2)
            self.breaks.append((start, length))
        elif keyword == "walkins":
            first, last, gap = self._numbers(args, 3)
            if last < first:
                raise ConfigError("walk-ins end before they begin")
            self.walkins.append((first, last, gap))
        elif keyword == "patient":
            self._read_patient(args)
        else:
            raise ConfigError(f"unknown keyword {keyword!r}")

    def _read_patient(self, args):
        if len(args) != 4:
            raise ConfigError("patient needs NAME ARRIVAL PRIORITY MINUTES")
        name, arrival, priority, need = args
        if priority not in PRIORITIES:
            raise ConfigError(f"unknown priority {priority!r}")
        if any(patient.name == name for patient in self.patients):
            raise ConfigError(f"patient {name} listed twice")
        arrival, need = self._numbers([arrival, need], 2)
        self.patients.append(Patient(name, arrival, priority, need))

    @staticmethod
    def _numbers(args, count):
        if len(args) != count:
            raise ConfigError(f"expected {count} number(s), got {len(args)}")
        try:
            numbers = [int(arg) for arg in args]
        except ValueError:
            raise ConfigError("expected whole numbers") from None
        if any(not 1 <= number <= MAX_MINUTES for number in numbers):
            raise ConfigError(f"numbers must be from 1 to {MAX_MINUTES}")
        return numbers


class Clinic:
    def __init__(self, config, log):
        self.settings = config.settings
        self.log = log
        self.events = EventQueue()
        self.random = Random(self.settings["seed"])
        self.waiting = []
        self.patients = []
        self.idle_doctors = list(range(1, self.settings["doctors"] + 1))
        self.pending_breaks = []
        self.busy_minutes = defaultdict(int)
        self.longest_queue = 0
        self.walkin_numbers = itertools.count(1)

        for patient in config.patients:
            self.events.schedule(patient.arrival, self.arrive, patient)
        for first, last, gap in config.walkins:
            self.events.schedule(first, self.walk_in, last, gap)
        for start, length in config.breaks:
            self.events.schedule(start, self.request_break, length)
        self.events.schedule(self.settings["close"], self.close)

    @property
    def is_closed(self):
        return self.events.now >= self.settings["close"]

    def say(self, message):
        now = self.events.now
        self.log(f"{now // 60:02d}:{now % 60:02d} {message}")

    def run(self):
        self.events.run()

    def walk_in(self, last, gap):
        """Admit a random patient and schedule the next one."""
        name = f"walk-in-{next(self.walkin_numbers)}"
        priority = "normal" if self.random.below(3) else "routine"
        need = self.random.around(14)
        self.arrive(Patient(name, self.events.now, priority, need))
        delay = self.random.around(gap)
        if self.events.now + delay <= last:
            self.events.after(delay, self.walk_in, last, gap)

    def arrive(self, patient):
        self.patients.append(patient)
        if self.is_closed:
            patient.outcome = "turned away"
            self.say(f"{patient.name} finds the door closed")
            return
        self.say(f"{patient.name} arrives ({patient.priority})")
        heapq.heappush(self.waiting, patient)
        self.assign()
        if patient.started is None:
            self.longest_queue = max(self.longest_queue, len(self.waiting))
            if patient.priority != "urgent":
                self.events.after(self.settings["patience"], self.give_up, patient)

    def give_up(self, patient):
        """Remove a patient who has waited too long, if still waiting."""
        if patient not in self.waiting:
            return
        self.waiting.remove(patient)
        heapq.heapify(self.waiting)
        patient.outcome = "left"
        self.say(f"{patient.name} leaves without being seen")

    def assign(self):
        """Give idle doctors their break or their next patient."""
        while self.idle_doctors and self.pending_breaks:
            length = self.pending_breaks.pop(0)
            doctor = self.idle_doctors.pop(0)
            self.say(f"doctor {doctor} takes a break")
            self.events.after(length, self.free_doctor, doctor)
        while self.idle_doctors and self.waiting:
            self.begin_visit(self.idle_doctors.pop(0), heapq.heappop(self.waiting))

    def begin_visit(self, doctor, patient):
        patient.started = self.events.now
        patient.outcome = "in treatment"
        duration = self.random.around(patient.need)
        self.busy_minutes[doctor] += duration
        self.say(f"doctor {doctor} sees {patient.name} after {patient.wait} min")
        self.events.after(duration, self.finish_visit, doctor, patient)

    def finish_visit(self, doctor, patient):
        patient.outcome = "treated"
        self.say(f"{patient.name} is done")
        self.free_doctor(doctor)

    def request_break(self, length):
        self.pending_breaks.append(length)
        self.assign()

    def free_doctor(self, doctor):
        self.idle_doctors.append(doctor)
        self.idle_doctors.sort()
        self.assign()

    def close(self):
        self.say(f"doors close, {len(self.waiting)} still waiting")


def print_summary(clinic):
    outcomes = defaultdict(list)
    waits = defaultdict(list)
    for patient in clinic.patients:
        outcomes[patient.outcome].append(patient.name)
        if patient.started is not None:
            waits[patient.priority].append(patient.wait)

    print("-- summary --")
    for outcome, names in sorted(outcomes.items()):
        print(f"{outcome}: {len(names)} ({', '.join(names)})")
    for priority in PRIORITIES:
        times = waits[priority]
        if not times:
            print(f"{priority}: nobody seen")
            continue
        average = sum(times) / len(times)
        long_waits = sum(time > LONG_WAIT for time in times)
        print(
            f"{priority}: average wait {average:.1f}, worst {max(times)}, "
            f"over {LONG_WAIT} min: {long_waits}"
        )
    print(f"longest queue: {clinic.longest_queue}")
    finished = max(clinic.events.now, 1)
    for doctor in range(1, clinic.settings["doctors"] + 1):
        busy = clinic.busy_minutes[doctor]
        print(f"doctor {doctor}: {busy} min busy ({100 * busy / finished:.0f}%)")


def main():
    config = Config()
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        line = line.partition("#")[0].strip()
        if not line:
            continue
        try:
            config.read_line(line)
        except ConfigError as error:
            print(f"line {number} ignored: {error}")
    clinic = Clinic(config, log=print)
    clinic.run()
    print_summary(clinic)


if __name__ == "__main__":
    main()
