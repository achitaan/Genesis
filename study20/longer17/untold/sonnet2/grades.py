#!/usr/bin/env python3
"""Keep the courses, marks and results of a school.

Layout of this file:
  * the data: courses, parts, students, results,
  * the calculation of totals,
  * reading of fields and printing of values and tables,
  * the school with one method for each command,
  * reading of the input.

All calculations use exact fractions; rounding happens only for output and
for the final total.
"""

import re
import sys
from collections import namedtuple
from fractions import Fraction
from math import floor

MAX_CREDITS = 40
FIRST_TERM = "first"


class CommandError(Exception):
    """An error to be reported for the current command."""


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

Grade = namedtuple("Grade", "name percent points")
Result = namedtuple("Result", "term course total grade points")

DEFAULT_SCALE = [
    Grade(name, percent, Fraction(points))
    for name, percent, points in
    (("A", 90, 4), ("B", 80, 3), ("C", 70, 2), ("D", 60, 1), ("F", 0, 0))
]


class Part:
    def __init__(self, weight, count, most, drop):
        self.weight = weight
        self.count = count
        self.most = most
        self.drop = drop


class Enrolment:
    """What one student has done in a running course."""

    def __init__(self):
        self.marks = {}          # (part, k) -> points
        self.excused = set()     # (part, k)

    def is_open(self, part, k):
        return (part, k) not in self.marks and (part, k) not in self.excused


class Course:
    def __init__(self, name, credits, seats, title):
        self.name = name
        self.credits = credits
        self.seats = seats
        self.title = title
        self.parts = {}          # name -> Part, in order of adding
        self.needs = {}          # course name -> grade name
        self.bonus = 0
        self.students = {}       # student name -> Enrolment
        self.waiting = []
        self.runs = 0

    def weight(self):
        return sum(part.weight for part in self.parts.values())

    def open_pieces(self, enrolment):
        return [(name, k)
                for name, part in self.parts.items()
                for k in range(1, part.count + 1)
                if enrolment.is_open(name, k)]


class Student:
    def __init__(self, name, full_name):
        self.name = name
        self.full_name = full_name
        self.results = []        # in the order in which courses were closed

    def best_results(self):
        """Course name -> best result; the first one among equals."""
        best = {}
        for result in self.results:
            current = best.get(result.course)
            if current is None or result.total > current.total:
                best[result.course] = result
        return best

    def average_and_credits(self, courses):
        """Exact grade average and passed credits; needs some results."""
        best = self.best_results().values()
        weighted = sum(r.points * courses[r.course].credits for r in best)
        attempted = sum(courses[r.course].credits for r in best)
        passed = sum(courses[r.course].credits for r in best if r.points > 0)
        return Fraction(weighted) / attempted, passed


# --------------------------------------------------------------------------
# Calculation
# --------------------------------------------------------------------------

PartScore = namedtuple("PartScore", "value marked dropped")


def round_half_up(value, digits):
    """A non-negative value rounded to `digits` digits after the point."""
    scale = 10 ** digits
    return Fraction(floor(value * scale + Fraction(1, 2)), scale)


def score_part(name, part, enrolment, open_share=None):
    """Value of a part; open pieces count with `open_share` if it is given."""
    shares, marked = [], 0
    for k in range(1, part.count + 1):
        key = (name, k)
        if key in enrolment.marks:
            shares.append(enrolment.marks[key] / part.most)
            marked += 1
        elif key not in enrolment.excused and open_share is not None:
            shares.append(open_share)
    if not shares:
        return PartScore(None, marked, 0)
    dropped = min(part.drop, len(shares) - 1)
    kept = sorted(shares)[dropped:]
    return PartScore(sum(kept, Fraction(0)) / len(kept), marked, dropped)


def total_of(course, enrolment, open_share=None):
    """The rounded total in percent, or None."""
    weighted, weights = Fraction(0), 0
    for name, part in course.parts.items():
        value = score_part(name, part, enrolment, open_share).value
        if value is not None:
            weighted += part.weight * value
            weights += part.weight
    if not weights:
        return None
    total = weighted / weights * 100 + course.bonus
    return min(round_half_up(total, 1), Fraction(100))


# --------------------------------------------------------------------------
# Fields and printing
# --------------------------------------------------------------------------

def decimal(value, digits=1):
    """A non-negative value with a fixed number of digits, half rounded up."""
    scale = 10 ** digits
    whole, rest = divmod(floor(value * scale + Fraction(1, 2)), scale)
    return f"{whole}.{rest:0{digits}d}"


def points_text(value):
    """POINTS as in the input: without the point if the digit is 0."""
    text = decimal(value)
    return text[:-2] if text.endswith(".0") else text


def format_table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        cells += [cell.rjust(width)
                  for cell, width in zip(row[1:], widths[1:])]
        lines.append("  ".join(cells).rstrip())
    return lines


def number_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise ValueError
    return parse


def points_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+(\.[0-9])?", text):
            value = Fraction(text)
            if low <= value <= high:
                return value
        raise ValueError
    return parse


def pattern_field(pattern):
    def parse(text):
        if re.fullmatch(pattern, text):
            return text
        raise ValueError
    return parse


NAME = pattern_field(r"[a-z][a-z0-9]{0,11}")
GRADE = pattern_field(r"[A-Z][+-]?")
WORD = pattern_field(r".+")
PIECE = number_field(1, 20)
POINTS = points_field(0, 1000)

# Fields of each command; a trailing "..." repeats the last one.
MORE = "..."
FORMS = {
    "scale": [],
    "student": [NAME, WORD, MORE],
    "course": [NAME, number_field(1, 30), number_field(1, 500), WORD, MORE],
    "part": [NAME, NAME, number_field(1, 100), number_field(1, 20),
             number_field(1, 1000), number_field(0, 19)],
    "need": [NAME, NAME, GRADE],
    "bonus": [NAME, number_field(0, 20)],
    "term": [NAME],
    "enrol": [NAME, NAME],
    "leave": [NAME, NAME],
    "mark": [NAME, NAME, PIECE, NAME, POINTS],
    "marks": [NAME, NAME, PIECE],
    "excuse": [NAME, NAME, PIECE, NAME],
    "missing": [NAME],
    "standing": [NAME, NAME],
    "target": [NAME, NAME, GRADE],
    "sheet": [NAME],
    "close": [NAME],
    "transcript": [NAME],
    "rank": [],
    "spread": [NAME],
    "courses": [],
    "compare": [NAME, NAME],
    "plan": [NAME, NAME],
}
BLOCK_COMMANDS = {"scale", "marks"}


def parse_fields(form, fields):
    repeats = bool(form) and form[-1] == MORE
    if repeats:
        form = form[:-1]
    if len(fields) < len(form) or (len(fields) > len(form) and not repeats):
        raise CommandError("wrong number of fields")
    parsers = form + form[-1:] * (len(fields) - len(form))
    values = []
    for parser, field in zip(parsers, fields):
        try:
            values.append(parser(field))
        except ValueError:
            raise CommandError(f"bad field {field}") from None
    return values


# --------------------------------------------------------------------------
# The school
# --------------------------------------------------------------------------

class School:
    def __init__(self, out):
        self.out = out
        self.scale = list(DEFAULT_SCALE)
        self.students = {}
        self.courses = {}
        self.terms = [FIRST_TERM]

    # -- look-ups ------------------------------------------------------------

    def student(self, name):
        if name not in self.students:
            raise CommandError(f"no student {name}")
        return self.students[name]

    def course(self, name):
        if name not in self.courses:
            raise CommandError(f"no course {name}")
        return self.courses[name]

    def enrolment(self, student, course):
        if student.name not in course.students:
            raise CommandError(f"{student.name} is not in {course.name}")
        return course.students[student.name]

    def part(self, course, name, k):
        part = course.parts.get(name)
        if part is None:
            raise CommandError(f"{course.name} has no part {name}")
        if k > part.count:
            raise CommandError(f"{course.name} has only {part.count} {name}")
        return part

    def grade_rank(self, name):
        """Position in the scale; 0 is the best grade."""
        for rank, grade in enumerate(self.scale):
            if grade.name == name:
                return rank
        raise CommandError(f"no grade {name}")

    def grade_for(self, total):
        return next(g for g in self.scale if total >= g.percent)

    def reaches(self, student, course_name, grade_name):
        result = student.best_results().get(course_name)
        return (result is not None
                and self.grade_rank(result.grade) <= self.grade_rank(grade_name))

    def total_and_grade(self, total):
        if total is None:
            return "-"
        return f"{decimal(total)}% {self.grade_for(total).name}"

    # -- setting up ----------------------------------------------------------

    def do_scale(self, body):
        """`body` holds (line number, line) pairs of the block."""
        if any(c.needs for c in self.courses.values()) or any(
                s.results for s in self.students.values()):
            raise CommandError("grades are in use")
        scale = []
        for number, line in body:
            try:
                scale.append(self.parse_grade(line.split(), scale))
            except CommandError as error:
                self.out(f"line {number}: {error}")
                return
        if not scale or scale[-1].percent != 0:
            raise CommandError("no grade for 0")
        self.scale = scale

    @staticmethod
    def parse_grade(fields, scale):
        form = [GRADE, number_field(0, 100), points_field(0, Fraction("9.9"))]
        grade = Grade(*parse_fields(form, fields))
        if any(g.name == grade.name for g in scale):
            raise CommandError(f"grade {grade.name} is there twice")
        if scale and grade.percent >= scale[-1].percent:
            raise CommandError(
                f"{grade.percent} is not below {scale[-1].percent}")
        return grade

    def do_student(self, name, *words):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = Student(name, " ".join(words))

    def do_course(self, name, credits, seats, *words):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats, " ".join(words))

    def do_part(self, course_name, part_name, weight, count, most, drop):
        course = self.course(course_name)
        if course.students:
            raise CommandError(f"{course.name} is running")
        if drop >= count:
            raise CommandError(f"nothing is left of {part_name}")
        total = weight + sum(p.weight for name, p in course.parts.items()
                             if name != part_name)
        if total > 100:
            raise CommandError(f"weights of {course.name} come to {total}")
        course.parts[part_name] = Part(weight, count, most, drop)

    def needs_through(self, start, goal):
        """Whether course `start` needs `goal`, directly or through others."""
        stack, seen = [start], set()
        while stack:
            name = stack.pop()
            for needed in self.courses[name].needs:
                if needed == goal:
                    return True
                if needed not in seen:
                    seen.add(needed)
                    stack.append(needed)
        return False

    def do_need(self, course_name, needed_name, grade):
        course = self.course(course_name)
        self.course(needed_name)
        self.grade_rank(grade)
        if (course_name == needed_name
                or self.needs_through(needed_name, course_name)):
            raise CommandError(f"{course_name} would need itself")
        course.needs[needed_name] = grade

    def do_bonus(self, course_name, percent):
        self.course(course_name).bonus = percent

    def do_term(self, term):
        for name in sorted(self.courses):
            if self.courses[name].students:
                raise CommandError(f"{name} is running")
        if term in self.terms:
            raise CommandError(f"term {term} was there already")
        self.terms.append(term)
        for name in sorted(self.courses):
            course = self.courses[name]
            while course.waiting and len(course.students) < course.seats:
                self.move_up(course)

    # -- people in courses ---------------------------------------------------

    def move_up(self, course):
        name = course.waiting.pop(0)
        course.students[name] = Enrolment()
        self.out(f"{name} moves up into {course.name}")

    def do_enrol(self, student_name, course_name):
        student = self.student(student_name)
        course = self.course(course_name)
        if course.weight() != 100:
            raise CommandError(
                f"weights of {course.name} come to {course.weight()}")
        if student.name in course.students:
            raise CommandError(f"{student.name} is in {course.name} already")
        if student.name in course.waiting:
            raise CommandError(
                f"{student.name} waits for {course.name} already")
        for needed, grade in sorted(course.needs.items()):
            if not self.reaches(student, needed, grade):
                raise CommandError(
                    f"{student.name} needs {needed} with {grade}")
        credits = course.credits + sum(
            c.credits for c in self.courses.values()
            if student.name in c.students)
        if credits > MAX_CREDITS:
            raise CommandError(f"{student.name} would have {credits} credits")
        if len(course.students) < course.seats and not course.waiting:
            course.students[student.name] = Enrolment()
            free = course.seats - len(course.students)
            self.out(f"{student.name} is in {course.name}, {free} seats free")
        else:
            course.waiting.append(student.name)
            self.out(f"{student.name} waits for {course.name} "
                     f"at place {len(course.waiting)}")

    def do_leave(self, student_name, course_name):
        self.student(student_name)
        course = self.course(course_name)
        if student_name in course.students:
            del course.students[student_name]
            if course.waiting:
                self.move_up(course)
        elif student_name in course.waiting:
            course.waiting.remove(student_name)
        else:
            raise CommandError(f"{student_name} is not in {course_name}")

    # -- marks -----------------------------------------------------------------

    def give_mark(self, course, part_name, k, student_name, points):
        """The part of `mark` that concerns the student."""
        student = self.student(student_name)
        enrolment = self.enrolment(student, course)
        part = course.parts[part_name]
        if points > part.most:
            raise CommandError(
                f"{points_text(points)} is above {part.most}")
        key = (part_name, k)
        old = enrolment.marks.get(key)
        if old is not None and old != points:
            self.out(f"{student_name}: {points_text(points)} "
                     f"instead of {points_text(old)}")
        enrolment.marks[key] = points
        enrolment.excused.discard(key)

    def do_mark(self, course_name, part_name, k, student_name, points):
        course = self.course(course_name)
        self.part(course, part_name, k)
        self.give_mark(course, part_name, k, student_name, points)

    def do_marks(self, body, course_name, part_name, k):
        course = self.course(course_name)
        self.part(course, part_name, k)
        for number, line in body:
            try:
                name, points = parse_fields([NAME, POINTS], line.split())
                self.give_mark(course, part_name, k, name, points)
            except CommandError as error:
                self.out(f"line {number}: {error}")

    def do_excuse(self, course_name, part_name, k, student_name):
        course = self.course(course_name)
        self.part(course, part_name, k)
        enrolment = self.enrolment(self.student(student_name), course)
        enrolment.marks.pop((part_name, k), None)
        enrolment.excused.add((part_name, k))

    def do_missing(self, course_name):
        course = self.course(course_name)
        found = False
        for part_name, part in course.parts.items():
            for k in range(1, part.count + 1):
                names = sorted(name for name, e in course.students.items()
                               if e.is_open(part_name, k))
                if names:
                    found = True
                    self.out(f"{part_name} {k}: {', '.join(names)}")
        if not found:
            self.out("nothing is missing")

    def do_standing(self, student_name, course_name):
        student = self.student(student_name)
        course = self.course(course_name)
        enrolment = self.enrolment(student, course)
        for name, part in course.parts.items():
            score = score_part(name, part, enrolment)
            value = ("-" if score.value is None
                     else decimal(score.value * 100) + "%")
            self.out(f"{name}: {value}, weight {part.weight}, "
                     f"{score.marked} of {part.count}, {score.dropped} dropped")
        total = total_of(course, enrolment)
        self.out(f"now: {self.total_and_grade(total)}")

    def do_target(self, student_name, course_name, grade_name):
        student = self.student(student_name)
        course = self.course(course_name)
        enrolment = self.enrolment(student, course)
        wanted = self.scale[self.grade_rank(grade_name)].percent
        open_count = len(course.open_pieces(enrolment))
        if not open_count:
            raise CommandError("no open marks")

        def total_with(percent):
            return total_of(course, enrolment, Fraction(percent, 100))

        for percent in range(101):
            if total_with(percent) >= wanted:
                if percent == 0:
                    self.out(f"{student_name} has {grade_name} in any case")
                else:
                    self.out(f"{student_name} needs {percent}% "
                             f"in {open_count} open marks")
                return
        self.out(f"{student_name} cannot reach {grade_name}, "
                 f"at most {self.total_and_grade(total_with(100))}")

    def do_sheet(self, course_name):
        course = self.course(course_name)
        if not course.students:
            raise CommandError(f"nobody is in {course.name}")
        rows = [["student", *course.parts, "total", "grade"]]
        totals = []
        for name, enrolment in sorted(course.students.items()):
            row = [name]
            for part_name, part in course.parts.items():
                value = score_part(part_name, part, enrolment).value
                row.append("-" if value is None else decimal(value * 100))
            total = total_of(course, enrolment)
            if total is None:
                row += ["-", "-"]
            else:
                totals.append(total)
                row += [decimal(total), self.grade_for(total).name]
            rows.append(row)
        for line in format_table(rows):
            self.out(line)
        mean = decimal(sum(totals) / len(totals)) if totals else "-"
        self.out(f"mean {mean}")
        if course.waiting:
            self.out(f"waiting: {', '.join(course.waiting)}")

    def do_close(self, course_name):
        course = self.course(course_name)
        if not course.students:
            raise CommandError(f"nobody is in {course.name}")
        for name, enrolment in sorted(course.students.items()):
            # Open pieces count with the share 0.
            total = total_of(course, enrolment, Fraction(0))
            if total is None:
                self.out(f"{name}: no result")
                continue
            grade = self.grade_for(total)
            self.students[name].results.append(Result(
                self.terms[-1], course.name, total, grade.name, grade.points))
            self.out(f"{name}: {self.total_and_grade(total)}")
        course.students = {}
        course.bonus = 0
        course.runs += 1

    # -- reports ---------------------------------------------------------------

    def average_text(self, student):
        average, credits = student.average_and_credits(self.courses)
        return f"{decimal(average, 2)}, {credits} credits"

    def do_transcript(self, student_name):
        student = self.student(student_name)
        self.out(f"{student.name}, {student.full_name}")
        best = student.best_results()
        for term in self.terms:
            results = [r for r in student.results if r.term == term]
            if results:
                self.out(f"term {term}")
            for r in results:
                suffix = "" if best[r.course] is r else ", does not count"
                self.out(f"  {r.course}, {self.courses[r.course].credits} "
                         f"credits: {decimal(r.total)}% {r.grade}{suffix}")
        current = sorted(name for name, course in self.courses.items()
                         if student.name in course.students)
        if current:
            self.out(f"now in {', '.join(current)}")
        if student.results:
            self.out(f"average {self.average_text(student)}")
        else:
            self.out("no results")

    def do_rank(self):
        standings = []
        for name, student in self.students.items():
            if student.results:
                average, credits = student.average_and_credits(self.courses)
                standings.append(((-average, -credits), name, student))
        standings.sort(key=lambda entry: entry[:2])
        place, previous = 0, None
        for position, (key, name, student) in enumerate(standings, start=1):
            if key != previous:
                place, previous = position, key
            self.out(f"{place}. {name} {self.average_text(student)}")
        if not standings:
            self.out("no results")

    def results_of(self, course_name):
        return [r for s in self.students.values() for r in s.results
                if r.course == course_name]

    def do_spread(self, course_name):
        self.course(course_name)
        results = self.results_of(course_name)
        if not results:
            raise CommandError(f"no results in {course_name}")
        for grade in self.scale:
            count = sum(1 for r in results if r.grade == grade.name)
            marks = " " + "#" * count if count else ""
            self.out(f"{grade.name}: {count}{marks}")

    def do_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for name, course in sorted(self.courses.items()):
            results = self.results_of(name)
            passed, mean = "-", "-"
            if results:
                good = sum(1 for r in results if r.points > 0)
                passed = f"{good * 100 // len(results)}%"
                mean = decimal(sum(r.total for r in results) / len(results))
            rows.append([name, str(course.credits), str(course.runs),
                         str(len(results)), passed, mean])
        for line in format_table(rows):
            self.out(line)

    def do_compare(self, first, second):
        self.course(first)
        self.course(second)
        pairs = []
        for student in self.students.values():
            best = student.best_results()
            if first in best and second in best:
                pairs.append((best[first].total, best[second].total))
        if not pairs:
            raise CommandError("nobody has both")
        means = [decimal(sum(column) / len(pairs)) for column in zip(*pairs)]
        better_first = sum(1 for a, b in pairs if a > b)
        better_second = sum(1 for a, b in pairs if b > a)
        self.out(f"{len(pairs)} students, {first} {means[0]}, "
                 f"{second} {means[1]}")
        self.out(f"better in {first}: {better_first}, "
                 f"better in {second}: {better_second}")

    def do_plan(self, student_name, course_name):
        student = self.student(student_name)
        self.course(course_name)
        planned, stack = {course_name}, [course_name]
        unmet = {}
        while stack:
            name = stack.pop()
            unmet[name] = [
                needed for needed, grade in self.courses[name].needs.items()
                if not self.reaches(student, needed, grade)]
            for needed in unmet[name]:
                if needed not in planned:
                    planned.add(needed)
                    stack.append(needed)
        # A course with something unmet comes after everything it needs that
        # is in the plan. Needs form no cycles, so this comes to an end.
        steps = {}
        pending = [course_name, *planned]
        while pending:
            name = pending[-1]
            before = ([n for n in self.courses[name].needs if n in planned]
                      if unmet[name] else [])
            unknown = [n for n in before if n not in steps]
            if unknown:
                pending.extend(unknown)
            else:
                steps[name] = 1 + max((steps[n] for n in before), default=0)
                pending.pop()
        for step in range(1, max(steps.values()) + 1):
            names = sorted(n for n, s in steps.items() if s == step)
            self.out(f"step {step}: {', '.join(names)}")


# --------------------------------------------------------------------------
# Input
# --------------------------------------------------------------------------

def meaningful_lines(lines):
    """(number, line) for all lines that are not blank or comments."""
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            yield number, line


def read_block(source):
    """The lines up to `end`, and whether `end` was found."""
    body = []
    for number, line in source:
        if line.strip() == "end":
            return body, True
        body.append((number, line))
    return body, False


def run(lines, out):
    school = School(out)
    source = meaningful_lines(lines)
    for number, line in source:
        word, *fields = line.split()
        try:
            if word not in FORMS:
                raise CommandError(f"unknown command {word}")
            body, ended = [], True
            if word in BLOCK_COMMANDS:
                body, ended = read_block(source)
            values = parse_fields(FORMS[word], fields)
            if not ended:
                raise CommandError(f"{word} without end")
            method = getattr(school, "do_" + word)
            if word in BLOCK_COMMANDS:
                method(body, *values)
            else:
                method(*values)
        except CommandError as error:
            out(f"line {number}: {error}")


def main():
    lines = sys.stdin.read().split("\n")
    run([line.rstrip("\r") for line in lines], print)


if __name__ == "__main__":
    main()
