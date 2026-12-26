"""Courses, marks and results of a school.

Reads commands from stdin and prints the answers.  The program has these parts:

  * numbers and tables: rounding and formatting
  * the data: scale, students, courses, parts, marks and results
  * the calculation of totals
  * the commands

All calculations use exact fractions.  Points and rounded percentages have one
digit after the point and are kept as whole numbers of tenths.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from math import floor

MAX_CREDITS = 40
FULL_WEIGHT = 100
HIGHEST_TOTAL = 1000  # in tenths of a percent


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print.

    `line` is the number of the line at fault if it is not that of the command.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------------------
# Numbers and tables


def round_half_up(value):
    return floor(value + Fraction(1, 2))


def format_decimal(value, digits):
    """Format a number that is not negative, rounded, with 1 or more digits."""
    whole, rest = divmod(round_half_up(value * 10**digits), 10**digits)
    return f"{whole}.{rest:0{digits}}"


def format_tenths(tenths):
    return format_decimal(Fraction(tenths, 10), 1)


def format_points(tenths):
    """Format points: without the point if the digit behind it is 0."""
    return str(tenths // 10) if tenths % 10 == 0 else format_tenths(tenths)


def format_share(share):
    """Format a share of 1 as a percentage without the % sign."""
    return format_decimal(share * 100, 1)


def mean(values):
    return Fraction(sum(values), len(values))


def format_mean_total(totals):
    """The mean of totals in tenths of a percent, "-" if there are none."""
    return format_decimal(mean(totals) / 10, 1) if totals else "-"


def format_table(rows):
    """The lines of a table: first column to the left, others to the right."""
    widths = [max(map(len, column)) for column in zip(*rows)]
    return [
        "  ".join(
            cell.ljust(width) if i == 0 else cell.rjust(width)
            for i, (cell, width) in enumerate(zip(row, widths))
        )
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Data


@dataclass(frozen=True)
class Grade:
    name: str
    percent: int
    points: int  # in tenths

    @property
    def is_passed(self):
        return self.points > 0


DEFAULT_SCALE = [
    Grade("A", 90, 40),
    Grade("B", 80, 30),
    Grade("C", 70, 20),
    Grade("D", 60, 10),
    Grade("F", 0, 0),
]


@dataclass(frozen=True)
class Result:
    course: "Course"
    term: str
    total: int  # in tenths of a percent
    grade: Grade


@dataclass(eq=False)
class Student:
    name: str
    full_name: str
    results: list = field(default_factory=list)  # in the order of closing

    def best_results(self):
        """The best result in every course: course -> Result."""
        best = {}
        for result in self.results:
            course = result.course
            if course not in best or result.total > best[course].total:
                best[course] = result
        return best

    def reaches(self, course, grade):
        best = self.best_results().get(course)
        return best is not None and best.total >= grade.percent * 10

    def average_and_credits(self):
        """Exact mean of the grade points and the sum of passed credits."""
        best = self.best_results().values()
        points = sum(r.grade.points * r.course.credits for r in best)
        weight = sum(r.course.credits for r in best)
        passed = sum(r.course.credits for r in best if r.grade.is_passed)
        return Fraction(points, 10 * weight), passed


@dataclass(frozen=True)
class Part:
    name: str
    weight: int
    count: int
    most: int
    drop: int


EXCUSED = "excused"


class Marks:
    """The marks of one student in one course."""

    def __init__(self):
        self.entries = {}  # (part name, piece) -> tenths of points, or EXCUSED

    def points(self, part, piece):
        """The points for a piece, or None if it is open or excused."""
        entry = self.entries.get((part.name, piece))
        return None if entry == EXCUSED else entry

    def is_open(self, part, piece):
        return (part.name, piece) not in self.entries

    def open_count(self, part):
        return sum(self.is_open(part, k) for k in range(1, part.count + 1))

    def shares(self, part, open_share=None):
        """The shares of the pieces that count.

        Open pieces get the open_share, or are left out if it is None.
        """
        shares = []
        for piece in range(1, part.count + 1):
            points = self.points(part, piece)
            if points is not None:
                shares.append(Fraction(points, 10 * part.most))
            elif open_share is not None and self.is_open(part, piece):
                shares.append(open_share)
        return shares


def dropped_count(part, share_count):
    """How many of the shares are dropped; one is always left."""
    return min(part.drop, max(share_count - 1, 0))


def part_value(part, shares):
    """The mean of the shares that are not dropped, None without shares."""
    if not shares:
        return None
    return mean(sorted(shares)[dropped_count(part, len(shares)) :])


@dataclass(eq=False)
class Course:
    name: str
    credits: int
    seats: int
    parts: dict = field(default_factory=dict)  # name -> Part
    needs: dict = field(default_factory=dict)  # Course -> Grade
    bonus: int = 0
    marks: dict = field(default_factory=dict)  # Student -> Marks
    waiting: list = field(default_factory=list)
    results: list = field(default_factory=list)
    runs: int = 0

    @property
    def weight(self):
        return sum(part.weight for part in self.parts.values())

    @property
    def free_seats(self):
        return self.seats - len(self.marks)

    def students(self):
        """The students in the course by name."""
        return by_name(self.marks)

    def total(self, student, open_share=None):
        """The rounded total in tenths of a percent, or None."""
        value_sum = 0
        weight_sum = 0
        for part in self.parts.values():
            value = part_value(part, self.marks[student].shares(part, open_share))
            if value is not None:
                value_sum += part.weight * value
                weight_sum += part.weight
        if weight_sum == 0:
            return None
        percent = Fraction(value_sum) / weight_sum * 100 + self.bonus
        return min(round_half_up(percent * 10), HIGHEST_TOTAL)

    def sorted_needs(self):
        return sorted(self.needs.items(), key=lambda need: need[0].name)

    def depends_on(self, other):
        """Whether this course is the other one or needs it in some way."""
        todo = [self]
        seen = {self}
        while todo:
            course = todo.pop()
            if course is other:
                return True
            new = course.needs.keys() - seen
            seen |= new
            todo.extend(new)
        return False


def by_name(things):
    return sorted(things, key=lambda thing: thing.name)


def join_names(things):
    return ", ".join(thing.name for thing in things)


# ---------------------------------------------------------------------------
# Fields of commands.  A parser returns None for a field that is wrong.


def matching(pattern):
    def parse(text):
        return text if re.fullmatch(pattern, text) else None

    return parse


def number_between(lowest, highest):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and lowest <= int(text) <= highest:
            return int(text)
        return None

    return parse


def points_up_to(highest):
    """Points as tenths; the highest value is given in tenths, too."""

    def parse(text):
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]))?", text)
        if not match:
            return None
        tenths = int(match[1]) * 10 + int(match[2] or 0)
        return tenths if tenths <= highest else None

    return parse


NAME = matching(r"[a-z][a-z0-9]{0,11}")
GRADE = matching(r"[A-Z][+-]?")
WORD = matching(r".+")
PIECE = number_between(1, 20)
POINTS = points_up_to(10000)


class Form:
    """The fields of a line.  With `words`, one or more words follow them."""

    def __init__(self, *parsers, words=False):
        self.parsers = parsers
        self.words = words

    def parse(self, fields):
        extra = len(fields) - len(self.parsers)
        if extra < 1 if self.words else extra != 0:
            raise CommandError("wrong number of fields")
        values = []
        for text, parse in zip(fields, self.parsers):
            value = parse(text)
            if value is None:
                raise CommandError(f"bad field {text}")
            values.append(value)
        if self.words:
            values.append(" ".join(fields[len(self.parsers) :]))
        return values


SCALE_LINE = Form(GRADE, number_between(0, 100), points_up_to(99))
MARKS_LINE = Form(NAME, POINTS)


class LineReader:
    """The lines of the input that count, each with its number, in fields."""

    def __init__(self, text):
        self.lines = [
            (number, line.split())
            for number, line in enumerate(text.split("\n"), start=1)
            if line.strip() and not line.strip().startswith("#")
        ]
        self.position = 0

    def __iter__(self):
        while self.position < len(self.lines):
            self.position += 1
            yield self.lines[self.position - 1]

    def take_block(self):
        """Take all lines up to the next end; None if there is no end."""
        block = []
        for number, fields in self:
            if fields == ["end"]:
                return block
            block.append((number, fields))
        return None


def parse_scale(block):
    grades = []
    for number, fields in block:
        try:
            name, percent, points = SCALE_LINE.parse(fields)
            if any(grade.name == name for grade in grades):
                raise CommandError(f"grade {name} is there twice")
            if grades and percent >= grades[-1].percent:
                raise CommandError(f"{percent} is not below {grades[-1].percent}")
        except CommandError as error:
            raise CommandError(str(error), number) from None
        grades.append(Grade(name, percent, points))
    if not grades or grades[-1].percent != 0:
        raise CommandError("no grade for 0")
    return grades


# ---------------------------------------------------------------------------
# Commands


class School:
    """The state of the program; every cmd_ method carries out one command."""

    def __init__(self, reader, output):
        self.reader = reader
        self.output = output
        self.scale = DEFAULT_SCALE
        self.students = {}
        self.courses = {}
        self.terms = ["first"]
        self.commands = {
            "student": (self.cmd_student, Form(NAME, words=True)),
            "course": (
                self.cmd_course,
                Form(NAME, number_between(1, 30), number_between(1, 500), words=True),
            ),
            "part": (
                self.cmd_part,
                Form(
                    NAME,
                    NAME,
                    number_between(1, 100),
                    number_between(1, 20),
                    number_between(1, 1000),
                    number_between(0, 19),
                ),
            ),
            "need": (self.cmd_need, Form(NAME, NAME, GRADE)),
            "bonus": (self.cmd_bonus, Form(NAME, number_between(0, 20))),
            "term": (self.cmd_term, Form(NAME)),
            "enrol": (self.cmd_enrol, Form(NAME, NAME)),
            "leave": (self.cmd_leave, Form(NAME, NAME)),
            "mark": (self.cmd_mark, Form(NAME, NAME, PIECE, NAME, POINTS)),
            "excuse": (self.cmd_excuse, Form(NAME, NAME, PIECE, NAME)),
            "missing": (self.cmd_missing, Form(NAME)),
            "standing": (self.cmd_standing, Form(NAME, NAME)),
            "target": (self.cmd_target, Form(NAME, NAME, GRADE)),
            "sheet": (self.cmd_sheet, Form(NAME)),
            "close": (self.cmd_close, Form(NAME)),
            "transcript": (self.cmd_transcript, Form(NAME)),
            "rank": (self.cmd_rank, Form()),
            "spread": (self.cmd_spread, Form(NAME)),
            "courses": (self.cmd_courses, Form()),
            "compare": (self.cmd_compare, Form(NAME, NAME)),
            "plan": (self.cmd_plan, Form(NAME, NAME)),
        }
        # Commands that begin a block get its lines as their first argument.
        self.block_commands = {
            "scale": (self.cmd_scale, Form()),
            "marks": (self.cmd_marks, Form(NAME, NAME, PIECE)),
        }

    def execute(self, word, fields):
        if word in self.commands:
            handler, form = self.commands[word]
            handler(*form.parse(fields))
        elif word in self.block_commands:
            handler, form = self.block_commands[word]
            block = self.reader.take_block()
            values = form.parse(fields)
            if block is None:
                raise CommandError(f"{word} without end")
            handler(block, *values)
        else:
            raise CommandError(f"unknown command {word}")

    # Helpers

    def student(self, name):
        if name not in self.students:
            raise CommandError(f"no student {name}")
        return self.students[name]

    def course(self, name):
        if name not in self.courses:
            raise CommandError(f"no course {name}")
        return self.courses[name]

    def grade(self, name):
        for grade in self.scale:
            if grade.name == name:
                return grade
        raise CommandError(f"no grade {name}")

    def grade_of(self, total):
        return next(grade for grade in self.scale if total >= grade.percent * 10)

    def format_total(self, total):
        return f"{format_tenths(total)}% {self.grade_of(total).name}"

    @staticmethod
    def piece_of(course, part_name, piece):
        """The part of a course, if it has this piece."""
        if part_name not in course.parts:
            raise CommandError(f"{course.name} has no part {part_name}")
        part = course.parts[part_name]
        if piece > part.count:
            raise CommandError(f"{course.name} has only {part.count} {part_name}")
        return part

    @staticmethod
    def require_member(student, course):
        if student not in course.marks:
            raise CommandError(f"{student.name} is not in {course.name}")

    @staticmethod
    def require_students(course):
        if not course.marks:
            raise CommandError(f"nobody is in {course.name}")

    def courses_of(self, student):
        """The courses that a student is in, by name."""
        return by_name(c for c in self.courses.values() if student in c.marks)

    def move_up(self, course):
        student = course.waiting.pop(0)
        course.marks[student] = Marks()
        self.output.append(f"{student.name} moves up into {course.name}")

    # Setting up

    def cmd_scale(self, block):
        if any(c.needs or c.results for c in self.courses.values()):
            raise CommandError("grades are in use")
        self.scale = parse_scale(block)

    def cmd_student(self, name, full_name):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = Student(name, full_name)

    def cmd_course(self, name, course_credits, seats, title):
        # The title is only checked to be there; no command prints it.
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, course_credits, seats)

    def cmd_part(self, course_name, name, weight, count, most, drop):
        course = self.course(course_name)
        if course.marks:
            raise CommandError(f"{course_name} is running")
        if drop >= count:
            raise CommandError(f"nothing is left of {name}")
        old = course.parts.get(name)
        total_weight = course.weight - (old.weight if old else 0) + weight
        if total_weight > FULL_WEIGHT:
            raise CommandError(f"weights of {course_name} come to {total_weight}")
        course.parts[name] = Part(name, weight, count, most, drop)

    def cmd_need(self, course_name, needed_name, grade_name):
        course = self.course(course_name)
        needed = self.course(needed_name)
        grade = self.grade(grade_name)
        if needed.depends_on(course):
            raise CommandError(f"{course_name} would need itself")
        course.needs[needed] = grade

    def cmd_bonus(self, course_name, percent):
        self.course(course_name).bonus = percent

    def cmd_term(self, name):
        courses = by_name(self.courses.values())
        for course in courses:
            if course.marks:
                raise CommandError(f"{course.name} is running")
        if name in self.terms:
            raise CommandError(f"term {name} was there already")
        self.terms.append(name)
        for course in courses:
            while course.waiting and course.free_seats > 0:
                self.move_up(course)

    # People in courses

    def cmd_enrol(self, student_name, course_name):
        student = self.student(student_name)
        course = self.course(course_name)
        if course.weight != FULL_WEIGHT:
            raise CommandError(f"weights of {course_name} come to {course.weight}")
        if student in course.marks:
            raise CommandError(f"{student_name} is in {course_name} already")
        if student in course.waiting:
            raise CommandError(f"{student_name} waits for {course_name} already")
        for needed, grade in course.sorted_needs():
            if not student.reaches(needed, grade):
                raise CommandError(
                    f"{student_name} needs {needed.name} with {grade.name}"
                )
        total = course.credits + sum(c.credits for c in self.courses_of(student))
        if total > MAX_CREDITS:
            raise CommandError(f"{student_name} would have {total} credits")
        if course.free_seats > 0 and not course.waiting:
            course.marks[student] = Marks()
            self.output.append(
                f"{student_name} is in {course_name}, {course.free_seats} seats free"
            )
        else:
            course.waiting.append(student)
            self.output.append(
                f"{student_name} waits for {course_name} "
                f"at place {len(course.waiting)}"
            )

    def cmd_leave(self, student_name, course_name):
        student = self.student(student_name)
        course = self.course(course_name)
        if student in course.waiting:
            course.waiting.remove(student)
            return
        self.require_member(student, course)
        del course.marks[student]
        if course.waiting:
            self.move_up(course)

    # Marks

    def set_mark(self, course, part, piece, student_name, points):
        student = self.student(student_name)
        self.require_member(student, course)
        if points > part.most * 10:
            raise CommandError(f"{format_points(points)} is above {part.most}")
        marks = course.marks[student]
        old = marks.points(part, piece)
        marks.entries[part.name, piece] = points
        if old is not None and old != points:
            self.output.append(
                f"{student_name}: {format_points(points)} "
                f"instead of {format_points(old)}"
            )

    def cmd_mark(self, course_name, part_name, piece, student_name, points):
        course = self.course(course_name)
        part = self.piece_of(course, part_name, piece)
        self.set_mark(course, part, piece, student_name, points)

    def cmd_marks(self, block, course_name, part_name, piece):
        course = self.course(course_name)
        part = self.piece_of(course, part_name, piece)
        for number, fields in block:
            try:
                self.set_mark(course, part, piece, *MARKS_LINE.parse(fields))
            except CommandError as error:
                self.output.append(f"line {number}: {error}")

    def cmd_excuse(self, course_name, part_name, piece, student_name):
        course = self.course(course_name)
        part = self.piece_of(course, part_name, piece)
        student = self.student(student_name)
        self.require_member(student, course)
        course.marks[student].entries[part.name, piece] = EXCUSED

    def cmd_missing(self, course_name):
        course = self.course(course_name)
        students = course.students()
        found = False
        for part in course.parts.values():
            for piece in range(1, part.count + 1):
                missing = [s for s in students if course.marks[s].is_open(part, piece)]
                if missing:
                    found = True
                    self.output.append(f"{part.name} {piece}: {join_names(missing)}")
        if not found:
            self.output.append("nothing is missing")

    # Totals

    def cmd_standing(self, student_name, course_name):
        student = self.student(student_name)
        course = self.course(course_name)
        self.require_member(student, course)
        for part in course.parts.values():
            shares = course.marks[student].shares(part)
            value = f"{format_share(part_value(part, shares))}%" if shares else "-"
            self.output.append(
                f"{part.name}: {value}, weight {part.weight}, "
                f"{len(shares)} of {part.count}, "
                f"{dropped_count(part, len(shares))} dropped"
            )
        total = course.total(student)
        self.output.append(f"now: {'-' if total is None else self.format_total(total)}")

    def cmd_target(self, student_name, course_name, grade_name):
        student = self.student(student_name)
        course = self.course(course_name)
        self.require_member(student, course)
        grade = self.grade(grade_name)
        marks = course.marks[student]
        open_count = sum(marks.open_count(part) for part in course.parts.values())
        if open_count == 0:
            raise CommandError("no open marks")
        for percent in range(101):
            total = course.total(student, Fraction(percent, 100))
            if total >= grade.percent * 10:
                break
        else:
            self.output.append(
                f"{student_name} cannot reach {grade_name}, "
                f"at most {self.format_total(total)}"
            )
            return
        if percent == 0:
            self.output.append(f"{student_name} has {grade_name} in any case")
        else:
            self.output.append(
                f"{student_name} needs {percent}% in {open_count} open marks"
            )

    def cmd_sheet(self, course_name):
        course = self.course(course_name)
        self.require_students(course)
        rows = [["student", *course.parts, "total", "grade"]]
        totals = []
        for student in course.students():
            row = [student.name]
            for part in course.parts.values():
                value = part_value(part, course.marks[student].shares(part))
                row.append("-" if value is None else format_share(value))
            total = course.total(student)
            if total is None:
                row += ["-", "-"]
            else:
                totals.append(total)
                row += [format_tenths(total), self.grade_of(total).name]
            rows.append(row)
        self.output.extend(format_table(rows))
        self.output.append(f"mean {format_mean_total(totals)}")
        if course.waiting:
            self.output.append(f"waiting: {join_names(course.waiting)}")

    def cmd_close(self, course_name):
        course = self.course(course_name)
        self.require_students(course)
        for student in course.students():
            total = course.total(student, open_share=Fraction(0))
            if total is None:
                self.output.append(f"{student.name}: no result")
                continue
            result = Result(course, self.terms[-1], total, self.grade_of(total))
            student.results.append(result)
            course.results.append(result)
            self.output.append(f"{student.name}: {self.format_total(total)}")
        course.runs += 1
        course.marks = {}
        course.bonus = 0

    # Reports

    def cmd_transcript(self, student_name):
        student = self.student(student_name)
        self.output.append(f"{student_name}, {student.full_name}")
        best = student.best_results()
        term = None
        for result in student.results:  # the terms are in order here
            if result.term != term:
                term = result.term
                self.output.append(f"term {term}")
            course = result.course
            note = "" if best[course] is result else ", does not count"
            self.output.append(
                f"  {course.name}, {course.credits} credits: "
                f"{format_tenths(result.total)}% {result.grade.name}{note}"
            )
        courses = self.courses_of(student)
        if courses:
            self.output.append(f"now in {join_names(courses)}")
        if student.results:
            average, passed = student.average_and_credits()
            self.output.append(
                f"average {format_decimal(average, 2)}, {passed} credits"
            )
        else:
            self.output.append("no results")

    def cmd_rank(self):
        ranking = sorted(
            (tuple(-x for x in student.average_and_credits()), student.name)
            for student in self.students.values()
            if student.results
        )
        if not ranking:
            self.output.append("no results")
        place = 0
        previous = None
        for position, (key, name) in enumerate(ranking, start=1):
            if key != previous:
                place = position
                previous = key
            average, passed = (-x for x in key)
            self.output.append(
                f"{place}. {name} {format_decimal(average, 2)}, {passed} credits"
            )

    def cmd_spread(self, course_name):
        course = self.course(course_name)
        if not course.results:
            raise CommandError(f"no results in {course_name}")
        counts = Counter(result.grade.name for result in course.results)
        for grade in self.scale:
            count = counts[grade.name]
            bar = " " + "#" * count if count else ""
            self.output.append(f"{grade.name}: {count}{bar}")

    def cmd_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for course in by_name(self.courses.values()):
            results = course.results
            passed = "-"
            if results:
                passed_count = sum(result.grade.is_passed for result in results)
                passed = f"{100 * passed_count // len(results)}%"
            rows.append(
                [
                    course.name,
                    str(course.credits),
                    str(course.runs),
                    str(len(results)),
                    passed,
                    format_mean_total([result.total for result in results]),
                ]
            )
        self.output.extend(format_table(rows))

    def cmd_compare(self, first_name, second_name):
        first = self.course(first_name)
        second = self.course(second_name)
        pairs = []  # the best totals of all who have results in both
        for student in self.students.values():
            best = student.best_results()
            if first in best and second in best:
                pairs.append((best[first].total, best[second].total))
        if not pairs:
            raise CommandError("nobody has both")
        first_mean, second_mean = map(format_mean_total, zip(*pairs))
        self.output.append(
            f"{len(pairs)} students, {first_name} {first_mean}, "
            f"{second_name} {second_mean}"
        )
        self.output.append(
            f"better in {first_name}: {sum(a > b for a, b in pairs)}, "
            f"better in {second_name}: {sum(b > a for a, b in pairs)}"
        )

    def cmd_plan(self, student_name, course_name):
        student = self.student(student_name)
        steps = plan_steps(student, self.course(course_name))
        for step in range(1, max(steps.values()) + 1):
            courses = by_name(c for c, its_step in steps.items() if its_step == step)
            self.output.append(f"step {step}: {join_names(courses)}")


def plan_steps(student, goal):
    """The steps in which a student can take the courses up to the goal."""
    missing = {}  # course of the plan -> needed courses that are not reached
    todo = [goal]
    while todo:
        course = todo.pop()
        if course not in missing:
            missing[course] = [
                needed
                for needed, grade in course.needs.items()
                if not student.reaches(needed, grade)
            ]
            todo.extend(missing[course])

    steps = {}

    def step_of(course):
        if course not in steps:
            if missing[course]:
                # Needs that are reached matter, too, if they are in the plan.
                before = [needed for needed in course.needs if needed in missing]
                steps[course] = 1 + max(map(step_of, before))
            else:
                steps[course] = 1
        return steps[course]

    step_of(goal)
    return steps


def run(text):
    """Carry out all commands of the input and return the lines of the output."""
    output = []
    reader = LineReader(text)
    school = School(reader, output)
    for number, (word, *fields) in reader:
        try:
            school.execute(word, fields)
        except CommandError as error:
            output.append(f"line {error.line or number}: {error}")
    return output


def main():
    sys.setrecursionlimit(20000)  # chains of needed courses can be long
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
