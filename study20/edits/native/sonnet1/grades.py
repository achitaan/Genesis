"""Keep the courses, marks and results of a school."""

import sys
from fractions import Fraction

MAX_CREDITS = 40
FULL_WEIGHT = 100
# With so many results in a course a student cannot enrol in it again.
MOST_TRIES = 3
# Points and totals are kept in tenths.
FULL_TOTAL = 1000

# Numbers in the fields of commands, with their ranges.
RANGES = {
    "CREDITS": (1, 30), "SEATS": (1, 500), "WEIGHT": (1, 100), "COUNT": (1, 20),
    "MOST": (1, 1000), "DROP": (0, 19), "BONUS": (0, 20), "K": (1, 20), "PERCENT": (0, 100),
}
# Points with their greatest value in tenths.
POINT_LIMITS = {"POINTS": 10000, "GRADEPOINTS": 99}
# The fields of every command. NEW stands for a name that is not looked up,
# and WORDS for one or more words of any form.
FORMS = {
    "scale": [],
    "student": ["NEW", "WORDS"],
    "course": ["NEW", "CREDITS", "SEATS", "WORDS"],
    "part": ["COURSE", "NEW", "WEIGHT", "COUNT", "MOST", "DROP"],
    "need": ["COURSE", "COURSE", "GRADE"],
    "bonus": ["COURSE", "BONUS"],
    "term": ["NEW"],
    "enrol": ["STUDENT", "COURSE"],
    "leave": ["STUDENT", "COURSE"],
    "mark": ["COURSE", "PART", "K", "STUDENT", "POINTS"],
    "marks": ["COURSE", "PART", "K"],
    "excuse": ["COURSE", "PART", "K", "STUDENT"],
    "missing": ["COURSE"],
    "standing": ["STUDENT", "COURSE"],
    "target": ["STUDENT", "COURSE", "GRADE"],
    "sheet": ["COURSE"],
    "close": ["COURSE"],
    "transcript": ["STUDENT"],
    "rank": [],
    "spread": ["COURSE"],
    "courses": [],
    "compare": ["COURSE", "COURSE"],
    "plan": ["STUDENT", "COURSE"],
    "late": ["COURSE", "PERCENT"],
    "change": ["STUDENT", "COURSE", "COURSE"],
}
# The field that can stand at the end of some commands, and of a line of a marks block.
OPTIONAL_FIELDS = {"mark": "LATE", "sheet": "TOTAL"}
BLOCKS = ("scale", "marks")
SCALE_LINE = ["GRADE", "PERCENT", "GRADEPOINTS"]
MARK_LINE = ["STUDENT", "POINTS"]


class CommandError(Exception):
    """An error message for the line of the current command."""


class LineError(Exception):
    """An error message for another line than that of the command."""

    def __init__(self, line_number, message):
        super().__init__(message)
        self.line_number = line_number
        self.message = message


# ---------------------------------------------------------------- the school


class Grade:
    def __init__(self, name, percent, points):
        self.name = name
        self.percent = percent
        self.points = points


class Part:
    def __init__(self, name, weight, count, most, drop):
        self.name = name
        self.weight = weight
        self.count = count
        self.most = most
        self.drop = drop


class Member:
    """A student in a course, with marks and excuses by (PART, K); late has the
    pieces whose marks are late ones."""

    def __init__(self):
        self.marks = {}
        self.excused = set()
        self.late = set()

    def is_open(self, part, k):
        return (part.name, k) not in self.marks and (part.name, k) not in self.excused


class Result:
    def __init__(self, student, course, term, total, grade):
        self.student = student
        self.course = course
        self.term = term
        self.total = total
        self.grade = grade


class Student:
    def __init__(self, name, full_name):
        self.name = name
        self.full_name = full_name
        self.results = []

    def best_results(self):
        """The best result in every course by the name of the course."""
        best = {}
        for result in self.results:
            name = result.course.name
            if name not in best or result.total > best[name].total:
                best[name] = result
        return best


class Course:
    def __init__(self, name, credits, seats):
        self.name = name
        self.credits = credits
        self.seats = seats
        self.parts = []
        # The names of the needed courses with the names of the grades.
        self.needs = {}
        self.bonus = 0
        self.members = {}
        self.waiting = []
        self.runs = 0
        self.results = []
        # How many percent late marks lose.
        self.late_loss = 0

    def weight(self):
        return sum([part.weight for part in self.parts])

    def find_part(self, name):
        for part in self.parts:
            if part.name == name:
                return part
        raise CommandError(f"{self.name} has no part {name}")

    def check_member(self, student_name):
        if student_name not in self.members:
            raise CommandError(f"{student_name} is not in {self.name}")

    def open_count(self, member):
        return sum([1 for part in self.parts for k in range(1, part.count + 1)
                    if member.is_open(part, k)])


# ---------------------------------------------------------------- calculating and printing


def round_half_up(number):
    return (2 * number.numerator + number.denominator) // (2 * number.denominator)


def format_tenths(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def format_points(tenths):
    return str(tenths // 10) if tenths % 10 == 0 else format_tenths(tenths)


def format_share(share):
    """A share as a percentage without the sign, or - if there is none."""
    return "-" if share is None else format_tenths(round_half_up(share * 1000))


def format_mean(totals):
    return format_tenths(round_half_up(Fraction(sum(totals), len(totals))))


def dropped_count(part, count):
    """How many of so many pieces are dropped."""
    return min(part.drop, max(count - 1, 0))


def part_value(part, member, open_share, late_loss):
    """The mean of the shares that count, or None. Open pieces get the open_share, or are
    left out if it is None. The shares of late marks lose late_loss percent."""
    shares = []
    for k in range(1, part.count + 1):
        if (part.name, k) in member.marks:
            share = Fraction(member.marks[(part.name, k)], 10 * part.most)
            if (part.name, k) in member.late:
                share = share * Fraction(100 - late_loss, 100)
            shares.append(share)
        elif open_share is not None and member.is_open(part, k):
            shares.append(open_share)
    if not shares:
        return None
    left = sorted(shares)[dropped_count(part, len(shares)):]
    return sum(left, Fraction(0)) / len(left)


def total_of(course, member, open_share):
    """The rounded total with the bonus in tenths, or None."""
    weights = 0
    points = Fraction(0)
    for part in course.parts:
        value = part_value(part, member, open_share, course.late_loss)
        if value is not None:
            weights += part.weight
            points += part.weight * value
    if weights == 0:
        return None
    return min(round_half_up(points / weights * 1000 + course.bonus * 10), FULL_TOTAL)


def format_table(rows):
    """The lines of a table; the first column stands at the left side."""
    widths = [max([len(row[c]) for row in rows]) for c in range(len(rows[0]))]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        for c in range(1, len(row)):
            cells.append(row[c].rjust(widths[c]))
        lines.append("  ".join(cells))
    return lines


class Average:
    """The mean of the grade points of the best results, and the credits that are passed."""

    def __init__(self, student):
        points = 0
        weight = 0
        self.name = student.name
        self.credits = 0
        for result in student.best_results().values():
            credits = result.course.credits
            weight += credits
            points += credits * result.grade.points
            if result.grade.points > 0:
                self.credits += credits
        self.points = Fraction(points, 10 * weight)

    def format(self):
        hundredths = round_half_up(self.points * 100)
        return f"{hundredths // 100}.{hundredths % 100:02}, {self.credits} credits"


# ---------------------------------------------------------------- the fields of the commands


def is_name(text):
    if len(text) > 12 or not "a" <= text[0] <= "z":
        return False
    return all(["a" <= char <= "z" or "0" <= char <= "9" for char in text])


def is_number(text):
    return text != "" and all(["0" <= char <= "9" for char in text])


def is_points(text):
    parts = text.split(".")
    if len(parts) == 1:
        return is_number(text)
    return len(parts) == 2 and is_number(parts[0]) and is_number(parts[1]) and len(parts[1]) == 1


def read_points(text):
    """Points in tenths."""
    if "." in text:
        return int(text.replace(".", ""))
    return 10 * int(text)


def is_good_field(form, text):
    if form == "WORDS":
        return True
    if form == "LATE":
        return text == "late"
    if form == "TOTAL":
        return text == "total"
    if form in RANGES:
        low, high = RANGES[form]
        return is_number(text) and low <= int(text) <= high
    if form in POINT_LIMITS:
        return is_points(text) and read_points(text) <= POINT_LIMITS[form]
    if form == "GRADE":
        return "A" <= text[0] <= "Z" and text[1:] in ("", "+", "-")
    return is_name(text)


def check_fields(forms, fields):
    open_end = len(forms) > 0 and forms[-1] == "WORDS"
    if len(fields) < len(forms) or len(fields) > len(forms) and not open_end:
        raise CommandError("wrong number of fields")
    for form, field in zip(forms, fields):
        if not is_good_field(form, field):
            raise CommandError(f"bad field {field}")


def format_mark(points, late):
    return format_points(points) + (" late" if late else "")


class SourceLine:
    def __init__(self, number, words):
        self.number = number
        self.words = words


# ---------------------------------------------------------------- the commands


class School:
    def __init__(self):
        self.output = []
        self.scale = [Grade("A", 90, 40), Grade("B", 80, 30), Grade("C", 70, 20),
                      Grade("D", 60, 10), Grade("F", 0, 0)]
        self.students = {}
        self.courses = {}
        self.terms = ["first"]

    # Helpers

    def courses_by_name(self):
        return [self.courses[name] for name in sorted(self.courses)]

    def check_known(self, forms, fields):
        """Check the students, courses and parts that the fields name."""
        course = None
        for i, form in enumerate(forms):
            field = fields[i]
            if form == "STUDENT" and field not in self.students:
                raise CommandError(f"no student {field}")
            if form == "COURSE":
                if field not in self.courses:
                    raise CommandError(f"no course {field}")
                course = self.courses[field]
            if form == "PART":
                part = course.find_part(field)
                if int(fields[i + 1]) > part.count:
                    raise CommandError(f"{course.name} has only {part.count} {part.name}")

    def grade_index(self, name):
        for i, grade in enumerate(self.scale):
            if grade.name == name:
                return i
        raise CommandError(f"no grade {name}")

    def grade_for(self, total):
        for grade in self.scale:
            if total >= 10 * grade.percent:
                return grade
        raise AssertionError("the scale ends with 0")

    def format_total(self, total):
        return f"{format_tenths(total)}% {self.grade_for(total).name}"

    def unmet_needs(self, student, course):
        """The names of the courses whose needed grade the student has not reached."""
        best = student.best_results()
        unmet = []
        for name in sorted(course.needs):
            needed = self.grade_index(course.needs[name])
            if name not in best or self.grade_index(best[name].grade.name) > needed:
                unmet.append(name)
        return unmet

    def courses_of(self, student_name):
        return [course for course in self.courses_by_name() if student_name in course.members]

    # Setting up

    def set_scale(self, block):
        if any([course.needs or course.results for course in self.courses.values()]):
            raise CommandError("grades are in use")
        scale = []
        for line in block:
            try:
                scale.append(self.read_grade(line.words, scale))
            except CommandError as error:
                raise LineError(line.number, str(error))
        if not scale or scale[-1].percent != 0:
            raise CommandError("no grade for 0")
        self.scale = scale

    def read_grade(self, fields, above):
        """Read a line of the scale that follows the grades above."""
        check_fields(SCALE_LINE, fields)
        name = fields[0]
        percent = int(fields[1])
        if name in [grade.name for grade in above]:
            raise CommandError(f"grade {name} is there twice")
        if above and percent >= above[-1].percent:
            raise CommandError(f"{percent} is not below {above[-1].percent}")
        return Grade(name, percent, read_points(fields[2]))

    def add_student(self, name, words):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = Student(name, " ".join(words))

    def add_course(self, name, credits, seats):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats)

    def set_part(self, course, part):
        if course.members:
            raise CommandError(f"{course.name} is running")
        if part.drop >= part.count:
            raise CommandError(f"nothing is left of {part.name}")
        parts = course.parts[:]
        names = [other.name for other in parts]
        if part.name in names:
            parts[names.index(part.name)] = part
        else:
            parts.append(part)
        weight = sum([other.weight for other in parts])
        if weight > FULL_WEIGHT:
            raise CommandError(f"weights of {course.name} come to {weight}")
        course.parts = parts

    def add_need(self, course, needed, grade_name):
        self.grade_index(grade_name)
        found = {needed.name}
        waiting = [needed.name]
        while waiting:
            for name in self.courses[waiting.pop()].needs:
                if name not in found:
                    found.add(name)
                    waiting.append(name)
        if course.name in found:
            raise CommandError(f"{course.name} would need itself")
        course.needs[needed.name] = grade_name

    def begin_term(self, name):
        for course in self.courses_by_name():
            if course.members:
                raise CommandError(f"{course.name} is running")
        if name in self.terms:
            raise CommandError(f"term {name} was there already")
        self.terms.append(name)
        for course in self.courses_by_name():
            while course.waiting and len(course.members) < course.seats:
                self.move_up(course)

    # People in courses

    def move_up(self, course):
        """Give a free seat to the first one who waits and may still take it."""
        while course.waiting and len(course.members) < course.seats:
            name = course.waiting.pop(0)
            try:
                self.check_needs_and_credits(self.students[name], course, None)
            except CommandError as error:
                self.output.append(f"{name} cannot move up into {course.name}: {error}")
                continue
            course.members[name] = Member()
            self.output.append(f"{name} moves up into {course.name}")
            return

    def check_needs_and_credits(self, student, course, left):
        """Check the needed grades and the credits; left is a course that the student
        is about to leave, or None."""
        name = student.name
        unmet = self.unmet_needs(student, course)
        if unmet:
            raise CommandError(f"{name} needs {unmet[0]} with {course.needs[unmet[0]]}")
        credits = course.credits + sum([other.credits for other in self.courses_of(name)
                                        if other is not left])
        if credits > MAX_CREDITS:
            raise CommandError(f"{name} would have {credits} credits")

    def check_enrol(self, student, course, left):
        name = student.name
        if course.weight() != FULL_WEIGHT:
            raise CommandError(f"weights of {course.name} come to {course.weight()}")
        if name in course.members:
            raise CommandError(f"{name} is in {course.name} already")
        if name in course.waiting:
            raise CommandError(f"{name} waits for {course.name} already")
        tries = len([result for result in student.results if result.course is course])
        if tries >= MOST_TRIES:
            raise CommandError(f"{name} had {course.name} {MOST_TRIES} times already")
        self.check_needs_and_credits(student, course, left)

    def join(self, name, course):
        """Put a student into the course or into its waiting line."""
        if len(course.members) < course.seats and not course.waiting:
            course.members[name] = Member()
            free = course.seats - len(course.members)
            self.output.append(f"{name} is in {course.name}, {free} seats free")
        else:
            course.waiting.append(name)
            self.output.append(f"{name} waits for {course.name} at place {len(course.waiting)}")

    def enrol(self, student, course):
        self.check_enrol(student, course, None)
        self.join(student.name, course)

    def leave(self, student, course):
        if student.name in course.waiting:
            course.waiting.remove(student.name)
            return
        course.check_member(student.name)
        del course.members[student.name]
        self.move_up(course)

    def change(self, student, old, new):
        old.check_member(student.name)
        if old is new:
            raise CommandError("both courses are the same")
        self.check_enrol(student, new, old)
        del old.members[student.name]
        self.join(student.name, new)
        self.move_up(old)

    # Marks

    def set_mark(self, course, part, k, student_name, points, late):
        course.check_member(student_name)
        if points > 10 * part.most:
            raise CommandError(f"{format_points(points)} is above {part.most}")
        member = course.members[student_name]
        piece = (part.name, k)
        if piece in member.marks:
            old_points = member.marks[piece]
            old_late = piece in member.late
            if old_points != points or old_late != late:
                self.output.append(f"{student_name}: {format_mark(points, late)} instead of "
                                   f"{format_mark(old_points, old_late)}")
        member.marks[piece] = points
        if late:
            member.late.add(piece)
        else:
            member.late.discard(piece)
        member.excused.discard(piece)

    def set_marks(self, course, part, k, block):
        for line in block:
            try:
                forms = MARK_LINE
                if len(line.words) == len(MARK_LINE) + 1:
                    forms = MARK_LINE + [OPTIONAL_FIELDS["mark"]]
                check_fields(forms, line.words)
                self.check_known(MARK_LINE, line.words)
                late = len(line.words) > len(MARK_LINE)
                points = read_points(line.words[1])
                self.set_mark(course, part, k, line.words[0], points, late)
            except CommandError as error:
                self.output.append(f"line {line.number}: {error}")

    def excuse(self, course, part, k, student_name):
        course.check_member(student_name)
        member = course.members[student_name]
        member.marks.pop((part.name, k), None)
        member.late.discard((part.name, k))
        member.excused.add((part.name, k))

    def show_missing(self, course):
        found = False
        for part in course.parts:
            for k in range(1, part.count + 1):
                names = [name for name in sorted(course.members)
                         if course.members[name].is_open(part, k)]
                if names:
                    self.output.append(f"{part.name} {k}: {', '.join(names)}")
                    found = True
        if not found:
            self.output.append("nothing is missing")

    def show_standing(self, student, course):
        course.check_member(student.name)
        member = course.members[student.name]
        for part in course.parts:
            value = part_value(part, member, None, course.late_loss)
            text = "-" if value is None else format_share(value) + "%"
            count = len([k for k in range(1, part.count + 1) if (part.name, k) in member.marks])
            line = (f"{part.name}: {text}, weight {part.weight}, "
                    f"{count} of {part.count}, {dropped_count(part, count)} dropped")
            late = len([k for k in range(1, part.count + 1) if (part.name, k) in member.late])
            if late > 0:
                line += f", {late} late"
            self.output.append(line)
        total = total_of(course, member, None)
        self.output.append("now: " + ("-" if total is None else self.format_total(total)))

    def show_target(self, student, course, grade_name):
        name = student.name
        course.check_member(name)
        member = course.members[name]
        needed = 10 * self.scale[self.grade_index(grade_name)].percent
        count = course.open_count(member)
        if count == 0:
            raise CommandError("no open marks")
        total = 0
        for percent in range(101):
            total = total_of(course, member, Fraction(percent, 100))
            if total >= needed:
                if percent == 0:
                    self.output.append(f"{name} has {grade_name} in any case")
                else:
                    self.output.append(f"{name} needs {percent}% in {count} open marks")
                return
        self.output.append(f"{name} cannot reach {grade_name}, at most {self.format_total(total)}")

    def show_sheet(self, course, by_total):
        self.check_not_empty(course)
        rows = [["student"] + [part.name for part in course.parts] + ["total", "grade"]]
        totals = []
        names = sorted(course.members)
        if by_total:
            names = self.sorted_by_total(course, names)
        for name in names:
            member = course.members[name]
            row = [name]
            for part in course.parts:
                row.append(format_share(part_value(part, member, None, course.late_loss)))
            total = total_of(course, member, None)
            if total is None:
                row += ["-", "-"]
            else:
                row += [format_tenths(total), self.grade_for(total).name]
                totals.append(total)
            rows.append(row)
        self.output += format_table(rows)
        self.output.append("mean " + (format_mean(totals) if totals else "-"))
        if course.waiting:
            self.output.append("waiting: " + ", ".join(course.waiting))

    def sorted_by_total(self, course, names):
        """The highest total first and those without one at the end; names stay in
        their order among equal ones."""
        keys = []
        for name in names:
            total = total_of(course, course.members[name], None)
            keys.append((1 if total is None else -total, name))
        return [name for key, name in sorted(keys)]

    def check_not_empty(self, course):
        if not course.members:
            raise CommandError(f"nobody is in {course.name}")

    def close(self, course):
        self.check_not_empty(course)
        for name in sorted(course.members):
            total = total_of(course, course.members[name], Fraction(0))
            if total is None:
                self.output.append(f"{name}: no result")
                continue
            grade = self.grade_for(total)
            result = Result(name, course, self.terms[-1], total, grade)
            self.students[name].results.append(result)
            course.results.append(result)
            self.output.append(f"{name}: {self.format_total(total)}")
        course.members = {}
        course.bonus = 0
        course.runs += 1

    # Reports

    def show_transcript(self, student):
        self.output.append(f"{student.name}, {student.full_name}")
        best = student.best_results()
        term = ""
        for result in student.results:
            if result.term != term:
                term = result.term
                self.output.append(f"term {term}")
            course = result.course
            note = "" if best[course.name] is result else ", does not count"
            self.output.append(f"  {course.name}, {course.credits} credits: "
                               f"{self.format_total(result.total)}{note}")
        current = [course.name for course in self.courses_of(student.name)]
        if current:
            self.output.append("now in " + ", ".join(current))
        if student.results:
            self.output.append(f"average {Average(student).format()}")
        else:
            self.output.append("no results")

    def show_rank(self):
        averages = [Average(student) for student in self.students.values() if student.results]
        averages.sort(key=lambda average: (-average.points, -average.credits, average.name))
        place = 0
        for i, average in enumerate(averages):
            before = averages[i - 1]
            if i == 0 or (before.points, before.credits) != (average.points, average.credits):
                place = i + 1
            self.output.append(f"{place}. {average.name} {average.format()}")
        if not averages:
            self.output.append("no results")

    def show_spread(self, course):
        if not course.results:
            raise CommandError(f"no results in {course.name}")
        for grade in self.scale:
            count = len([r for r in course.results if r.grade.name == grade.name])
            self.output.append(f"{grade.name}: {count} {'#' * count}".rstrip())

    def show_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for course in self.courses_by_name():
            count = len(course.results)
            passed = "-"
            mean = "-"
            if count > 0:
                good = len([result for result in course.results if result.grade.points > 0])
                passed = f"{100 * good // count}%"
                mean = format_mean([result.total for result in course.results])
            rows.append([course.name, str(course.credits), str(course.runs), str(count),
                         passed, mean])
        self.output += format_table(rows)

    def compare(self, first, second):
        first_totals = []
        second_totals = []
        for student in self.students.values():
            best = student.best_results()
            if first.name in best and second.name in best:
                first_totals.append(best[first.name].total)
                second_totals.append(best[second.name].total)
        if not first_totals:
            raise CommandError("nobody has both")
        pairs = list(zip(first_totals, second_totals))
        first_better = len([1 for a, b in pairs if a > b])
        second_better = len([1 for a, b in pairs if b > a])
        self.output.append(f"{len(pairs)} students, {first.name} {format_mean(first_totals)}, "
                           f"{second.name} {format_mean(second_totals)}")
        self.output.append(f"better in {first.name}: {first_better}, "
                           f"better in {second.name}: {second_better}")

    def show_plan(self, student, course):
        # The courses of the plan with those that have to be passed before.
        needs = {}
        waiting = [course.name]
        while waiting:
            name = waiting.pop()
            if name not in needs:
                needs[name] = self.unmet_needs(student, self.courses[name])
                waiting += needs[name]
        step = 0
        done = set()
        while len(done) < len(needs):
            step += 1
            ready = [name for name in sorted(needs)
                     if name not in done and all([other in done for other in needs[name]])]
            done.update(ready)
            self.output.append(f"step {step}: {', '.join(ready)}")

    # Choosing the command

    def run_course_command(self, command, course, fields):
        """Carry out a command whose first field is a course."""
        if command == "part":
            numbers = [int(field) for field in fields[2:]]
            self.set_part(course, Part(fields[1], numbers[0], numbers[1], numbers[2], numbers[3]))
        elif command == "need":
            self.add_need(course, self.courses[fields[1]], fields[2])
        elif command == "bonus":
            course.bonus = int(fields[1])
        elif command == "mark":
            part = course.find_part(fields[1])
            points = read_points(fields[4])
            self.set_mark(course, part, int(fields[2]), fields[3], points, len(fields) > 5)
        elif command == "excuse":
            self.excuse(course, course.find_part(fields[1]), int(fields[2]), fields[3])
        elif command == "missing":
            self.show_missing(course)
        elif command == "sheet":
            self.show_sheet(course, len(fields) > 1)
        elif command == "close":
            self.close(course)
        elif command == "late":
            course.late_loss = int(fields[1])
        elif command == "spread":
            self.show_spread(course)
        else:
            self.compare(course, self.courses[fields[1]])

    def run_student_command(self, command, student, fields):
        """Carry out a command whose first field is a student."""
        if command == "transcript":
            self.show_transcript(student)
            return
        course = self.courses[fields[1]]
        if command == "enrol":
            self.enrol(student, course)
        elif command == "leave":
            self.leave(student, course)
        elif command == "change":
            self.change(student, course, self.courses[fields[2]])
        elif command == "standing":
            self.show_standing(student, course)
        elif command == "target":
            self.show_target(student, course, fields[2])
        else:
            self.show_plan(student, course)

    def run_command(self, command, fields):
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        forms = FORMS[command]
        if command in OPTIONAL_FIELDS and len(fields) == len(forms) + 1:
            forms = forms + [OPTIONAL_FIELDS[command]]
        check_fields(forms, fields)
        self.check_known(forms, fields)
        if command == "student":
            self.add_student(fields[0], fields[1:])
        elif command == "course":
            self.add_course(fields[0], int(fields[1]), int(fields[2]))
        elif command == "term":
            self.begin_term(fields[0])
        elif command == "rank":
            self.show_rank()
        elif command == "courses":
            self.show_courses()
        elif forms[0] == "COURSE":
            self.run_course_command(command, self.courses[fields[0]], fields)
        else:
            self.run_student_command(command, self.students[fields[0]], fields)

    def run_block(self, command, fields, block, has_end):
        forms = FORMS[command]
        check_fields(forms, fields)
        if not has_end:
            raise CommandError(f"{command} without end")
        self.check_known(forms, fields)
        if command == "scale":
            self.set_scale(block)
        else:
            course = self.courses[fields[0]]
            self.set_marks(course, course.find_part(fields[1]), int(fields[2]), block)


def read_lines(text):
    """The lines that are not ignored."""
    lines = []
    for number, content in enumerate(text.split("\n"), 1):
        words = content.split()
        if words and not words[0].startswith("#"):
            lines.append(SourceLine(number, words))
    return lines


def main():
    school = School()
    lines = read_lines(sys.stdin.read())
    pos = 0
    while pos < len(lines):
        line = lines[pos]
        pos += 1
        command = line.words[0]
        try:
            if command in BLOCKS:
                start = pos
                while pos < len(lines) and lines[pos].words != ["end"]:
                    pos += 1
                block = lines[start:pos]
                has_end = pos < len(lines)
                pos += 1
                school.run_block(command, line.words[1:], block, has_end)
            else:
                school.run_command(command, line.words[1:])
        except LineError as error:
            school.output.append(f"line {error.line_number}: {error.message}")
        except CommandError as error:
            school.output.append(f"line {line.number}: {error}")
    for text in school.output:
        print(text)


main()
