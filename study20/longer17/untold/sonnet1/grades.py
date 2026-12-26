#!/usr/bin/env python3
"""Courses, marks and results of a school.

Layout of this file:
    formatting       exact rounding and tables
    model            scale, students, courses, results
    calculation      how a total is made from marks
    commands         field checking and one method per input command
"""

import re
import sys
from collections import deque
from dataclasses import dataclass, field
from fractions import Fraction

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}")
GRADE_RE = re.compile(r"[A-Z][+-]?")
POINTS_RE = re.compile(r"([0-9]+)(?:\.([0-9]))?")
MAX_CREDITS = 40


class CommandError(Exception):
    """An error that is reported for one input line."""


# ------------------------------------------------------------------ formatting

def round_half_up(value, digits):
    scale = 10 ** digits
    doubled = 2 * value * scale + 1
    return Fraction(doubled.numerator // (doubled.denominator * 2), scale)


def decimal(value, digits=1):
    """A non-negative value with a fixed number of digits after the point."""
    scale = 10 ** digits
    units = int(round_half_up(value, digits) * scale)
    return f"{units // scale}.{units % scale:0{digits}d}"


def percent(value):
    return "-" if value is None else decimal(value) + "%"


def points_text(points):
    text = decimal(points)
    return text[:-2] if text.endswith(".0") else text


def mean(values):
    return sum(values, Fraction(0)) / len(values)


def table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join([row[0].ljust(widths[0])] +
                      [c.rjust(w) for c, w in zip(row[1:], widths[1:])])
            for row in rows]


# ----------------------------------------------------------------------- model

@dataclass
class Grade:
    name: str
    percent: int
    points: Fraction


class Scale:
    def __init__(self, grades):
        self.grades = grades         # from best to worst
        self.ranks = {g.name: i for i, g in enumerate(grades)}

    def __contains__(self, name):
        return name in self.ranks

    def grade_of(self, total):
        return next(g for g in self.grades if total >= g.percent)

    def at_least(self, name, wanted):
        return self.ranks[name] <= self.ranks[wanted]


DEFAULT_SCALE = [Grade(n, p, Fraction(v)) for n, p, v in
                 [("A", 90, 4), ("B", 80, 3), ("C", 70, 2), ("D", 60, 1),
                  ("F", 0, 0)]]


@dataclass
class Result:
    course: str
    total: Fraction
    grade: str
    points: Fraction
    term: int


@dataclass
class Student:
    name: str
    full_name: str
    results: list = field(default_factory=list)      # in order of closing

    def best_results(self):
        """The best result in each course."""
        best = {}
        for result in self.results:
            old = best.get(result.course)
            if old is None or result.total > old.total:
                best[result.course] = result
        return best


@dataclass
class Part:
    weight: int
    count: int
    most: int
    drop: int


@dataclass
class Enrolment:
    """Marks of one student in a running course, keyed by (part, piece)."""
    marks: dict = field(default_factory=dict)
    excused: set = field(default_factory=set)


@dataclass
class Course:
    name: str
    credits: int
    seats: int
    title: str
    parts: dict = field(default_factory=dict)        # name -> Part, in order
    needs: dict = field(default_factory=dict)        # course name -> grade
    bonus: int = 0
    runs: int = 0
    students: dict = field(default_factory=dict)     # name -> Enrolment
    waiting: deque = field(default_factory=deque)

    def weights(self):
        return sum(p.weight for p in self.parts.values())

    def seats_free(self):
        return self.seats - len(self.students)

    def pieces(self):
        for part_name, part in self.parts.items():
            for k in range(1, part.count + 1):
                yield part_name, k

    def open_pieces(self, student):
        record = self.students[student]
        return [p for p in self.pieces()
                if p not in record.marks and p not in record.excused]


# ----------------------------------------------------------------- calculation

def part_value(course, record, part_name, open_share):
    """Value of a part as (share or None, number dropped).

    `open_share` is the share of open pieces, or None to leave them out.
    """
    part = course.parts[part_name]
    shares = []
    for k in range(1, part.count + 1):
        piece = part_name, k
        if piece in record.excused:
            continue
        if piece in record.marks:
            shares.append(record.marks[piece] / part.most)
        elif open_share is not None:
            shares.append(open_share)
    if not shares:
        return None, 0
    dropped = min(part.drop, len(shares) - 1)
    return mean(sorted(shares)[dropped:]), dropped


def total_of(course, student, open_share=None):
    """The rounded total in percent, or None."""
    record = course.students[student]
    weighted, weights = Fraction(0), 0
    for name, part in course.parts.items():
        value, _ = part_value(course, record, name, open_share)
        if value is not None:
            weighted += part.weight * value
            weights += part.weight
    if not weights:
        return None
    total = 100 * weighted / weights + course.bonus
    return min(round_half_up(total, 1), Fraction(100))


# -------------------------------------------------------------------- commands

def bad(word):
    return CommandError(f"bad field {word}")


def number(low, high):
    def parse(word):
        if word.isdigit() and low <= int(word) <= high:
            return int(word)
        raise bad(word)
    return parse


def points(high):
    def parse(word):
        match = POINTS_RE.fullmatch(word)
        if match:
            value = int(match[1]) + Fraction(int(match[2] or 0), 10)
            if value <= high:
                return value
        raise bad(word)
    return parse


def matching(regex):
    def parse(word):
        if regex.fullmatch(word):
            return word
        raise bad(word)
    return parse


NAME = matching(NAME_RE)
STUDENT = matching(NAME_RE)
COURSE = matching(NAME_RE)
GRADE = matching(GRADE_RE)
WORD = str
PIECE = number(1, 20)
MARK = points(1000)

# command -> parsers of its fields; "..." repeats the one before
FORMS = {
    "scale": (),
    "student": (STUDENT, WORD, ...),
    "course": (COURSE, number(1, 30), number(1, 500), WORD, ...),
    "part": (COURSE, NAME, number(1, 100), number(1, 20), number(1, 1000),
             number(0, 19)),
    "need": (COURSE, COURSE, GRADE),
    "bonus": (COURSE, number(0, 20)),
    "term": (NAME,),
    "enrol": (STUDENT, COURSE),
    "leave": (STUDENT, COURSE),
    "mark": (COURSE, NAME, PIECE, STUDENT, MARK),
    "marks": (COURSE, NAME, PIECE),
    "excuse": (COURSE, NAME, PIECE, STUDENT),
    "missing": (COURSE,),
    "standing": (STUDENT, COURSE),
    "target": (STUDENT, COURSE, GRADE),
    "sheet": (COURSE,),
    "close": (COURSE,),
    "transcript": (STUDENT,),
    "rank": (),
    "spread": (COURSE,),
    "courses": (),
    "compare": (COURSE, COURSE),
    "plan": (STUDENT, COURSE),
}
BLOCKS = {"scale", "marks"}


def parse_fields(form, words):
    repeating = bool(form) and form[-1] is ...
    if repeating:
        form = form[:-1]
        if len(words) < len(form):
            raise CommandError("wrong number of fields")
        form = form + (form[-1],) * (len(words) - len(form))
    if len(words) != len(form):
        raise CommandError("wrong number of fields")
    return [parse(word) for parse, word in zip(form, words)]


class School:
    def __init__(self, lines, out):
        # The relevant lines as (number, words).
        self.lines = []
        for line_number, line in enumerate(lines, 1):
            words = line.split()
            if words and not words[0].startswith("#"):
                self.lines.append((line_number, words))
        self.position = 0
        self.out = out
        self.scale = Scale(DEFAULT_SCALE)
        self.students = {}
        self.courses = {}
        self.terms = ["first"]

    def say(self, text):
        self.out.append(text)

    def error(self, line_number, error):
        self.say(f"line {line_number}: {error}")

    def run(self):
        while self.position < len(self.lines):
            line_number, words = self.lines[self.position]
            self.position += 1
            try:
                self.execute(words[0], words[1:])
            except CommandError as error:
                self.error(line_number, error)

    def read_block(self):
        """The lines up to `end` and whether there is one."""
        body = []
        while self.position < len(self.lines):
            entry = self.lines[self.position]
            self.position += 1
            if entry[1] == ["end"]:
                return body, True
            body.append(entry)
        return body, False

    def execute(self, command, words):
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        body = None
        if command in BLOCKS:
            body, ended = self.read_block()
        args = parse_fields(FORMS[command], words)
        if body is not None:
            if not ended:
                raise CommandError(f"{command} without end")
            args.append(body)
        self.check_existence(command, args)
        getattr(self, "do_" + command)(*args)

    def check_existence(self, command, args):
        """Report unknown students and courses, from left to right.

        Commands that name a part check the course, the part and then the
        student themselves, in `piece`.
        """
        if command in ("mark", "marks", "excuse"):
            return
        for i, (parser, value) in enumerate(zip(FORMS[command], args)):
            if i == 0 and command in ("student", "course"):
                continue
            if parser is STUDENT:
                self.student(value)
            elif parser is COURSE:
                self.course(value)

    def student(self, name):
        if name not in self.students:
            raise CommandError(f"no student {name}")
        return self.students[name]

    def course(self, name):
        if name not in self.courses:
            raise CommandError(f"no course {name}")
        return self.courses[name]

    def member(self, student, course_name):
        course = self.courses[course_name]
        if student not in course.students:
            raise CommandError(f"{student} is not in {course_name}")
        return course

    def piece(self, course_name, part_name, k):
        course = self.course(course_name)
        if part_name not in course.parts:
            raise CommandError(f"{course_name} has no part {part_name}")
        count = course.parts[part_name].count
        if k > count:
            raise CommandError(
                f"{course_name} has only {count} {part_name}")
        return course

    # -- setting up

    def do_scale(self, body):
        if any(c.needs for c in self.courses.values()) or any(
                s.results for s in self.students.values()):
            raise CommandError("grades are in use")
        grades = []
        for line_number, words in body:
            try:
                grades.append(self.scale_line(words, grades))
            except CommandError as error:
                self.error(line_number, error)
                return
        if not grades or grades[-1].percent != 0:
            raise CommandError("no grade for 0")
        self.scale = Scale(grades)

    def scale_line(self, words, grades):
        name, needed, value = parse_fields(
            (GRADE, number(0, 100), points(Fraction(99, 10))), words)
        if any(g.name == name for g in grades):
            raise CommandError(f"grade {name} is there twice")
        if grades and needed >= grades[-1].percent:
            raise CommandError(
                f"{needed} is not below {grades[-1].percent}")
        return Grade(name, needed, value)

    def do_student(self, name, *full_name):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = Student(name, " ".join(full_name))

    def do_course(self, name, credits, seats, *title):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats, " ".join(title))

    def do_part(self, course_name, part_name, weight, count, most, drop):
        course = self.courses[course_name]
        if course.students:
            raise CommandError(f"{course_name} is running")
        if drop >= count:
            raise CommandError(f"nothing is left of {part_name}")
        old = course.parts.get(part_name)
        total = course.weights() - (old.weight if old else 0) + weight
        if total > 100:
            raise CommandError(f"weights of {course_name} come to {total}")
        course.parts[part_name] = Part(weight, count, most, drop)

    def do_need(self, course_name, needed, grade):
        if grade not in self.scale:
            raise CommandError(f"no grade {grade}")
        if course_name in self.needed_closure(needed):
            raise CommandError(f"{course_name} would need itself")
        self.courses[course_name].needs[needed] = grade

    def needed_closure(self, start):
        """The course and all that it needs, directly or through others."""
        seen = {start}
        stack = [start]
        while stack:
            for name in self.courses[stack.pop()].needs:
                if name not in seen:
                    seen.add(name)
                    stack.append(name)
        return seen

    def do_bonus(self, course_name, percentage):
        self.courses[course_name].bonus = percentage

    def do_term(self, term):
        for name in sorted(self.courses):
            if self.courses[name].students:
                raise CommandError(f"{name} is running")
        if term in self.terms:
            raise CommandError(f"term {term} was there already")
        self.terms.append(term)
        for name in sorted(self.courses):
            course = self.courses[name]
            while course.waiting and course.seats_free() > 0:
                self.move_up(course)

    # -- people in courses

    def move_up(self, course):
        student = course.waiting.popleft()
        course.students[student] = Enrolment()
        self.say(f"{student} moves up into {course.name}")

    def do_enrol(self, student_name, course_name):
        course = self.courses[course_name]
        if course.weights() != 100:
            raise CommandError(
                f"weights of {course_name} come to {course.weights()}")
        if student_name in course.students:
            raise CommandError(f"{student_name} is in {course_name} already")
        if student_name in course.waiting:
            raise CommandError(
                f"{student_name} waits for {course_name} already")
        best = self.students[student_name].best_results()
        for needed in sorted(course.needs):
            grade = course.needs[needed]
            if not self.reaches(best, needed, grade):
                raise CommandError(
                    f"{student_name} needs {needed} with {grade}")
        credits = course.credits + sum(
            c.credits for c in self.courses.values()
            if student_name in c.students)
        if credits > MAX_CREDITS:
            raise CommandError(
                f"{student_name} would have {credits} credits")
        if course.seats_free() > 0 and not course.waiting:
            course.students[student_name] = Enrolment()
            self.say(f"{student_name} is in {course_name}, "
                     f"{course.seats_free()} seats free")
        else:
            course.waiting.append(student_name)
            self.say(f"{student_name} waits for {course_name} "
                     f"at place {len(course.waiting)}")

    def reaches(self, best, course_name, grade):
        return (course_name in best
                and self.scale.at_least(best[course_name].grade, grade))

    def do_leave(self, student_name, course_name):
        course = self.courses[course_name]
        if student_name in course.students:
            del course.students[student_name]
            if course.waiting:
                self.move_up(course)
        elif student_name in course.waiting:
            course.waiting.remove(student_name)
        else:
            raise CommandError(f"{student_name} is not in {course_name}")

    # -- marks

    def do_mark(self, course_name, part_name, k, student_name, value):
        self.piece(course_name, part_name, k)
        self.give_mark(course_name, part_name, k, student_name, value)

    def give_mark(self, course_name, part_name, k, student_name, value):
        self.student(student_name)
        course = self.member(student_name, course_name)
        most = course.parts[part_name].most
        if value > most:
            raise CommandError(f"{points_text(value)} is above {most}")
        record = course.students[student_name]
        piece = part_name, k
        old = record.marks.get(piece)
        record.marks[piece] = value
        record.excused.discard(piece)
        if old is not None and old != value:
            self.say(f"{student_name}: {points_text(value)} "
                     f"instead of {points_text(old)}")

    def do_marks(self, course_name, part_name, k, body):
        self.piece(course_name, part_name, k)
        for line_number, words in body:
            try:
                student_name, value = parse_fields((STUDENT, MARK), words)
                self.give_mark(
                    course_name, part_name, k, student_name, value)
            except CommandError as error:
                self.error(line_number, error)

    def do_excuse(self, course_name, part_name, k, student_name):
        self.piece(course_name, part_name, k)
        self.student(student_name)
        record = self.member(student_name, course_name).students[student_name]
        record.marks.pop((part_name, k), None)
        record.excused.add((part_name, k))

    def do_missing(self, course_name):
        course = self.courses[course_name]
        missing = {}
        for student in sorted(course.students):
            for piece in course.open_pieces(student):
                missing.setdefault(piece, []).append(student)
        for part_name, k in course.pieces():
            if (part_name, k) in missing:
                names = ", ".join(missing[part_name, k])
                self.say(f"{part_name} {k}: {names}")
        if not missing:
            self.say("nothing is missing")

    # -- totals

    def do_standing(self, student_name, course_name):
        course = self.member(student_name, course_name)
        record = course.students[student_name]
        for name, part in course.parts.items():
            value, dropped = part_value(course, record, name, None)
            marked = sum(1 for p, _ in record.marks if p == name)
            shown = percent(None if value is None else 100 * value)
            self.say(f"{name}: {shown}, weight {part.weight}, "
                     f"{marked} of {part.count}, {dropped} dropped")
        total = total_of(course, student_name)
        if total is None:
            self.say("now: -")
        else:
            grade = self.scale.grade_of(total).name
            self.say(f"now: {percent(total)} {grade}")

    def do_target(self, student_name, course_name, grade):
        course = self.member(student_name, course_name)
        if grade not in self.scale:
            raise CommandError(f"no grade {grade}")
        open_count = len(course.open_pieces(student_name))
        if not open_count:
            raise CommandError("no open marks")
        for share in range(101):
            total = total_of(course, student_name, Fraction(share, 100))
            if self.scale.at_least(self.scale.grade_of(total).name, grade):
                if share == 0:
                    self.say(f"{student_name} has {grade} in any case")
                else:
                    self.say(f"{student_name} needs {share}% in "
                             f"{open_count} open marks")
                return
        self.say(f"{student_name} cannot reach {grade}, at most "
                 f"{percent(total)} {self.scale.grade_of(total).name}")

    def do_sheet(self, course_name):
        course = self.courses[course_name]
        if not course.students:
            raise CommandError(f"nobody is in {course_name}")
        rows = [["student", *course.parts, "total", "grade"]]
        totals = []
        for student in sorted(course.students):
            record = course.students[student]
            row = [student]
            for name in course.parts:
                value, _ = part_value(course, record, name, None)
                row.append("-" if value is None else decimal(100 * value))
            total = total_of(course, student)
            if total is None:
                row += ["-", "-"]
            else:
                totals.append(total)
                row += [decimal(total), self.scale.grade_of(total).name]
            rows.append(row)
        self.out.extend(table(rows))
        self.say(f"mean {decimal(mean(totals)) if totals else '-'}")
        if course.waiting:
            self.say("waiting: " + ", ".join(course.waiting))

    def do_close(self, course_name):
        course = self.courses[course_name]
        if not course.students:
            raise CommandError(f"nobody is in {course_name}")
        for name in sorted(course.students):
            total = total_of(course, name, Fraction(0))
            if total is None:
                self.say(f"{name}: no result")
                continue
            grade = self.scale.grade_of(total)
            self.students[name].results.append(Result(
                course_name, total, grade.name, grade.points,
                len(self.terms) - 1))
            self.say(f"{name}: {percent(total)} {grade.name}")
        course.students = {}
        course.bonus = 0
        course.runs += 1

    # -- reports

    def average(self, student):
        """Exact grade point average and passed credits, or None."""
        best = student.best_results().values()
        if not best:
            return None
        credits = [self.courses[r.course].credits for r in best]
        weighted = sum(r.points * c for r, c in zip(best, credits))
        passed = sum(c for r, c in zip(best, credits) if r.points > 0)
        return Fraction(weighted) / sum(credits), passed

    def do_transcript(self, student_name):
        student = self.students[student_name]
        self.say(f"{student_name}, {student.full_name}")
        best = student.best_results()
        term = None
        # Results are stored in order of closing, so terms never go back.
        for result in student.results:
            if result.term != term:
                term = result.term
                self.say(f"term {self.terms[term]}")
            note = ("" if best[result.course] is result
                    else ", does not count")
            self.say(f"  {result.course}, "
                     f"{self.courses[result.course].credits} credits: "
                     f"{percent(result.total)} {result.grade}{note}")
        current = sorted(n for n, c in self.courses.items()
                         if student_name in c.students)
        if current:
            self.say("now in " + ", ".join(current))
        average = self.average(student)
        if average is None:
            self.say("no results")
        else:
            self.say(f"average {decimal(average[0], 2)}, "
                     f"{average[1]} credits")

    def do_rank(self):
        ranked = []
        for name, student in self.students.items():
            average = self.average(student)
            if average is not None:
                ranked.append((average, name))
        ranked.sort(key=lambda e: (-e[0][0], -e[0][1], e[1]))
        place, previous = 0, None
        for position, (average, name) in enumerate(ranked, 1):
            if average != previous:
                place, previous = position, average
            self.say(f"{place}. {name} {decimal(average[0], 2)}, "
                     f"{average[1]} credits")
        if not ranked:
            self.say("no results")

    def results_by_course(self):
        found = {name: [] for name in self.courses}
        for student in self.students.values():
            for result in student.results:
                found[result.course].append(result)
        return found

    def do_spread(self, course_name):
        results = self.results_by_course()[course_name]
        if not results:
            raise CommandError(f"no results in {course_name}")
        for grade in self.scale.grades:
            count = sum(1 for r in results if r.grade == grade.name)
            marks = f" {'#' * count}" if count else ""
            self.say(f"{grade.name}: {count}{marks}")

    def do_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        by_course = self.results_by_course()
        for name in sorted(self.courses):
            course = self.courses[name]
            results = by_course[name]
            if results:
                passed = sum(1 for r in results if r.points > 0)
                share = f"{100 * passed // len(results)}%"
                average = decimal(mean([r.total for r in results]))
            else:
                share = average = "-"
            rows.append([name, str(course.credits), str(course.runs),
                         str(len(results)), share, average])
        self.out.extend(table(rows))

    def do_compare(self, first, second):
        pairs = []
        for student in self.students.values():
            best = student.best_results()
            if first in best and second in best:
                pairs.append((best[first].total, best[second].total))
        if not pairs:
            raise CommandError("nobody has both")
        a, b = zip(*pairs)
        self.say(f"{len(pairs)} students, {first} {decimal(mean(a))}, "
                 f"{second} {decimal(mean(b))}")
        self.say(f"better in {first}: {sum(x > y for x, y in pairs)}, "
                 f"better in {second}: {sum(y > x for x, y in pairs)}")

    def do_plan(self, student_name, course_name):
        best = self.students[student_name].best_results()

        def unmet(name):
            return [needed for needed, grade in self.courses[name].needs.items()
                    if not self.reaches(best, needed, grade)]

        # Depth-first, so that a course gets its step after all it needs.
        steps = {}
        stack = [course_name]
        while stack:
            name = stack[-1]
            if name in steps:
                stack.pop()
                continue
            waiting = [n for n in unmet(name) if n not in steps]
            if waiting:
                stack.extend(waiting)
            else:
                steps[name] = 1 + max((steps[n] for n in unmet(name)),
                                      default=0)
                stack.pop()
        for step in range(1, steps[course_name] + 1):
            names = sorted(n for n, s in steps.items() if s == step)
            self.say(f"step {step}: {', '.join(names)}")


def main():
    out = []
    School(sys.stdin.read().split("\n"), out).run()
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
