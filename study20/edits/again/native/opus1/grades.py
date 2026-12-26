"""Keeps the courses, marks and results of a school."""
import sys
from dataclasses import dataclass, field
from fractions import Fraction

MAX_CREDITS = 40
MAX_TRIES = 3

# The form of every command: one letter for the type of each field. A "+" at
# the end stands for one or more words, and a "?" stands before the type of a
# last field that can be missing.
FORMS = {
    "scale": "", "student": "u+", "course": "vxz+", "part": "cpwkmd", "need": "ccg",
    "bonus": "cb", "term": "n", "enrol": "sc", "leave": "sc", "mark": "cpkso?l",
    "marks": "cpk", "excuse": "cpks", "missing": "c", "standing": "sc", "target": "scg",
    "sheet": "c?t", "close": "c", "transcript": "s", "rank": "", "spread": "c",
    "courses": "", "compare": "cc", "plan": "sc", "late": "cq", "change": "scc",
}
MARKS_LINE = "so?l"
# u, v: a new student or course; s, c: one that has to exist; p, n: other names
NAME_CODES = "uvscpn"
RANGES = {
    "x": (1, 30), "z": (1, 500), "w": (1, 100), "k": (1, 20), "m": (1, 1000),
    "d": (0, 19), "b": (0, 20), "q": (0, 100),
}
OPTIONS = {"l": "late", "t": "total"}
BLOCKS = ("scale", "marks")


class CommandError(Exception):
    pass


@dataclass
class Step:
    """One grade of the scale; points are in tenths."""

    grade: str
    percent: int
    points: int


@dataclass
class Part:
    name: str
    weight: int
    count: int
    most: int
    drop: int


@dataclass
class Result:
    student: str
    course: str
    term: str
    total: int       # in tenths of a percent
    grade: str
    points: int      # in tenths


@dataclass
class Mark:
    points: int      # in tenths
    late: bool


@dataclass
class Course:
    name: str
    credits: int
    seats: int
    title: str
    parts: dict = field(default_factory=dict)
    needs: dict = field(default_factory=dict)
    bonus: int = 0
    members: set = field(default_factory=set)
    waiting: list = field(default_factory=list)
    marks: dict = field(default_factory=dict)      # (student, part, k) -> Mark
    late_percent: int = 0      # what late marks lose
    excused: set = field(default_factory=set)
    results: list = field(default_factory=list)
    runs: int = 0

    def weight(self):
        return sum(part.weight for part in self.parts.values())

    def share(self, mark, most):
        """The share of a marked piece of a part with at most this many points."""
        share = Fraction(mark.points, 10 * most)
        if mark.late:
            share *= Fraction(100 - self.late_percent, 100)
        return share

    def forget_marks(self, student):
        for part in self.parts.values():
            for k in range(1, part.count + 1):
                self.marks.pop((student, part.name, k), None)
                self.excused.discard((student, part.name, k))


# ---------------------------------------------------------------- reading

def is_name(text):
    if len(text) > 12 or not "a" <= text[0] <= "z":
        return False
    for char in text:
        if not ("a" <= char <= "z" or "0" <= char <= "9"):
            return False
    return True


def is_grade(text):
    if not "A" <= text[0] <= "Z":
        return False
    return len(text) == 1 or text[1:] in ("+", "-")


def parse_points(text):
    """Points in tenths, or None."""
    whole, dot, digit = text.partition(".")
    if not whole.isdigit():
        return None
    if not dot:
        return int(whole) * 10
    if len(digit) != 1 or not digit.isdigit():
        return None
    return int(whole) * 10 + int(digit)


def parse_field(code, text):
    if code in NAME_CODES:
        if is_name(text):
            return text
    elif code == "g":
        if is_grade(text):
            return text
    elif code == "o" or code == "r":
        points = parse_points(text)
        if points is not None and points <= (10000 if code == "o" else 99):
            return points
    elif code in OPTIONS:
        if text == OPTIONS[code]:
            return text
    else:
        low, high = RANGES[code]
        if text.isdigit() and low <= int(text) <= high:
            return int(text)
    raise CommandError(f"bad field {text}")


def parse_fields(form, fields):
    form, _, option = form.partition("?")
    if len(fields) > len(form):
        form += option
    if form.endswith("+"):
        form = form[:-1]
        if len(fields) <= len(form):
            raise CommandError("wrong number of fields")
    elif len(fields) != len(form):
        raise CommandError("wrong number of fields")
    values = [parse_field(code, text) for code, text in zip(form, fields)]
    if len(fields) > len(form):
        values.append(" ".join(fields[len(form):]))
    return values


def split_fields(line):
    return [item for item in line.split(" ") if item]


def is_ignored(fields):
    return not fields or fields[0].startswith("#")


# ---------------------------------------------------------------- calculation

def round_half_up(value):
    """The nearest whole number of a fraction that is not negative."""
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def show_tenths(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def show_points(tenths):
    if tenths % 10 == 0:
        return str(tenths // 10)
    return show_tenths(tenths)


def show_mark(mark):
    return show_points(mark.points) + (" late" if mark.late else "")


def part_value(course, part, student, open_share):
    """The value of a part, the number of marks and how many of them are dropped.

    open_share is the share of an open piece, or None to leave it out.
    """
    shares = []
    marked = 0
    for k in range(1, part.count + 1):
        key = (student, part.name, k)
        if key in course.excused:
            continue
        if key in course.marks:
            shares.append((course.share(course.marks[key], part.most), True))
            marked += 1
        elif open_share is not None:
            shares.append((open_share, False))
    if not shares:
        return None, marked, 0
    # Among equal shares an open piece is dropped before a marked one.
    shares.sort()
    dropped = min(part.drop, len(shares) - 1)
    kept = shares[dropped:]
    value = sum((share for share, _ in kept), Fraction(0)) / len(kept)
    dropped_marks = len([1 for _, is_mark in shares[:dropped] if is_mark])
    return value, marked, dropped_marks


def total_of(course, student, open_share):
    """The rounded total in tenths of a percent, or None."""
    weighted = Fraction(0)
    weights = 0
    for part in course.parts.values():
        value = part_value(course, part, student, open_share)[0]
        if value is not None:
            weighted += part.weight * value
            weights += part.weight
    if weights == 0:
        return None
    total = weighted / weights * 100 + course.bonus
    return min(round_half_up(total * 10), 1000)


def total_order(total):
    """The key that sorts totals from the highest to the lowest, and None last."""
    return 1 if total is None else -total


def best_results(results):
    """The best result for every (student, course)."""
    best = {}
    for result in results:
        key = (result.student, result.course)
        if key not in best or result.total > best[key].total:
            best[key] = result
    return best


def mean_total(results):
    total = sum(result.total for result in results)
    return show_tenths(round_half_up(Fraction(total, len(results))))


class School:
    def __init__(self, lines):
        self.lines = lines
        self.index = 0
        self.output = []
        self.students = {}
        self.courses = {}
        self.terms = ["first"]
        self.results = []
        self.scale = [
            Step("A", 90, 40), Step("B", 80, 30), Step("C", 70, 20),
            Step("D", 60, 10), Step("F", 0, 0),
        ]

    def emit(self, text):
        self.output.append(text)

    def error(self, number, message):
        self.emit(f"line {number}: {message}")

    # ---- reading

    def run(self):
        while self.index < len(self.lines):
            fields = split_fields(self.lines[self.index])
            self.index += 1
            number = self.index
            if is_ignored(fields):
                continue
            try:
                self.command(number, fields[0], fields[1:])
            except CommandError as error:
                self.error(number, str(error))

    def take_block(self):
        """The numbered fields of the lines of a block, and whether it has an end."""
        block = []
        while self.index < len(self.lines):
            fields = split_fields(self.lines[self.index])
            self.index += 1
            if fields == ["end"]:
                return block, True
            if not is_ignored(fields):
                block.append((self.index, fields))
        return block, False

    def command(self, number, word, fields):
        if word not in FORMS:
            raise CommandError(f"unknown command {word}")
        block = []
        ended = True
        if word in BLOCKS:
            block, ended = self.take_block()
        values = parse_fields(FORMS[word], fields)
        if not ended:
            raise CommandError(f"{word} without end")
        self.check_exists(FORMS[word], values)
        if word == "scale":
            self.set_scale(number, block)
        elif word == "student":
            self.add_student(values[0], values[1])
        elif word == "course":
            self.add_course(values[0], values[1], values[2], values[3])
        elif word == "part":
            self.add_part(values[0], Part(values[1], values[2], values[3], values[4], values[5]))
        elif word == "need":
            self.add_need(values[0], values[1], values[2])
        elif word == "bonus":
            self.courses[values[0]].bonus = values[1]
        elif word == "term":
            self.new_term(values[0])
        elif word == "enrol":
            self.enrol(values[0], values[1])
        elif word == "leave":
            self.leave(values[0], values[1])
        elif word == "mark":
            self.mark(values[0], values[1], values[2], values[3], Mark(values[4], len(values) > 5))
        elif word == "marks":
            self.marks(values[0], values[1], values[2], block)
        elif word == "excuse":
            self.excuse(values[0], values[1], values[2], values[3])
        elif word == "missing":
            self.missing(self.courses[values[0]])
        elif word == "standing":
            self.standing(values[0], values[1])
        elif word == "target":
            self.target(values[0], values[1], values[2])
        elif word == "sheet":
            self.sheet(self.courses[values[0]], len(values) > 1)
        elif word == "close":
            self.close(self.courses[values[0]])
        elif word == "transcript":
            self.transcript(values[0])
        elif word == "rank":
            self.rank()
        elif word == "spread":
            self.spread(self.courses[values[0]])
        elif word == "courses":
            self.list_courses()
        elif word == "compare":
            self.compare(values[0], values[1])
        elif word == "late":
            self.courses[values[0]].late_percent = values[1]
        elif word == "change":
            self.change(values[0], values[1], values[2])
        else:
            self.plan(values[0], values[1])

    def check_exists(self, form, values):
        """Check the students, courses and parts that the fields name."""
        for position, code in enumerate(form.partition("?")[0].rstrip("+")):
            value = values[position]
            if code == "s" and value not in self.students:
                raise CommandError(f"no student {value}")
            if code == "c" and value not in self.courses:
                raise CommandError(f"no course {value}")
            if code == "p" and form.startswith("cpk"):
                course = self.courses[values[0]]
                if value not in course.parts:
                    raise CommandError(f"{course.name} has no part {value}")
                count = course.parts[value].count
                if values[position + 1] > count:
                    raise CommandError(f"{course.name} has only {count} {value}")

    def member_course(self, student, name):
        course = self.courses[name]
        if student not in course.members:
            raise CommandError(f"{student} is not in {name}")
        return course

    def grade_index(self, grade):
        for index, step in enumerate(self.scale):
            if step.grade == grade:
                return index
        raise CommandError(f"no grade {grade}")

    def step_for(self, total):
        for step in self.scale:
            if total >= step.percent * 10:
                return step
        return self.scale[-1]

    def graded(self, total):
        return f"{show_tenths(total)}% {self.step_for(total).grade}"

    # ---- setting up

    def set_scale(self, number, block):
        if self.results or any(course.needs for course in self.courses.values()):
            raise CommandError("grades are in use")
        steps = []
        for line_number, fields in block:
            try:
                grade, percent, points = parse_fields("gqr", fields)
                if any(step.grade == grade for step in steps):
                    raise CommandError(f"grade {grade} is there twice")
                if steps and percent >= steps[-1].percent:
                    raise CommandError(f"{percent} is not below {steps[-1].percent}")
            except CommandError as error:
                self.error(line_number, str(error))
                return
            steps.append(Step(grade, percent, points))
        if not steps or steps[-1].percent != 0:
            self.error(number, "no grade for 0")
            return
        self.scale = steps

    def add_student(self, name, full_name):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = full_name

    def add_course(self, name, credits, seats, title):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats, title)

    def add_part(self, name, part):
        course = self.courses[name]
        if course.members:
            raise CommandError(f"{name} is running")
        if part.drop >= part.count:
            raise CommandError(f"nothing is left of {part.name}")
        weight = course.weight() + part.weight
        if part.name in course.parts:
            weight -= course.parts[part.name].weight
        if weight > 100:
            raise CommandError(f"weights of {name} come to {weight}")
        course.parts[part.name] = part

    def add_need(self, name, needed, grade):
        self.grade_index(grade)
        seen = {needed}
        stack = [needed]
        while stack:
            current = stack.pop()
            if current == name:
                raise CommandError(f"{name} would need itself")
            for other in self.courses[current].needs:
                if other not in seen:
                    seen.add(other)
                    stack.append(other)
        self.courses[name].needs[needed] = grade

    def new_term(self, term):
        for name in sorted(self.courses):
            if self.courses[name].members:
                raise CommandError(f"{name} is running")
        if term in self.terms:
            raise CommandError(f"term {term} was there already")
        self.terms.append(term)
        for name in sorted(self.courses):
            self.fill_seats(self.courses[name])

    # ---- people in courses

    def fill_seats(self, course):
        """Let those who wait move up as long as there are free seats."""
        while course.waiting and len(course.members) < course.seats:
            student = course.waiting.pop(0)
            try:
                self.check_needs(student, course)
                self.check_credits(student, course, "")
            except CommandError as error:
                self.emit(f"{student} cannot move up into {course.name}: {error}")
                continue
            course.members.add(student)
            self.emit(f"{student} moves up into {course.name}")

    def reaches(self, student, name, grade):
        """Whether the best result of the student in a course has this grade."""
        best = best_results(self.courses[name].results).get((student, name))
        return best is not None and self.grade_index(best.grade) <= self.grade_index(grade)

    def check_needs(self, student, course):
        for needed in sorted(course.needs):
            if not self.reaches(student, needed, course.needs[needed]):
                raise CommandError(f"{student} needs {needed} with {course.needs[needed]}")

    def check_credits(self, student, course, left):
        """Check the credits with this course, but without the one named left."""
        credits = course.credits + sum(other.credits for other in self.courses.values()
                                       if student in other.members and other.name != left)
        if credits > MAX_CREDITS:
            raise CommandError(f"{student} would have {credits} credits")

    def check_enrol(self, student, name, left):
        """Check everything for enrol; left is a course that is given up for it, or empty."""
        course = self.courses[name]
        weight = course.weight()
        if weight != 100:
            raise CommandError(f"weights of {name} come to {weight}")
        if student in course.members:
            raise CommandError(f"{student} is in {name} already")
        if student in course.waiting:
            raise CommandError(f"{student} waits for {name} already")
        tries = len([1 for result in course.results if result.student == student])
        if tries >= MAX_TRIES:
            raise CommandError(f"{student} had {name} {tries} times already")
        self.check_needs(student, course)
        self.check_credits(student, course, left)

    def enrol(self, student, name):
        self.check_enrol(student, name, "")
        self.take_place(student, name)

    def take_place(self, student, name):
        """Give the student a seat, or a place in the waiting line."""
        course = self.courses[name]
        if len(course.members) < course.seats and not course.waiting:
            course.members.add(student)
            free = course.seats - len(course.members)
            self.emit(f"{student} is in {name}, {free} seats free")
        else:
            course.waiting.append(student)
            self.emit(f"{student} waits for {name} at place {len(course.waiting)}")

    def leave(self, student, name):
        course = self.courses[name]
        if student in course.members:
            course.members.remove(student)
            course.forget_marks(student)
            self.fill_seats(course)
        elif student in course.waiting:
            course.waiting.remove(student)
        else:
            raise CommandError(f"{student} is not in {name}")

    def change(self, student, old_name, new_name):
        old_course = self.member_course(student, old_name)
        if old_name == new_name:
            raise CommandError("both courses are the same")
        self.check_enrol(student, new_name, old_name)
        old_course.members.remove(student)
        old_course.forget_marks(student)
        self.take_place(student, new_name)
        self.fill_seats(old_course)

    # ---- marks

    def mark(self, name, part_name, k, student, mark):
        course = self.member_course(student, name)
        most = course.parts[part_name].most
        if mark.points > most * 10:
            raise CommandError(f"{show_points(mark.points)} is above {most}")
        key = (student, part_name, k)
        old = course.marks.get(key)
        if old is not None and (old.points != mark.points or old.late != mark.late):
            self.emit(f"{student}: {show_mark(mark)} instead of {show_mark(old)}")
        course.marks[key] = mark
        course.excused.discard(key)

    def marks(self, name, part_name, k, block):
        for line_number, fields in block:
            try:
                values = parse_fields(MARKS_LINE, fields)
                self.check_exists(MARKS_LINE, values)
                self.mark(name, part_name, k, values[0], Mark(values[1], len(values) > 2))
            except CommandError as error:
                self.error(line_number, str(error))

    def excuse(self, name, part_name, k, student):
        course = self.member_course(student, name)
        key = (student, part_name, k)
        course.marks.pop(key, None)
        course.excused.add(key)

    def is_open(self, course, key):
        return key not in course.marks and key not in course.excused

    def missing(self, course):
        found = False
        members = sorted(course.members)
        for part in course.parts.values():
            for k in range(1, part.count + 1):
                students = [student for student in members
                            if self.is_open(course, (student, part.name, k))]
                if students:
                    found = True
                    self.emit(f"{part.name} {k}: {', '.join(students)}")
        if not found:
            self.emit("nothing is missing")

    def count_late(self, course, part, student):
        count = 0
        for k in range(1, part.count + 1):
            mark = course.marks.get((student, part.name, k))
            if mark is not None and mark.late:
                count += 1
        return count

    def standing(self, student, name):
        course = self.member_course(student, name)
        for part in course.parts.values():
            value, marked, dropped = part_value(course, part, student, None)
            shown = "-"
            if value is not None:
                shown = show_tenths(round_half_up(value * 1000)) + "%"
            text = (f"{part.name}: {shown}, weight {part.weight}, "
                    f"{marked} of {part.count}, {dropped} dropped")
            late = self.count_late(course, part, student)
            if late:
                text += f", {late} late"
            self.emit(text)
        total = total_of(course, student, None)
        if total is None:
            self.emit("now: -")
        else:
            self.emit(f"now: {self.graded(total)}")

    def target(self, student, name, grade):
        course = self.member_course(student, name)
        wanted = self.grade_index(grade)
        open_marks = 0
        for part in course.parts.values():
            for k in range(1, part.count + 1):
                if self.is_open(course, (student, part.name, k)):
                    open_marks += 1
        if open_marks == 0:
            raise CommandError("no open marks")
        total = 0
        for percent in range(101):
            total = total_of(course, student, Fraction(percent, 100))
            if self.grade_index(self.step_for(total).grade) <= wanted:
                if percent == 0:
                    self.emit(f"{student} has {grade} in any case")
                else:
                    self.emit(f"{student} needs {percent}% in {open_marks} open marks")
                return
        self.emit(f"{student} cannot reach {grade}, at most {self.graded(total)}")

    def emit_table(self, rows):
        widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
        for row in rows:
            cells = [row[0].ljust(widths[0])]
            for cell, width in zip(row[1:], widths[1:]):
                cells.append(cell.rjust(width))
            self.emit("  ".join(cells))

    def sheet(self, course, by_total):
        if not course.members:
            raise CommandError(f"nobody is in {course.name}")
        total_by_student = {}
        for student in sorted(course.members):
            total_by_student[student] = total_of(course, student, None)
        students = list(total_by_student)
        if by_total:
            students.sort(key=lambda student: total_order(total_by_student[student]))
        rows = [["student"] + list(course.parts) + ["total", "grade"]]
        totals = []
        for student in students:
            row = [student]
            for part in course.parts.values():
                value = part_value(course, part, student, None)[0]
                if value is None:
                    row.append("-")
                else:
                    row.append(show_tenths(round_half_up(value * 1000)))
            total = total_by_student[student]
            if total is None:
                row.extend(["-", "-"])
            else:
                totals.append(total)
                row.extend([show_tenths(total), self.step_for(total).grade])
            rows.append(row)
        self.emit_table(rows)
        mean = "-"
        if totals:
            mean = show_tenths(round_half_up(Fraction(sum(totals), len(totals))))
        self.emit(f"mean {mean}")
        if course.waiting:
            self.emit("waiting: " + ", ".join(course.waiting))

    def close(self, course):
        if not course.members:
            raise CommandError(f"nobody is in {course.name}")
        for student in sorted(course.members):
            total = total_of(course, student, Fraction(0))
            if total is None:
                self.emit(f"{student}: no result")
                continue
            step = self.step_for(total)
            result = Result(student, course.name, self.terms[-1], total, step.grade, step.points)
            course.results.append(result)
            self.results.append(result)
            self.emit(f"{student}: {self.graded(total)}")
        course.members.clear()
        course.marks.clear()
        course.excused.clear()
        course.bonus = 0
        course.runs += 1

    # ---- reports

    def average(self, results):
        """The exact average and the passed credits of some best results."""
        points = 0
        credits = 0
        passed = 0
        for result in results:
            weight = self.courses[result.course].credits
            points += result.points * weight
            credits += weight
            if result.points > 0:
                passed += weight
        return Fraction(points, 10 * credits), passed

    def show_average(self, average):
        hundredths = round_half_up(average * 100)
        return f"{hundredths // 100}.{hundredths % 100:02d}"

    def transcript(self, student):
        self.emit(f"{student}, {self.students[student]}")
        own = [result for result in self.results if result.student == student]
        best = best_results(own)
        for term in self.terms:
            in_term = [result for result in own if result.term == term]
            if in_term:
                self.emit(f"term {term}")
            for result in in_term:
                credits = self.courses[result.course].credits
                line = (f"  {result.course}, {credits} credits: "
                        f"{show_tenths(result.total)}% {result.grade}")
                if best[(student, result.course)] is not result:
                    line += ", does not count"
                self.emit(line)
        current = [name for name in sorted(self.courses) if student in self.courses[name].members]
        if current:
            self.emit("now in " + ", ".join(current))
        if not own:
            self.emit("no results")
            return
        average, passed = self.average(list(best.values()))
        self.emit(f"average {self.show_average(average)}, {passed} credits")

    def rank(self):
        by_student = {}
        for result in best_results(self.results).values():
            if result.student not in by_student:
                by_student[result.student] = []
            by_student[result.student].append(result)
        if not by_student:
            self.emit("no results")
            return
        entries = []
        for student, results in by_student.items():
            average, passed = self.average(results)
            entries.append((-average, -passed, student))
        entries.sort()
        place = 0
        previous = None
        for position, (average, passed, student) in enumerate(entries, 1):
            if (average, passed) != previous:
                place = position
                previous = (average, passed)
            self.emit(f"{place}. {student} {self.show_average(-average)}, {-passed} credits")

    def spread(self, course):
        if not course.results:
            raise CommandError(f"no results in {course.name}")
        for step in self.scale:
            count = len([1 for result in course.results if result.grade == step.grade])
            line = f"{step.grade}: {count}"
            if count:
                line += " " + "#" * count
            self.emit(line)

    def list_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for name in sorted(self.courses):
            course = self.courses[name]
            results = course.results
            passed = "-"
            mean = "-"
            if results:
                good = len([1 for result in results if result.points > 0])
                passed = f"{good * 100 // len(results)}%"
                mean = mean_total(results)
            rows.append([name, str(course.credits), str(course.runs), str(len(results)),
                         passed, mean])
        self.emit_table(rows)

    def compare(self, first, second):
        best_first = best_results(self.courses[first].results)
        best_second = best_results(self.courses[second].results)
        firsts = []
        seconds = []
        for student in self.students:
            if (student, first) in best_first and (student, second) in best_second:
                firsts.append(best_first[(student, first)])
                seconds.append(best_second[(student, second)])
        if not firsts:
            raise CommandError("nobody has both")
        self.emit(f"{len(firsts)} students, {first} {mean_total(firsts)}, "
                  f"{second} {mean_total(seconds)}")
        higher = len([1 for a, b in zip(firsts, seconds) if a.total > b.total])
        lower = len([1 for a, b in zip(firsts, seconds) if a.total < b.total])
        self.emit(f"better in {first}: {higher}, better in {second}: {lower}")

    def plan(self, student, goal):
        unmet = {}
        stack = [goal]
        while stack:
            name = stack.pop()
            if name in unmet:
                continue
            needs = self.courses[name].needs
            unmet[name] = [other for other in needs
                           if not self.reaches(student, other, needs[other])]
            stack.extend(unmet[name])
        steps = {}

        def step_of(name):
            if name not in steps:
                steps[name] = 1 + max([step_of(other) for other in unmet[name]], default=0)
            return steps[name]

        for name in unmet:
            step_of(name)
        for number in range(1, steps[goal] + 1):
            names = sorted(name for name in unmet if steps[name] == number)
            self.emit(f"step {number}: {', '.join(names)}")


def main():
    sys.setrecursionlimit(10000)
    lines = [line.rstrip("\r") for line in sys.stdin.read().split("\n")]
    if lines and lines[-1] == "":
        lines.pop()
    school = School(lines)
    school.run()
    for text in school.output:
        print(text)


if __name__ == "__main__":
    main()
