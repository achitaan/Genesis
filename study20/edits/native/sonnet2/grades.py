"""Keep the courses, marks and results of a school.

Commands are read from standard input, one per line, and answered on
standard output.  Points and totals are kept as whole numbers of tenths, and
everything between them is calculated with exact fractions.
"""

import sys
from fractions import Fraction

MAX_CREDITS = 40
MAX_TRIES = 3
FULL_TOTAL = 1000  # 100.0 %, in tenths

# The kinds of fields each command takes.  "A-B" is a number from A to B,
# "points" a number of points up to 1000, and "word+" one or more words.
# "student", "course" and "part" name things that must exist; "name" need not.
FORMS = {
    "scale": "",
    "student": "name word+",
    "course": "name 1-30 1-500 word+",
    "part": "course name 1-100 1-20 1-1000 0-19",
    "need": "course course grade",
    "bonus": "course 0-20",
    "term": "name",
    "enrol": "student course",
    "leave": "student course",
    "mark": "course part 1-20 student points",
    "marks": "course part 1-20",
    "excuse": "course part 1-20 student",
    "missing": "course",
    "standing": "student course",
    "target": "student course grade",
    "sheet": "course",
    "close": "course",
    "transcript": "student",
    "rank": "",
    "spread": "course",
    "courses": "",
    "compare": "course course",
    "plan": "student course",
    "late": "course 0-100",
    "change": "student course course",
}
# The word that some commands can have as one more field.
LAST_WORDS = {"mark": "late", "sheet": "total"}
BLOCK_COMMANDS = ("scale", "marks")


class CommandError(Exception):
    """An error in the input; line is 0 for the line of the command."""

    def __init__(self, message, line=0):
        super().__init__(message)
        self.message = message
        self.line = line


class Line:
    """A line of the input that is neither blank nor a comment."""

    def __init__(self, number, words):
        self.number = number
        self.words = words


# ---------------------------------------------------------------- fields

def is_number(text, low, high):
    """Tell whether text is a number from low to high."""
    if not text or not all("0" <= c <= "9" for c in text):
        return False
    digits = text.lstrip("0")
    if len(digits) > 6:
        return False
    return low <= int("0" + digits) <= high


def is_name(text):
    if len(text) > 12 or not "a" <= text[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" for c in text)


def is_grade(text):
    if not "A" <= text[0] <= "Z":
        return False
    return len(text) == 1 or (len(text) == 2 and text[1] in "+-")


def is_points(text, highest):
    """Tell whether text is a number of points up to highest (in tenths)."""
    whole, point, digit = text.partition(".")
    if not is_number(whole, 0, 1000):
        return False
    if point and not (len(digit) == 1 and is_number(digit, 0, 9)):
        return False
    return parse_points(text) <= highest


def parse_points(text):
    """Return the points in tenths."""
    whole, point, digit = text.partition(".")
    return int(whole) * 10 + (int(digit) if point else 0)


def fits(kind, text):
    """Tell whether a field has the right form for its kind."""
    if kind == "late" or kind == "total":
        return text == kind
    if kind == "word+":
        return True
    if kind == "grade":
        return is_grade(text)
    if kind == "points":
        return is_points(text, 10000)
    if "-" in kind:
        low, _, high = kind.partition("-")
        return is_number(text, int(low), int(high))
    return is_name(text)


def mark_text(mark):
    """Write the points of a mark, and whether it is a late one."""
    late = " late" if mark.late else ""
    return points_text(mark.points) + late


def check_form(form, fields):
    """Check the number and the form of the fields of a command."""
    kinds = form.split()
    if len(fields) < len(kinds):
        raise CommandError("wrong number of fields")
    if len(fields) > len(kinds) and not form.endswith("+"):
        raise CommandError("wrong number of fields")
    for kind, field in zip(kinds, fields):
        if not fits(kind, field):
            raise CommandError("bad field " + field)


# ---------------------------------------------------------------- printing

def round_half_up(value):
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def mean(numbers):
    """Return the mean of whole numbers, rounded to a whole number."""
    return round_half_up(Fraction(sum(numbers), len(numbers)))


def tenths_text(tenths):
    """83.0 for 830."""
    return f"{tenths // 10}.{tenths % 10}"


def points_text(tenths):
    """7 for 70 and 7.5 for 75."""
    if tenths % 10 == 0:
        return str(tenths // 10)
    return tenths_text(tenths)


def share_text(share):
    """Print a share as a percentage, without the % sign."""
    return tenths_text(round_half_up(share * 1000))


def table_lines(rows):
    """Lay out a table: the first column to the left, others to the right."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        for i in range(1, len(row)):
            cells.append(row[i].rjust(widths[i]))
        lines.append("  ".join(cells))
    return lines


# ---------------------------------------------------------------- the school

class Grade:
    """A grade of the scale: reached at percent, worth points (in tenths)."""

    def __init__(self, name, percent, points):
        self.name = name
        self.percent = percent
        self.points = points


class Scale:
    """The grades from the best to the worst; the last one is reached at 0."""

    def __init__(self, grades):
        self.grades = grades

    def grade_for(self, total):
        for grade in self.grades:
            if total >= grade.percent * 10:
                return grade
        return self.grades[-1]

    def find(self, name):
        """Return the grade with this name."""
        for grade in self.grades:
            if grade.name == name:
                return grade
        raise CommandError("no grade " + name)


class Part:
    """A part of the marks of a course, made of count pieces."""

    def __init__(self, name, weight, count, most, drop):
        self.name = name
        self.weight = weight
        self.count = count
        self.most = most
        self.drop = drop

    def dropped(self, number):
        """Return how many of a number of shares are dropped."""
        return min(self.drop, max(number - 1, 0))


class Mark:
    """The points of a piece, in tenths, and whether they came late."""

    def __init__(self, points, late):
        self.points = points
        self.late = late


class Attendance:
    """The marks and excuses of a student who is in a course.

    Both are kept by (name of the part, number of the piece).
    """

    def __init__(self):
        self.marks = {}
        self.excused = set()

    def is_open(self, part, piece):
        key = (part.name, piece)
        return key not in self.marks and key not in self.excused

    def open_pieces(self, part):
        return [k for k in range(1, part.count + 1) if self.is_open(part, k)]

    def late_count(self, part):
        """Return the number of late marks in a part."""
        return sum(1 for key, mark in self.marks.items()
                   if key[0] == part.name and mark.late)

    def shares(self, part, late_loss):
        """Return the shares of all pieces of the part with a mark.

        Late marks lose late_loss percent.
        """
        found = []
        for piece in range(1, part.count + 1):
            key = (part.name, piece)
            if key in self.marks:
                mark = self.marks[key]
                share = Fraction(mark.points, 10 * part.most)
                if mark.late:
                    share = share * (100 - late_loss) / 100
                found.append(share)
        return found


class Result:
    """What a student got in a course that was closed; total is in tenths."""

    def __init__(self, student, course, term, total, grade):
        self.student = student
        self.course = course
        self.term = term
        self.total = total
        self.grade = grade

    def passed(self):
        return self.grade.points > 0


class Course:
    def __init__(self, name, credits, seats, title):
        self.name = name
        self.credits = credits
        self.seats = seats
        self.title = title
        self.parts = []
        self.needs = {}  # name of the needed course -> Grade
        self.bonus = 0
        self.late_loss = 0  # percent that late marks lose
        self.members = {}  # name of the student -> Attendance
        self.waiting = []
        self.runs = 0
        self.results = []

    def total_weight(self):
        return sum(part.weight for part in self.parts)

    def find_part(self, name):
        """Return the part with this name, or None."""
        for part in self.parts:
            if part.name == name:
                return part
        return None

    def part_with_piece(self, name, piece):
        part = self.find_part(name)
        if part is None:
            raise CommandError(f"{self.name} has no part {name}")
        if piece > part.count:
            raise CommandError(f"{self.name} has only {part.count} {name}")
        return part

    def attendance(self, student):
        if student not in self.members:
            raise CommandError(f"{student} is not in {self.name}")
        return self.members[student]


class Standing:
    """The average of the grade points of a student, and the credits."""

    def __init__(self, student, results):
        weights = sum(result.course.credits for result in results)
        points = sum(r.grade.points * r.course.credits for r in results)
        self.student = student
        self.average = Fraction(points, 10 * weights)
        self.credits = sum(r.course.credits for r in results if r.passed())

    def is_better(self, other):
        if self.average != other.average:
            return self.average > other.average
        return self.credits > other.credits

    def text(self):
        hundredths = round_half_up(self.average * 100)
        average = f"{hundredths // 100}.{hundredths % 100:02d}"
        return f"{average}, {self.credits} credits"


def part_value(part, shares):
    """Return the value of a part from its shares, or None without any."""
    if not shares:
        return None
    kept = sorted(shares)[part.dropped(len(shares)):]
    return sum(kept, Fraction(0)) / len(kept)


def course_total(course, attendance, open_share):
    """Return the total of a student in tenths, or None if there is none.

    Open pieces get open_share, or are left out if it is None.
    """
    weights = 0
    points = Fraction(0)
    for part in course.parts:
        shares = attendance.shares(part, course.late_loss)
        if open_share is not None:
            for _ in attendance.open_pieces(part):
                shares.append(open_share)
        value = part_value(part, shares)
        if value is not None:
            weights += part.weight
            points += part.weight * value
    if weights == 0:
        return None
    total = points / weights * 1000 + course.bonus * 10
    return min(round_half_up(total), FULL_TOTAL)


class School:
    """The state of the school, and the commands that work on it."""

    def __init__(self, output):
        self.output = output
        self.scale = Scale([
            Grade("A", 90, 40), Grade("B", 80, 30), Grade("C", 70, 20),
            Grade("D", 60, 10), Grade("F", 0, 0)])
        self.students = {}  # name -> full name
        self.courses = {}
        self.terms = ["first"]
        self.results = {}  # name of the student -> results in order

    def say(self, text):
        self.output.append(text)

    def run(self, line, block):
        """Carry out a command whose fields have the right form."""
        command = line.words[0]
        fields = line.words[1:]
        self.check_things(FORMS[command].split(), fields)
        if command == "scale":
            self.set_scale(block)
        elif command == "student":
            self.add_student(fields[0], " ".join(fields[1:]))
        elif command == "course":
            self.add_course(fields[0], int(fields[1]), int(fields[2]),
                            " ".join(fields[3:]))
        elif command == "part":
            self.set_part(self.courses[fields[0]],
                          Part(fields[1], int(fields[2]), int(fields[3]),
                               int(fields[4]), int(fields[5])))
        elif command == "need":
            self.set_need(self.courses[fields[0]], self.courses[fields[1]],
                          fields[2])
        elif command == "bonus":
            self.courses[fields[0]].bonus = int(fields[1])
        elif command == "term":
            self.begin_term(fields[0])
        elif command == "enrol":
            self.enrol(fields[0], self.courses[fields[1]])
        elif command == "change":
            self.change(fields[0], self.courses[fields[1]],
                        self.courses[fields[2]])
        elif command == "late":
            self.courses[fields[0]].late_loss = int(fields[1])
        elif command == "leave":
            self.leave(fields[0], self.courses[fields[1]])
        elif command == "mark":
            course = self.courses[fields[0]]
            part = course.part_with_piece(fields[1], int(fields[2]))
            self.mark(course, part, int(fields[2]), fields[3],
                      Mark(parse_points(fields[4]), len(fields) > 5))
        elif command == "marks":
            course = self.courses[fields[0]]
            part = course.part_with_piece(fields[1], int(fields[2]))
            self.mark_many(course, part, int(fields[2]), block)
        elif command == "excuse":
            self.excuse(self.courses[fields[0]], fields[1], int(fields[2]),
                        fields[3])
        elif command == "missing":
            self.print_missing(self.courses[fields[0]])
        elif command == "standing":
            self.print_standing(fields[0], self.courses[fields[1]])
        elif command == "target":
            self.print_target(fields[0], self.courses[fields[1]], fields[2])
        elif command == "sheet":
            self.print_sheet(self.courses[fields[0]], len(fields) > 1)
        elif command == "close":
            self.close(self.courses[fields[0]])
        elif command == "transcript":
            self.print_transcript(fields[0])
        elif command == "rank":
            self.print_rank()
        elif command == "spread":
            self.print_spread(self.courses[fields[0]])
        elif command == "courses":
            self.print_courses()
        elif command == "compare":
            self.compare(self.courses[fields[0]], self.courses[fields[1]])
        elif command == "plan":
            self.print_plan(fields[0], self.courses[fields[1]])

    def check_things(self, kinds, fields):
        """Check from the left that what the fields name is there."""
        for i, kind in enumerate(kinds):
            if kind == "student":
                self.check_student(fields[i])
            elif kind == "course" and fields[i] not in self.courses:
                raise CommandError("no course " + fields[i])
            elif kind == "part":
                course = self.courses[fields[i - 1]]
                course.part_with_piece(fields[i], int(fields[i + 1]))

    def check_student(self, student):
        if student not in self.students:
            raise CommandError("no student " + student)

    def courses_by_name(self):
        return [self.courses[name] for name in sorted(self.courses)]

    def best_result(self, student, course):
        """Return the best result of a student in a course, or None."""
        best = None
        for result in self.results.get(student, []):
            if result.course is course:
                if best is None or result.total > best.total:
                    best = result
        return best

    def best_results(self, student):
        """Return the best result in every course with one."""
        return [result for result in self.results.get(student, [])
                if self.best_result(student, result.course) is result]

    # ------------------------------------------------ setting up

    def set_scale(self, block):
        if self.results or any(c.needs for c in self.courses.values()):
            raise CommandError("grades are in use")
        grades = []
        for line in block:
            try:
                grades.append(self.read_grade(line.words, grades))
            except CommandError as error:
                raise CommandError(error.message, line.number)
        if not grades or grades[-1].percent != 0:
            raise CommandError("no grade for 0")
        self.scale = Scale(grades)

    def read_grade(self, words, before):
        """Read a line of a scale that comes after the grades before it."""
        if len(words) != 3:
            raise CommandError("wrong number of fields")
        good = (is_grade(words[0]), is_number(words[1], 0, 100),
                is_points(words[2], 99))
        for i in range(3):
            if not good[i]:
                raise CommandError("bad field " + words[i])
        name = words[0]
        percent = int(words[1])
        if any(grade.name == name for grade in before):
            raise CommandError(f"grade {name} is there twice")
        if before and percent >= before[-1].percent:
            raise CommandError(
                f"{percent} is not below {before[-1].percent}")
        return Grade(name, percent, parse_points(words[2]))

    def add_student(self, student, full_name):
        if student in self.students:
            raise CommandError(f"student {student} is there already")
        self.students[student] = full_name

    def add_course(self, name, credits, seats, title):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats, title)

    def set_part(self, course, part):
        if course.members:
            raise CommandError(f"{course.name} is running")
        if part.drop >= part.count:
            raise CommandError(f"nothing is left of {part.name}")
        old = course.find_part(part.name)
        weights = course.total_weight() + part.weight
        if old is not None:
            weights -= old.weight
        if weights > 100:
            raise CommandError(f"weights of {course.name} come to {weights}")
        if old is None:
            course.parts.append(part)
        else:
            course.parts[course.parts.index(old)] = part

    def set_need(self, course, needed, grade_name):
        grade = self.scale.find(grade_name)
        if self.is_needed(course, needed):
            raise CommandError(f"{course.name} would need itself")
        course.needs[needed.name] = grade

    def is_needed(self, course, start):
        """Tell whether start is the course or needs it in some way."""
        seen = {start.name}
        todo = [start.name]
        while todo:
            name = todo.pop()
            if name == course.name:
                return True
            for other in self.courses[name].needs:
                if other not in seen:
                    seen.add(other)
                    todo.append(other)
        return False

    def begin_term(self, term):
        for course in self.courses_by_name():
            if course.members:
                raise CommandError(f"{course.name} is running")
        if term in self.terms:
            raise CommandError(f"term {term} was there already")
        self.terms.append(term)
        for course in self.courses_by_name():
            while course.waiting and len(course.members) < course.seats:
                self.move_up(course)

    # ------------------------------------------------ people in courses

    def move_up(self, course):
        """Give a seat to the first student who waits and may still take it."""
        while course.waiting:
            student = course.waiting.pop(0)
            try:
                self.check_admission(student, course, None)
            except CommandError as error:
                self.say(f"{student} cannot move up into {course.name}: "
                         f"{error.message}")
                continue
            course.members[student] = Attendance()
            self.say(f"{student} moves up into {course.name}")
            return

    def reaches(self, student, course, grade):
        """Tell whether the best result in the course has this grade."""
        best = self.best_result(student, course)
        return best is not None and best.grade.percent >= grade.percent

    def unmet_needs(self, student, course):
        """Return by name the needed courses without the needed grade."""
        return [name for name in sorted(course.needs)
                if not self.reaches(student, self.courses[name],
                                    course.needs[name])]

    def enrol(self, student, course):
        self.check_enrol(student, course, None)
        self.take_in(student, course)

    def check_enrol(self, student, course, leaving):
        """Check that a student can enrol, who leaves a course or None."""
        weights = course.total_weight()
        if weights != 100:
            raise CommandError(f"weights of {course.name} come to {weights}")
        if student in course.members:
            raise CommandError(f"{student} is in {course.name} already")
        if student in course.waiting:
            raise CommandError(f"{student} waits for {course.name} already")
        tries = sum(1 for result in self.results.get(student, [])
                    if result.course is course)
        if tries >= MAX_TRIES:
            raise CommandError(
                f"{student} had {course.name} {tries} times already")
        self.check_admission(student, course, leaving)

    def check_admission(self, student, course, leaving):
        """Check the needs and credits, which count when a seat is taken."""
        unmet = self.unmet_needs(student, course)
        if unmet:
            grade = course.needs[unmet[0]]
            raise CommandError(f"{student} needs {unmet[0]} with {grade.name}")
        credits = course.credits
        for other in self.courses.values():
            if student in other.members and other is not leaving:
                credits += other.credits
        if credits > MAX_CREDITS:
            raise CommandError(f"{student} would have {credits} credits")

    def take_in(self, student, course):
        """Give a student a seat, or a place in the waiting line."""
        if len(course.members) < course.seats and not course.waiting:
            course.members[student] = Attendance()
            free = course.seats - len(course.members)
            self.say(f"{student} is in {course.name}, {free} seats free")
        else:
            course.waiting.append(student)
            place = len(course.waiting)
            self.say(f"{student} waits for {course.name} at place {place}")

    def leave(self, student, course):
        if student in course.waiting:
            course.waiting.remove(student)
            return
        course.attendance(student)
        del course.members[student]
        self.move_up(course)

    def change(self, student, old, new):
        old.attendance(student)
        if old is new:
            raise CommandError("both courses are the same")
        self.check_enrol(student, new, old)
        del old.members[student]
        self.take_in(student, new)
        self.move_up(old)

    # ------------------------------------------------ marks

    def mark(self, course, part, piece, student, mark):
        attendance = course.attendance(student)
        if mark.points > part.most * 10:
            raise CommandError(
                f"{points_text(mark.points)} is above {part.most}")
        key = (part.name, piece)
        if key in attendance.marks:
            old = attendance.marks[key]
            if old.points != mark.points or old.late != mark.late:
                self.say(f"{student}: {mark_text(mark)} "
                         f"instead of {mark_text(old)}")
        attendance.marks[key] = mark
        attendance.excused.discard(key)

    def mark_many(self, course, part, piece, block):
        for line in block:
            try:
                late = len(line.words) == 3
                form = "student points late" if late else "student points"
                check_form(form, line.words)
                student = line.words[0]
                self.check_student(student)
                self.mark(course, part, piece, student,
                          Mark(parse_points(line.words[1]), late))
            except CommandError as error:
                self.say(f"line {line.number}: {error.message}")

    def excuse(self, course, part_name, piece, student):
        attendance = course.attendance(student)
        key = (part_name, piece)
        attendance.marks.pop(key, None)
        attendance.excused.add(key)

    def print_missing(self, course):
        complete = True
        for part in course.parts:
            for piece in range(1, part.count + 1):
                students = [name for name in sorted(course.members)
                            if course.members[name].is_open(part, piece)]
                if students:
                    complete = False
                    self.say(f"{part.name} {piece}: " + ", ".join(students))
        if complete:
            self.say("nothing is missing")

    # ------------------------------------------------ totals

    def total_text(self, total):
        """Print a total with its grade."""
        return f"{tenths_text(total)}% {self.scale.grade_for(total).name}"

    def print_standing(self, student, course):
        attendance = course.attendance(student)
        for part in course.parts:
            shares = attendance.shares(part, course.late_loss)
            value = part_value(part, shares)
            shown = "-" if value is None else share_text(value) + "%"
            late = attendance.late_count(part)
            ending = f", {late} late" if late > 0 else ""
            self.say(f"{part.name}: {shown}, weight {part.weight}, "
                     f"{len(shares)} of {part.count}, "
                     f"{part.dropped(len(shares))} dropped{ending}")
        total = course_total(course, attendance, None)
        self.say("now: " + ("-" if total is None else self.total_text(total)))

    def print_target(self, student, course, grade_name):
        attendance = course.attendance(student)
        grade = self.scale.find(grade_name)
        number = sum(len(attendance.open_pieces(p)) for p in course.parts)
        if number == 0:
            raise CommandError("no open marks")
        total = 0
        for percent in range(101):
            total = course_total(course, attendance, Fraction(percent, 100))
            if total >= grade.percent * 10:
                if percent == 0:
                    self.say(f"{student} has {grade.name} in any case")
                else:
                    self.say(f"{student} needs {percent}% "
                             f"in {number} open marks")
                return
        self.say(f"{student} cannot reach {grade.name}, "
                 f"at most {self.total_text(total)}")

    def check_somebody(self, course):
        if not course.members:
            raise CommandError(f"nobody is in {course.name}")

    def print_sheet(self, course, by_total):
        self.check_somebody(course)
        rows = [["student"] + [part.name for part in course.parts]
                + ["total", "grade"]]
        totals = []
        # For each row, what it is sorted by if the totals decide.
        order = []
        for student in sorted(course.members):
            attendance = course.members[student]
            row = [student]
            for part in course.parts:
                shares = attendance.shares(part, course.late_loss)
                value = part_value(part, shares)
                row.append("-" if value is None else share_text(value))
            total = course_total(course, attendance, None)
            if total is None:
                order.append((1, 0, student, len(rows)))
                row += ["-", "-"]
            else:
                order.append((0, -total, student, len(rows)))
                totals.append(total)
                row += [tenths_text(total), self.scale.grade_for(total).name]
            rows.append(row)
        if by_total:
            rows = [rows[0]] + [rows[entry[3]] for entry in sorted(order)]
        for text in table_lines(rows):
            self.say(text)
        self.say("mean " + (tenths_text(mean(totals)) if totals else "-"))
        if course.waiting:
            self.say("waiting: " + ", ".join(course.waiting))

    def close(self, course):
        self.check_somebody(course)
        for student in sorted(course.members):
            total = course_total(course, course.members[student], Fraction(0))
            if total is None:
                self.say(f"{student}: no result")
                continue
            result = Result(student, course, self.terms[-1], total,
                            self.scale.grade_for(total))
            course.results.append(result)
            self.results.setdefault(student, []).append(result)
            self.say(f"{student}: {self.total_text(total)}")
        course.members = {}
        course.bonus = 0
        course.runs += 1

    # ------------------------------------------------ reports

    def print_transcript(self, student):
        self.say(f"{student}, {self.students[student]}")
        term = ""
        for result in self.results.get(student, []):
            if result.term != term:
                term = result.term
                self.say("term " + term)
            course = result.course
            text = (f"  {course.name}, {course.credits} credits: "
                    f"{tenths_text(result.total)}% {result.grade.name}")
            if self.best_result(student, course) is not result:
                text += ", does not count"
            self.say(text)
        present = [course.name for course in self.courses_by_name()
                   if student in course.members]
        if present:
            self.say("now in " + ", ".join(present))
        if student in self.results:
            standing = Standing(student, self.best_results(student))
            self.say("average " + standing.text())
        else:
            self.say("no results")

    def print_rank(self):
        standings = [Standing(student, self.best_results(student))
                     for student in self.results]
        standings.sort(key=lambda s: (-s.average, -s.credits, s.student))
        if not standings:
            self.say("no results")
        place = 0
        for i, standing in enumerate(standings):
            if i == 0 or standings[i - 1].is_better(standing):
                place = i + 1
            self.say(f"{place}. {standing.student} {standing.text()}")

    def print_spread(self, course):
        if not course.results:
            raise CommandError(f"no results in {course.name}")
        for grade in self.scale.grades:
            number = sum(1 for result in course.results
                         if result.grade is grade)
            self.say(f"{grade.name}: {number} {'#' * number}".rstrip())

    def print_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for course in self.courses_by_name():
            number = len(course.results)
            passed = "-"
            average = "-"
            if number:
                good = sum(1 for result in course.results if result.passed())
                passed = f"{100 * good // number}%"
                average = tenths_text(mean([r.total for r in course.results]))
            rows.append([course.name, str(course.credits), str(course.runs),
                         str(number), passed, average])
        for text in table_lines(rows):
            self.say(text)

    def compare(self, first, second):
        first_totals = []
        second_totals = []
        for student in self.results:
            one = self.best_result(student, first)
            two = self.best_result(student, second)
            if one is not None and two is not None:
                first_totals.append(one.total)
                second_totals.append(two.total)
        if not first_totals:
            raise CommandError("nobody has both")
        pairs = list(zip(first_totals, second_totals))
        first_better = sum(1 for one, two in pairs if one > two)
        second_better = sum(1 for one, two in pairs if two > one)
        self.say(f"{len(pairs)} students, "
                 f"{first.name} {tenths_text(mean(first_totals))}, "
                 f"{second.name} {tenths_text(mean(second_totals))}")
        self.say(f"better in {first.name}: {first_better}, "
                 f"better in {second.name}: {second_better}")

    def print_plan(self, student, goal):
        unmet = {}  # name of a course in the plan -> unmet needs
        todo = [goal.name]
        while todo:
            name = todo.pop()
            if name not in unmet:
                unmet[name] = self.unmet_needs(student, self.courses[name])
                todo.extend(unmet[name])
        steps = {}
        while len(steps) < len(unmet):
            for name in unmet:
                if name in steps:
                    continue
                before = []
                if unmet[name]:
                    before = [other for other in self.courses[name].needs
                              if other in unmet]
                if all(other in steps for other in before):
                    last = max([steps[other] for other in before], default=0)
                    steps[name] = last + 1
        for step in range(1, steps[goal.name] + 1):
            names = [name for name in sorted(steps) if steps[name] == step]
            self.say(f"step {step}: " + ", ".join(names))


# ---------------------------------------------------------------- input

def read_lines(text):
    """Return the lines of the input without blank lines and comments."""
    lines = []
    for i, content in enumerate(text.split("\n")):
        words = content.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(i + 1, words))
    return lines


def run_program(text):
    """Run all commands and return the lines of the output."""
    output = []
    school = School(output)
    lines = read_lines(text)
    position = 0
    while position < len(lines):
        line = lines[position]
        position += 1
        command = line.words[0]
        block = []
        ended = True
        if command in BLOCK_COMMANDS:
            ended = False
            while position < len(lines) and not ended:
                if lines[position].words == ["end"]:
                    ended = True
                else:
                    block.append(lines[position])
                position += 1
        try:
            if command not in FORMS:
                raise CommandError("unknown command " + command)
            form = FORMS[command]
            if (command in LAST_WORDS
                    and len(line.words) == len(form.split()) + 2):
                form += " " + LAST_WORDS[command]
            check_form(form, line.words[1:])
            if not ended:
                raise CommandError(command + " without end")
            school.run(line, block)
        except CommandError as error:
            output.append(f"line {error.line or line.number}: {error.message}")
    return output


def main():
    output = run_program(sys.stdin.read())
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
