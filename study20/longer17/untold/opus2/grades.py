#!/usr/bin/env python3
"""Keep the courses, marks and results of a school.

Reads commands from standard input and prints the answers.  The program has these parts:

  * Scale, Part, Record, Course, Student, Result: what is kept, and how totals are calculated
  * School: the state as a whole and the rules for needs, seats, terms and plans
  * formatting of percentages and tables
  * Interpreter: checks the command lines, carries them out and prints the output

Totals are kept as whole numbers of tenths of a percent, so 830 stands for 83.0%.  All other
calculations are done with Fractions.
"""

import re
import sys
from dataclasses import dataclass, field
from fractions import Fraction

MAX_CREDITS = 40
FULL_WEIGHT = 100
MAX_TOTAL = 1000  # in tenths of a percent


class CommandError(Exception):
    """A mistake in the input; its text is the message to print.

    The line is that of the command if none is given.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def round_half_up(value):
    """The nearest whole number, for values of 0 or more."""
    return int(value + Fraction(1, 2))


def mean(values):
    return Fraction(sum(values), len(values))


# ---------------------------------------------------------------- the things that are kept


@dataclass(frozen=True)
class Grade:
    name: str
    percent: int
    points: Fraction

    @property
    def passed(self):
        return self.points > 0


class Scale:
    """The grades from the best to the worst, which begins at 0 percent."""

    def __init__(self, grades):
        self.grades = grades
        self.ranks = {grade.name: rank for rank, grade in enumerate(grades)}

    def __contains__(self, name):
        return name in self.ranks

    def grade_for(self, total):
        """The grade for a total in tenths of a percent."""
        return next(grade for grade in self.grades if total >= grade.percent * 10)

    def reaches(self, grade, wanted_name):
        """Whether the grade is the wanted one or a better one."""
        return self.ranks[grade.name] <= self.ranks[wanted_name]


FIRST_SCALE = Scale(
    [
        Grade(name, percent, Fraction(points))
        for name, percent, points in (
            ("A", 90, 4), ("B", 80, 3), ("C", 70, 2), ("D", 60, 1), ("F", 0, 0),
        )
    ]
)


@dataclass(frozen=True)
class Part:
    """A part of the marks of a course, made of a number of pieces."""

    name: str
    weight: int
    count: int
    most: int
    drop: int

    def dropped(self, shares):
        """How many of so many shares are dropped."""
        return max(0, min(self.drop, shares - 1))

    def value(self, points, assumed_share=None, open_pieces=0):
        """The mean of the best shares, or None if there are none.

        The open pieces count with the assumed share if there is one.
        """
        shares = [Fraction(each) / self.most for each in points]
        if assumed_share is not None:
            shares += [Fraction(assumed_share)] * open_pieces
        if not shares:
            return None
        return mean(sorted(shares)[self.dropped(len(shares)):])


class Record:
    """The marks and excuses of a student in a course."""

    def __init__(self):
        self.marks = {}  # part name -> {piece -> points}
        self.excuses = {}  # part name -> set of pieces

    def marks_in(self, part):
        return self.marks.get(part.name, {})

    def set_mark(self, part, piece, points):
        """Set the points and return the older ones, or None."""
        marks = self.marks.setdefault(part.name, {})
        older = marks.get(piece)
        marks[piece] = points
        self.excuses.get(part.name, set()).discard(piece)
        return older

    def excuse(self, part, piece):
        self.marks.get(part.name, {}).pop(piece, None)
        self.excuses.setdefault(part.name, set()).add(piece)

    def is_open(self, part, piece):
        return piece not in self.marks_in(part) and piece not in self.excuses.get(part.name, ())

    def open_count(self, part):
        return part.count - len(self.marks_in(part)) - len(self.excuses.get(part.name, ()))

    def value(self, part, assumed_share=None):
        points = self.marks_in(part).values()
        return part.value(points, assumed_share, self.open_count(part))


class Course:
    def __init__(self, name, credits, seats):
        self.name = name
        self.credits = credits
        self.seats = seats
        self.parts = {}  # name -> Part, in order
        self.needs = {}  # name of the needed course -> name of the grade
        self.bonus = 0
        self.records = {}  # name of a student in the course -> Record
        self.waiting = []  # names of students
        self.runs = 0
        self.results = []

    def total_weight(self):
        return sum(part.weight for part in self.parts.values())

    def free_seats(self):
        return self.seats - len(self.records)

    def members(self):
        """The pairs (student name, Record) of those in the course, by name."""
        return sorted(self.records.items(), key=lambda entry: entry[0])

    def total(self, record, assumed_share=None):
        """The total in tenths of a percent, or None if no part has a value."""
        weights = 0
        weighted = Fraction(0)
        for part in self.parts.values():
            value = record.value(part, assumed_share)
            if value is not None:
                weights += part.weight
                weighted += part.weight * value
        if weights == 0:
            return None
        percentage = weighted / weights * 100 + self.bonus
        return min(MAX_TOTAL, round_half_up(percentage * 10))


@dataclass(frozen=True)
class Result:
    """What a student got when a course was closed."""

    student: str
    course: Course
    term: str
    total: int  # in tenths of a percent
    grade: Grade


@dataclass
class Student:
    name: str
    full_name: str
    results: list = field(default_factory=list)  # in the order of closing

    def best_results(self):
        """Map the name of every course with results to the best one, the first of equals."""
        best = {}
        for result in self.results:
            name = result.course.name
            if name not in best or result.total > best[name].total:
                best[name] = result
        return best

    def standing(self):
        """The exact average of the grade points and the credits that are passed."""
        best = self.best_results().values()
        credits = sum(result.course.credits for result in best)
        points = sum(result.course.credits * result.grade.points for result in best)
        passed = sum(result.course.credits for result in best if result.grade.passed)
        return Fraction(points) / credits, passed


# ---------------------------------------------------------------- the school


class School:
    def __init__(self):
        self.scale = FIRST_SCALE
        self.students = {}
        self.courses = {}
        self.terms = ["first"]

    @property
    def term(self):
        return self.terms[-1]

    def courses_by_name(self):
        return [self.courses[name] for name in sorted(self.courses)]

    def courses_of(self, student):
        """The courses that the student is in, by name."""
        return [course for course in self.courses_by_name() if student.name in course.records]

    def grades_in_use(self):
        return any(course.needs or course.results for course in self.courses.values())

    def needs_course(self, course, wanted):
        """Whether the course is the wanted one or needs it, directly or through others."""
        seen = {course.name}
        waiting = [course]
        while waiting:
            current = waiting.pop()
            if current is wanted:
                return True
            for name in current.needs:
                if name not in seen:
                    seen.add(name)
                    waiting.append(self.courses[name])
        return False

    def unmet_needs(self, student, course):
        """The pairs (course name, grade name) the student does not reach, by course name."""
        best = student.best_results()
        return [
            (name, grade)
            for name, grade in sorted(course.needs.items())
            if name not in best or not self.scale.reaches(best[name].grade, grade)
        ]

    def move_up(self, course):
        """Give the free seats to those who wait; return their names."""
        moved = course.waiting[: course.free_seats()]
        del course.waiting[: len(moved)]
        for name in moved:
            course.records[name] = Record()
        return moved

    def close(self, course):
        """End the course for this term; return pairs (student name, Result or None)."""
        outcome = []
        for name, record in course.members():
            total = course.total(record, assumed_share=0)
            result = None
            if total is not None:
                grade = self.scale.grade_for(total)
                result = Result(name, course, self.term, total, grade)
                course.results.append(result)
                self.students[name].results.append(result)
            outcome.append((name, result))
        course.records = {}
        course.bonus = 0
        course.runs += 1
        return outcome

    def plan(self, student, goal):
        """The names of the courses to pass before and with the goal, as a list of steps."""
        needed = {}  # course name -> names of the needed courses that are not reached
        waiting = [goal.name]
        while waiting:
            name = waiting.pop()
            if name not in needed:
                needs = self.unmet_needs(student, self.courses[name])
                needed[name] = [needed_name for needed_name, _ in needs]
                waiting.extend(needed[name])
        steps = []
        done = set()
        while len(done) < len(needed):
            step = sorted(
                name
                for name, needs in needed.items()
                if name not in done and done.issuperset(needs)
            )
            steps.append(step)
            done.update(step)
        return steps


# ---------------------------------------------------------------- formatting


def format_points(points):
    return str(points) if points.denominator == 1 else f"{float(points):.1f}"


def format_decimal(value, digits):
    """A value of 0 or more, rounded to 1 or more digits after the point."""
    unit = 10**digits
    whole, rest = divmod(round_half_up(value * unit), unit)
    return f"{whole}.{rest:0{digits}}"


def format_total(tenths):
    """A total, or an exact mean of totals, without %."""
    return format_decimal(Fraction(tenths) / 10, 1)


def format_value(value):
    """The value of a part as a percentage without %, or "-"."""
    return "-" if value is None else format_decimal(value * 100, 1)


def format_table(rows):
    """The lines of a table; the first column stands at the left, the others at the right."""
    widths = [max(map(len, column)) for column in zip(*rows)]
    return [
        "  ".join(
            [row[0].ljust(widths[0])]
            + [cell.rjust(width) for cell, width in zip(row[1:], widths[1:])]
        )
        for row in rows
    ]


# ---------------------------------------------------------------- fields


def bad_field(text):
    return CommandError(f"bad field {text}")


def number(low, high):
    def read(text):
        if re.fullmatch("[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise bad_field(text)

    return read


def decimal(high):
    """A reader for numbers from 0 to high that may have one digit after a point."""

    def read(text):
        if re.fullmatch(r"[0-9]+(\.[0-9])?", text) and Fraction(text) <= high:
            return Fraction(text)
        raise bad_field(text)

    return read


def matching(pattern):
    def read(text):
        if re.fullmatch(pattern, text):
            return text
        raise bad_field(text)

    return read


NAME = matching("[a-z][a-z0-9]{0,11}")
GRADE = matching("[A-Z][+-]?")
PIECE = number(1, 20)
POINTS = decimal(1000)
GRADE_POINTS = decimal(Fraction(99, 10))


class Existing:
    """A field with the name of a student or course that must be there already.

    The form of the name is checked with the other fields, its existence after all of them.
    """

    def __init__(self, kind):
        self.kind = kind


STUDENT = Existing("student")
COURSE = Existing("course")
WORDS = object()  # one or more words up to the end of the line


def read_fields(readers, fields):
    """Check the number of the fields and their forms; return their values."""
    if readers and readers[-1] is WORDS:
        fixed = len(readers) - 1
        if len(fields) <= fixed:
            raise CommandError("wrong number of fields")
        return read_fields(readers[:-1], fields[:fixed]) + [" ".join(fields[fixed:])]
    if len(fields) != len(readers):
        raise CommandError("wrong number of fields")
    return [
        (NAME if isinstance(reader, Existing) else reader)(text)
        for reader, text in zip(readers, fields)
    ]


# ---------------------------------------------------------------- input


class LineReader:
    """The numbered lines of the input that are neither blank nor comments."""

    def __init__(self, text):
        self.lines = [
            (line_number, line.split())
            for line_number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.position = 0

    def next_line(self):
        """The next pair (line number, fields), or None at the end."""
        if self.position == len(self.lines):
            return None
        self.position += 1
        return self.lines[self.position - 1]

    def read_block(self):
        """The pairs up to the line with end, or None if there is no such line.

        In both cases the block has been read afterwards.
        """
        block = []
        while (entry := self.next_line()) is not None:
            if entry[1] == ["end"]:
                return block
            block.append(entry)
        return None


# ---------------------------------------------------------------- commands


@dataclass(frozen=True)
class Command:
    method: object
    readers: tuple
    has_block: bool = False


class Interpreter:
    """Carries out command lines and writes their output with the function output."""

    def __init__(self, reader, output):
        self.reader = reader
        self.output = output
        self.school = School()
        self.commands = {
            "scale": Command(self.scale, (), has_block=True),
            "student": Command(self.student, (NAME, WORDS)),
            "course": Command(self.course, (NAME, number(1, 30), number(1, 500), WORDS)),
            "part": Command(
                self.part,
                (COURSE, NAME, number(1, 100), number(1, 20), number(1, 1000), number(0, 19)),
            ),
            "need": Command(self.need, (COURSE, COURSE, GRADE)),
            "bonus": Command(self.bonus, (COURSE, number(0, 20))),
            "term": Command(self.term, (NAME,)),
            "enrol": Command(self.enrol, (STUDENT, COURSE)),
            "leave": Command(self.leave, (STUDENT, COURSE)),
            # The student of mark and excuse is looked up after the part.
            "mark": Command(self.mark, (COURSE, NAME, PIECE, NAME, POINTS)),
            "marks": Command(self.marks, (COURSE, NAME, PIECE), has_block=True),
            "excuse": Command(self.excuse, (COURSE, NAME, PIECE, NAME)),
            "missing": Command(self.missing, (COURSE,)),
            "standing": Command(self.standing, (STUDENT, COURSE)),
            "target": Command(self.target, (STUDENT, COURSE, GRADE)),
            "sheet": Command(self.sheet, (COURSE,)),
            "close": Command(self.close, (COURSE,)),
            "transcript": Command(self.transcript, (STUDENT,)),
            "rank": Command(self.rank, ()),
            "spread": Command(self.spread, (COURSE,)),
            "courses": Command(self.courses, ()),
            "compare": Command(self.compare, (COURSE, COURSE)),
            "plan": Command(self.plan, (STUDENT, COURSE)),
        }

    def run(self):
        while (entry := self.reader.next_line()) is not None:
            line_number, fields = entry
            try:
                self.execute(*fields)
            except CommandError as error:
                self.report(error, line_number)

    def report(self, error, line_number):
        self.output(f"line {error.line or line_number}: {error}")

    def execute(self, word, *fields):
        command = self.commands.get(word)
        if command is None:
            raise CommandError(f"unknown command {word}")
        block = self.reader.read_block() if command.has_block else None
        values = read_fields(command.readers, fields)
        if command.has_block and block is None:
            raise CommandError(f"{word} without end")
        values = [
            self.find(reader.kind, value) if isinstance(reader, Existing) else value
            for reader, value in zip(command.readers, values)
        ]
        if command.has_block:
            values.append(block)
        command.method(*values)

    # Checks

    def find(self, kind, name):
        table = self.school.students if kind == "student" else self.school.courses
        if name not in table:
            raise CommandError(f"no {kind} {name}")
        return table[name]

    @staticmethod
    def find_part(course, name, piece):
        part = course.parts.get(name)
        if part is None:
            raise CommandError(f"{course.name} has no part {name}")
        if piece > part.count:
            raise CommandError(f"{course.name} has only {part.count} {name}")
        return part

    @staticmethod
    def find_record(student, course):
        if student.name not in course.records:
            raise CommandError(f"{student.name} is not in {course.name}")
        return course.records[student.name]

    def check_grade(self, name):
        if name not in self.school.scale:
            raise CommandError(f"no grade {name}")

    @staticmethod
    def check_not_running(course):
        if course.records:
            raise CommandError(f"{course.name} is running")

    @staticmethod
    def check_not_empty(course):
        if not course.records:
            raise CommandError(f"nobody is in {course.name}")

    # Setting up

    def scale(self, block):
        if self.school.grades_in_use():
            raise CommandError("grades are in use")
        grades = []
        for line_number, fields in block:
            try:
                grades.append(self.read_grade(fields, grades))
            except CommandError as error:
                raise CommandError(str(error), line_number) from None
        if not grades or grades[-1].percent != 0:
            raise CommandError("no grade for 0")
        self.school.scale = Scale(grades)

    @staticmethod
    def read_grade(fields, better_grades):
        """The grade of a line in a scale, checked against those of the lines before."""
        grade = Grade(*read_fields((GRADE, number(0, 100), GRADE_POINTS), fields))
        if any(better.name == grade.name for better in better_grades):
            raise CommandError(f"grade {grade.name} is there twice")
        if better_grades and grade.percent >= better_grades[-1].percent:
            raise CommandError(f"{grade.percent} is not below {better_grades[-1].percent}")
        return grade

    def student(self, name, full_name):
        if name in self.school.students:
            raise CommandError(f"student {name} is there already")
        self.school.students[name] = Student(name, full_name)

    def course(self, name, credits, seats, _title):
        if name in self.school.courses:
            raise CommandError(f"course {name} is there already")
        self.school.courses[name] = Course(name, credits, seats)

    def part(self, course, name, weight, count, most, drop):
        self.check_not_running(course)
        if drop >= count:
            raise CommandError(f"nothing is left of {name}")
        older = course.parts.get(name)
        weights = course.total_weight() + weight - (older.weight if older else 0)
        if weights > FULL_WEIGHT:
            raise CommandError(f"weights of {course.name} come to {weights}")
        course.parts[name] = Part(name, weight, count, most, drop)

    def need(self, course, needed, grade):
        self.check_grade(grade)
        if self.school.needs_course(needed, course):
            raise CommandError(f"{course.name} would need itself")
        course.needs[needed.name] = grade

    def bonus(self, course, percent):
        course.bonus = percent

    def term(self, name):
        for course in self.school.courses_by_name():
            self.check_not_running(course)
        if name in self.school.terms:
            raise CommandError(f"term {name} was there already")
        self.school.terms.append(name)
        for course in self.school.courses_by_name():
            self.move_up(course)

    # People in courses

    def move_up(self, course):
        for name in self.school.move_up(course):
            self.output(f"{name} moves up into {course.name}")

    def enrol(self, student, course):
        weights = course.total_weight()
        if weights != FULL_WEIGHT:
            raise CommandError(f"weights of {course.name} come to {weights}")
        if student.name in course.records:
            raise CommandError(f"{student.name} is in {course.name} already")
        if student.name in course.waiting:
            raise CommandError(f"{student.name} waits for {course.name} already")
        for needed, grade in self.school.unmet_needs(student, course):
            raise CommandError(f"{student.name} needs {needed} with {grade}")
        credits = course.credits + sum(c.credits for c in self.school.courses_of(student))
        if credits > MAX_CREDITS:
            raise CommandError(f"{student.name} would have {credits} credits")
        if course.free_seats() > 0 and not course.waiting:
            course.records[student.name] = Record()
            self.output(f"{student.name} is in {course.name}, {course.free_seats()} seats free")
        else:
            course.waiting.append(student.name)
            place = len(course.waiting)
            self.output(f"{student.name} waits for {course.name} at place {place}")

    def leave(self, student, course):
        if student.name in course.waiting:
            course.waiting.remove(student.name)
            return
        self.find_record(student, course)
        del course.records[student.name]
        self.move_up(course)

    # Marks

    def mark(self, course, part_name, piece, student_name, points):
        self.set_mark(course, self.find_part(course, part_name, piece), piece, student_name, points)

    def marks(self, course, part_name, piece, block):
        part = self.find_part(course, part_name, piece)
        for line_number, fields in block:
            try:
                student_name, points = read_fields((NAME, POINTS), fields)
                self.set_mark(course, part, piece, student_name, points)
            except CommandError as error:
                self.report(error, line_number)

    def set_mark(self, course, part, piece, student_name, points):
        record = self.find_record(self.find("student", student_name), course)
        if points > part.most:
            raise CommandError(f"{format_points(points)} is above {part.most}")
        older = record.set_mark(part, piece, points)
        if older is not None:
            self.output(
                f"{student_name}: {format_points(points)} instead of {format_points(older)}"
            )

    def excuse(self, course, part_name, piece, student_name):
        part = self.find_part(course, part_name, piece)
        self.find_record(self.find("student", student_name), course).excuse(part, piece)

    def missing(self, course):
        found = False
        for part in course.parts.values():
            for piece in range(1, part.count + 1):
                names = [name for name, record in course.members() if record.is_open(part, piece)]
                if names:
                    found = True
                    self.output(f"{part.name} {piece}: {', '.join(names)}")
        if not found:
            self.output("nothing is missing")

    # Totals

    def total_and_grade(self, total):
        return f"{format_total(total)}% {self.school.scale.grade_for(total).name}"

    def standing(self, student, course):
        record = self.find_record(student, course)
        for part in course.parts.values():
            value = record.value(part)
            text = "-" if value is None else format_value(value) + "%"
            marks = len(record.marks_in(part))
            self.output(
                f"{part.name}: {text}, weight {part.weight}, {marks} of {part.count},"
                f" {part.dropped(marks)} dropped"
            )
        total = course.total(record)
        self.output(f"now: {'-' if total is None else self.total_and_grade(total)}")

    def target(self, student, course, wanted):
        record = self.find_record(student, course)
        self.check_grade(wanted)
        open_marks = sum(record.open_count(part) for part in course.parts.values())
        if open_marks == 0:
            raise CommandError("no open marks")
        for percent in range(101):
            total = course.total(record, Fraction(percent, 100))
            if self.school.scale.reaches(self.school.scale.grade_for(total), wanted):
                break
        else:
            at_most = self.total_and_grade(total)
            self.output(f"{student.name} cannot reach {wanted}, at most {at_most}")
            return
        if percent == 0:
            self.output(f"{student.name} has {wanted} in any case")
        else:
            self.output(f"{student.name} needs {percent}% in {open_marks} open marks")

    def sheet(self, course):
        self.check_not_empty(course)
        parts = course.parts.values()
        rows = [["student", *course.parts, "total", "grade"]]
        totals = []
        for name, record in course.members():
            row = [name] + [format_value(record.value(part)) for part in parts]
            total = course.total(record)
            if total is None:
                row += ["-", "-"]
            else:
                totals.append(total)
                row += [format_total(total), self.school.scale.grade_for(total).name]
            rows.append(row)
        for line in format_table(rows):
            self.output(line)
        self.output(f"mean {format_total(mean(totals)) if totals else '-'}")
        if course.waiting:
            self.output(f"waiting: {', '.join(course.waiting)}")

    def close(self, course):
        self.check_not_empty(course)
        for name, result in self.school.close(course):
            text = "no result" if result is None else self.total_and_grade(result.total)
            self.output(f"{name}: {text}")

    # Reports

    def transcript(self, student):
        self.output(f"{student.name}, {student.full_name}")
        best = student.best_results()
        term = None
        for result in student.results:
            if result.term != term:
                term = result.term
                self.output(f"term {term}")
            course = result.course
            note = "" if best[course.name] is result else ", does not count"
            self.output(
                f"  {course.name}, {course.credits} credits:"
                f" {self.total_and_grade(result.total)}{note}"
            )
        current = self.school.courses_of(student)
        if current:
            self.output(f"now in {', '.join(course.name for course in current)}")
        if student.results:
            average, credits = student.standing()
            self.output(f"average {format_decimal(average, 2)}, {credits} credits")
        else:
            self.output("no results")

    def rank(self):
        entries = []
        for student in self.school.students.values():
            if student.results:
                average, credits = student.standing()
                entries.append((-average, -credits, student.name))
        entries.sort()
        place = 0
        previous = None
        for position, (average, credits, name) in enumerate(entries, 1):
            if (average, credits) != previous:
                place = position
                previous = (average, credits)
            self.output(f"{place}. {name} {format_decimal(-average, 2)}, {-credits} credits")
        if not entries:
            self.output("no results")

    def spread(self, course):
        if not course.results:
            raise CommandError(f"no results in {course.name}")
        for grade in self.school.scale.grades:
            count = sum(result.grade.name == grade.name for result in course.results)
            self.output(f"{grade.name}: {count} {'#' * count}".rstrip())

    def courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for course in self.school.courses_by_name():
            results = course.results
            passed = mean_total = "-"
            if results:
                passed = f"{sum(r.grade.passed for r in results) * 100 // len(results)}%"
                mean_total = format_total(mean([result.total for result in results]))
            numbers = [course.credits, course.runs, len(results)]
            rows.append([course.name, *map(str, numbers), passed, mean_total])
        for line in format_table(rows):
            self.output(line)

    def compare(self, first, second):
        pairs = []
        for student in self.school.students.values():
            best = student.best_results()
            if first.name in best and second.name in best:
                pairs.append((best[first.name].total, best[second.name].total))
        if not pairs:
            raise CommandError("nobody has both")
        first_mean, second_mean = (format_total(mean(totals)) for totals in zip(*pairs))
        self.output(
            f"{len(pairs)} students, {first.name} {first_mean}, {second.name} {second_mean}"
        )
        first_better = sum(a > b for a, b in pairs)
        second_better = sum(a < b for a, b in pairs)
        self.output(
            f"better in {first.name}: {first_better}, better in {second.name}: {second_better}"
        )

    def plan(self, student, course):
        for position, names in enumerate(self.school.plan(student, course), 1):
            self.output(f"step {position}: {', '.join(names)}")


def main():
    write = sys.stdout.write
    reader = LineReader(sys.stdin.read())
    Interpreter(reader, lambda text: write(text + "\n")).run()


if __name__ == "__main__":
    main()
