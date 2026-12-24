"""Score an orienteering event from course definitions and punch records.

Input has [controls], [courses], [runners] and [punches] sections.
"""

import math
import sys
from dataclasses import dataclass, field

MAP_SCALE = 10  # metres per map grid unit
SUSPICIOUS_SPEED = 6.0  # metres per second between controls
SCORE_PENALTY = 10  # points lost per started minute over the limit


class EventError(Exception):
    pass


@dataclass(frozen=True)
class Control:
    code: str
    x: float
    y: float

    def distance_to(self, other):
        return math.hypot(self.x - other.x, self.y - other.y) * MAP_SCALE


@dataclass(frozen=True)
class Punch:
    code: str
    seconds: int


@dataclass
class Result:
    status: str  # "OK", "MP" (mispunch), "DNF" or "DNS"
    time: int | None = None
    score: int = 0
    splits: list = field(default_factory=list)
    notes: list = field(default_factory=list)


class Course:
    """Base class: a course knows its controls and how to judge a run."""

    def __init__(self, name, controls):
        self.name = name
        self.controls = controls

    def judge(self, punches):
        """Return a Result for punches that begin with S."""
        raise NotImplementedError

    def sort_key(self, result):
        raise NotImplementedError


class LineCourse(Course):
    """Controls must be visited in the given order; extras are ignored."""

    def judge(self, punches):
        wanted = [c.code for c in self.controls]
        result = Result("OK")
        start = previous = punches[0].seconds
        index = 0
        for punch in punches[1:]:
            if index < len(wanted) and punch.code == wanted[index]:
                result.splits.append((punch.code, punch.seconds - previous))
                previous = punch.seconds
                index += 1
            if punch.code == "F":
                result.time = punch.seconds - start
                result.splits.append(("F", punch.seconds - previous))
                break
        if result.time is None:
            result.status = "DNF"
        elif index < len(wanted):
            result.status = "MP"
            result.notes.append("missing " + " ".join(wanted[index:]))
        return result

    def sort_key(self, result):
        return (result.time,)

    def length(self, start, finish):
        path = [start, *self.controls, finish]
        return sum(a.distance_to(b) for a, b in zip(path, path[1:]))


class ScoreCourse(Course):
    """Visit any controls for points before the time limit."""

    def __init__(self, name, controls, limit):
        super().__init__(name, controls)
        self.limit = limit

    def judge(self, punches):
        codes = {c.code for c in self.controls}
        visited = []
        start = punches[0].seconds
        result = Result("DNF")
        for punch in punches[1:]:
            if punch.code == "F":
                result.status, result.time = "OK", punch.seconds - start
                break
            if punch.code in codes and punch.code not in visited:
                visited.append(punch.code)
        if result.time is None:
            return result
        # A control is worth the tens digit of its code, times ten.
        gross = sum(int(code) // 10 * 10 for code in visited)
        over = max(0, result.time - self.limit)
        penalty = math.ceil(over / 60) * SCORE_PENALTY
        result.score = max(0, gross - penalty)
        if penalty:
            result.notes.append(f"{gross} less {penalty} late")
        return result

    def sort_key(self, result):
        return (-result.score, result.time)


@dataclass
class Runner:
    bib: int
    name: str
    club: str
    course: Course
    punches: list = field(default_factory=list)


class Event:
    def __init__(self):
        self.controls = {}
        self.courses = {}
        self.runners = {}

    def add_control(self, fields):
        code, x, y = expect(fields, 3)
        if code in self.controls:
            raise EventError(f"control {code} repeated")
        if code not in ("S", "F") and not code.isdigit():
            raise EventError(f"control code {code} must be numeric")
        self.controls[code] = Control(code, to_number(x), to_number(y))

    def add_course(self, fields):
        if len(fields) < 3:
            raise EventError("a course needs a name, a type and controls")
        name, kind, *rest = fields
        if name in self.courses:
            raise EventError(f"course {name} repeated")
        if kind == "line":
            self.courses[name] = LineCourse(name, self.resolve(rest))
        elif kind == "score":
            limit = parse_clock(rest[0])
            self.courses[name] = ScoreCourse(name, self.resolve(rest[1:]), limit)
        else:
            raise EventError(f"unknown course type {kind}")

    def resolve(self, codes):
        missing = [c for c in codes if c not in self.controls]
        if missing:
            raise EventError("unknown control " + ", ".join(missing))
        return [self.controls[c] for c in codes]

    def add_runner(self, fields):
        bib, name, club, course = expect(" ".join(fields).split(","), 4)
        bib, course = to_int(bib.strip()), course.strip()
        if bib in self.runners:
            raise EventError(f"bib {bib} already taken")
        if course not in self.courses:
            raise EventError(f"unknown course {course}")
        self.runners[bib] = Runner(bib, name.strip(), club.strip(),
                                   self.courses[course])

    def add_punch(self, fields):
        bib, code, clock = expect(fields, 3)
        runner = self.runners.get(to_int(bib))
        if runner is None:
            raise EventError(f"no runner with bib {bib}")
        if code not in self.controls:
            raise EventError(f"punch at unknown control {code}")
        punch = Punch(code, parse_clock(clock))
        if runner.punches and punch.seconds < runner.punches[-1].seconds:
            raise EventError(f"bib {bib}: punch time goes backwards")
        runner.punches.append(punch)

    def evaluate(self, runner):
        starts = [i for i, p in enumerate(runner.punches) if p.code == "S"]
        if not starts:
            return Result("DNS")
        # A repeated start punch means the runner was restarted.
        punches = runner.punches[starts[-1]:]
        result = runner.course.judge(punches)
        result.notes += self.speed_warnings(punches)
        return result

    def speed_warnings(self, punches):
        warnings = []
        for a, b in zip(punches, punches[1:]):
            metres = self.controls[a.code].distance_to(self.controls[b.code])
            elapsed = b.seconds - a.seconds
            if metres > 0 and metres > elapsed * SUSPICIOUS_SPEED:
                warnings.append(f"check {a.code}-{b.code}: {metres:.0f} m "
                                f"in {elapsed} s")
        return warnings


def expect(fields, count):
    if len(fields) != count:
        raise EventError(f"expected {count} fields, got {len(fields)}")
    return fields


def to_int(text):
    if not text.isdigit():
        raise EventError(f"'{text}' is not a number")
    return int(text)


def to_number(text):
    try:
        return float(text)
    except ValueError:
        raise EventError(f"'{text}' is not a coordinate") from None


def parse_clock(text):
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise EventError(f"bad time '{text}'")
    if any(int(p) >= 60 for p in parts[1:]):
        raise EventError(f"bad time '{text}'")
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


def show_time(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"


def read_event(lines):
    event = Event()
    handlers = {
        "[controls]": event.add_control,
        "[courses]": event.add_course,
        "[runners]": event.add_runner,
        "[punches]": event.add_punch,
    }
    handler = None
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("["):
                handler = handlers.get(line)
                if handler is None:
                    raise EventError(f"unknown section {line}")
            elif handler is None:
                raise EventError("line outside any section")
            else:
                handler(line.split())
        except EventError as error:
            print(f"line {number}: {error}")
    return event


def print_course(event, course, results):
    header = course.name
    if isinstance(course, LineCourse) and {"S", "F"} <= event.controls.keys():
        length = course.length(event.controls["S"], event.controls["F"])
        header += f" ({length / 1000:.2f} km)"
    print(f"\n== {header} ==")
    finishers = sorted((r for r in results if r[1].status == "OK"),
                       key=lambda r: (course.sort_key(r[1]), r[0].bib))
    place, previous = 0, None
    for position, (runner, result) in enumerate(finishers, 1):
        key = course.sort_key(result)
        if key != previous:
            place, previous = position, key
        value = show_time(result.time)
        if isinstance(course, ScoreCourse):
            value = f"{result.score} pts  {value}"
        print(f"{place:>3}. {runner.name:<16}{runner.club:<8}{value}")
    for runner, result in results:
        if result.status != "OK":
            print(f"  -  {runner.name:<16}{runner.club:<8}{result.status}")
    for runner, result in results:
        for note in result.notes:
            print(f"     * {runner.name}: {note}")


def print_best_splits(results):
    best = {}
    for runner, result in results:
        if result.status != "OK":
            continue
        for leg, (code, seconds) in enumerate(result.splits):
            current = best.get((leg, code))
            if current is None or seconds < current[0]:
                best[(leg, code)] = (seconds, runner.name)
    for (leg, code), (seconds, name) in sorted(best.items()):
        print(f"     leg {leg + 1} to {code}: {show_time(seconds)} {name}")


def main():
    event = read_event(sys.stdin)
    clubs = {}
    for course in event.courses.values():
        results = [(r, event.evaluate(r))
                   for r in sorted(event.runners.values(), key=lambda r: r.bib)
                   if r.course is course]
        print_course(event, course, results)
        print_best_splits(results)
        for runner, result in results:
            tally = clubs.setdefault(runner.club, [0, 0])
            tally[0] += 1
            tally[1] += result.status == "OK"
    print("\n== clubs ==")
    for club, (entered, finished) in sorted(clubs.items()):
        print(f"{club:<8}{finished}/{entered} classified")


if __name__ == "__main__":
    main()
