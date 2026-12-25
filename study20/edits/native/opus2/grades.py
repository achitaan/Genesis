"""Keep the courses, marks and results of a school."""
import sys
from fractions import Fraction

MAX_CREDITS = 40
MAX_TRIES = 3


class CommandError(Exception):
    pass


class Grade:
    def __init__(self, name, percent, points):
        self.name = name
        self.percent = percent
        self.points = points  # in tenths


class Part:
    def __init__(self, name, weight, count, most, drop):
        self.name = name
        self.weight = weight
        self.count = count
        self.most = most
        self.drop = drop


class Mark:
    def __init__(self, points, is_late):
        self.points = points  # in tenths
        self.is_late = is_late

    def show(self):
        return show_points(self.points) + (" late" if self.is_late else "")


class Course:
    def __init__(self, name, credits, seats, title):
        self.name = name
        self.credits = credits
        self.seats = seats
        self.title = title
        self.parts = []
        self.needs = {}  # course name -> grade name
        self.bonus = 0
        self.late_loss = 0  # the percentage that late marks lose
        self.students = set()
        self.waiting = []
        self.marks = {}  # (part, piece, student) -> Mark
        self.excused = set()  # (part, piece, student)
        self.runs = 0

    def part(self, name):
        for part in self.parts:
            if part.name == name:
                return part
        return None

    def total_weight(self):
        return sum([p.weight for p in self.parts])

    def share(self, part, mark):
        """The share of a piece with this mark, a Fraction from 0 to 1."""
        percent = 100 - self.late_loss if mark.is_late else 100
        return Fraction(mark.points * percent, 1000 * part.most)

    def is_open(self, part, piece, student):
        key = (part.name, piece, student)
        return key not in self.marks and key not in self.excused

    def forget_student(self, student):
        self.students.discard(student)
        for key in [k for k in self.marks if k[2] == student]:
            del self.marks[key]
        for key in [k for k in self.excused if k[2] == student]:
            self.excused.remove(key)


class Result:
    def __init__(self, student, course, term, total, grade, points, credits):
        self.student = student
        self.course = course
        self.term = term
        self.total = total  # in tenths of a percent
        self.grade = grade
        self.points = points  # in tenths
        self.credits = credits


class PartScore:
    """How one student stands in one part."""

    def __init__(self, value, marked, late, dropped):
        self.value = value  # a Fraction from 0 to 1, or None
        self.marked = marked
        self.late = late
        self.dropped = dropped


def round_half_up(x):
    return (2 * x.numerator + x.denominator) // (2 * x.denominator)


def tenths(value):
    """A number of tenths with one digit after the point."""
    return f"{value // 10}.{value % 10}"


def show_points(value):
    if value % 10 == 0:
        return str(value // 10)
    return tenths(value)


def mean_tenths(totals):
    return tenths(round_half_up(Fraction(sum(totals), len(totals))))


def score_part(course, part, student, assumed):
    """Open pieces are left out, or get the share assumed if that is not None."""
    shares = []
    marked = 0
    late = 0
    for piece in range(1, part.count + 1):
        key = (part.name, piece, student)
        if key in course.excused:
            continue
        if key in course.marks:
            mark = course.marks[key]
            shares.append(course.share(part, mark))
            marked += 1
            if mark.is_late:
                late += 1
        elif assumed is not None:
            shares.append(assumed)
    if not shares:
        return PartScore(None, marked, late, 0)
    dropped = min(part.drop, len(shares) - 1)
    kept = sorted(shares)[dropped:]
    return PartScore(sum(kept, Fraction(0)) / len(kept), marked, late, dropped)


def total_of(course, student, assumed):
    """The rounded total in tenths of a percent, or None."""
    weighted = Fraction(0)
    weights = 0
    for part in course.parts:
        value = score_part(course, part, student, assumed).value
        if value is not None:
            weighted += part.weight * value
            weights += part.weight
    if weights == 0:
        return None
    total = weighted / weights * 100 + course.bonus
    return min(round_half_up(total * 10), 1000)


def format_table(rows):
    widths = [max([len(row[i]) for row in rows]) for i in range(len(rows[0]))]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        cells.extend([cell.rjust(width) for cell, width in zip(row[1:], widths[1:])])
        lines.append("  ".join(cells).rstrip(" "))
    return lines


class School:
    def __init__(self):
        self.scale = [Grade("A", 90, 40), Grade("B", 80, 30), Grade("C", 70, 20),
                      Grade("D", 60, 10), Grade("F", 0, 0)]
        self.students = {}  # name -> full name
        self.courses = {}
        self.results = []  # in the order in which they were given
        self.terms = ["first"]
        self.output = []

    def emit(self, line):
        self.output.append(line)

    # ------------------------------------------------------------ grades

    def grade_for(self, total):
        for grade in self.scale:
            if total >= 10 * grade.percent:
                return grade
        return self.scale[-1]

    def rank_of_grade(self, name):
        """The place of a grade in the scale, 0 being the best; -1 if unknown."""
        for i, grade in enumerate(self.scale):
            if grade.name == name:
                return i
        return -1

    def check_grade(self, name):
        if self.rank_of_grade(name) < 0:
            raise CommandError(f"no grade {name}")

    def best_results(self, student):
        """The best result of the student in each course."""
        best = {}
        for result in self.results:
            if result.student != student:
                continue
            if result.course not in best or result.total > best[result.course].total:
                best[result.course] = result
        return best

    def reaches(self, best, course, grade):
        if course not in best:
            return False
        return self.rank_of_grade(best[course].grade) <= self.rank_of_grade(grade)

    # ------------------------------------------------------------ setting up

    def read_grade(self, fields, grades):
        if len(fields) != 3:
            raise CommandError("wrong number of fields")
        name, percent_text, points_text = fields
        if not is_grade(name):
            raise CommandError(f"bad field {name}")
        percent = parse_integer(percent_text, 0, 100)
        if percent is None:
            raise CommandError(f"bad field {percent_text}")
        points = parse_points(points_text, 99)
        if points is None:
            raise CommandError(f"bad field {points_text}")
        if any([g.name == name for g in grades]):
            raise CommandError(f"grade {name} is there twice")
        if grades and percent >= grades[-1].percent:
            raise CommandError(f"{percent} is not below {grades[-1].percent}")
        return Grade(name, percent, points)

    def set_scale(self, start, block):
        if self.results or any([c.needs for c in self.courses.values()]):
            raise CommandError("grades are in use")
        grades = []
        for number, fields in block:
            try:
                grades.append(self.read_grade(fields, grades))
            except CommandError as error:
                self.emit(f"line {number}: {error}")
                return
        if not grades or grades[-1].percent != 0:
            self.emit(f"line {start}: no grade for 0")
            return
        self.scale = grades

    def add_student(self, name, words):
        if name in self.students:
            raise CommandError(f"student {name} is there already")
        self.students[name] = " ".join(words)

    def add_course(self, name, credits, seats, words):
        if name in self.courses:
            raise CommandError(f"course {name} is there already")
        self.courses[name] = Course(name, credits, seats, " ".join(words))

    def add_part(self, course, name, weight, count, most, drop):
        if course.students:
            raise CommandError(f"{course.name} is running")
        if drop >= count:
            raise CommandError(f"nothing is left of {name}")
        total = weight + sum([p.weight for p in course.parts if p.name != name])
        if total > 100:
            raise CommandError(f"weights of {course.name} come to {total}")
        new = Part(name, weight, count, most, drop)
        for i, part in enumerate(course.parts):
            if part.name == name:
                course.parts[i] = new
                return
        course.parts.append(new)

    def depends_on(self, start, wanted):
        """Whether the course start needs the course wanted, directly or not."""
        stack = [start]
        seen = set()
        while stack:
            name = stack.pop()
            if name == wanted:
                return True
            if name not in seen:
                seen.add(name)
                stack.extend(self.courses[name].needs)
        return False

    def add_need(self, course, other, grade):
        self.check_grade(grade)
        if self.depends_on(other.name, course.name):
            raise CommandError(f"{course.name} would need itself")
        course.needs[other.name] = grade

    def new_term(self, name):
        for course_name in sorted(self.courses):
            if self.courses[course_name].students:
                raise CommandError(f"{course_name} is running")
        if name in self.terms:
            raise CommandError(f"term {name} was there already")
        self.terms.append(name)
        for course_name in sorted(self.courses):
            self.move_up(self.courses[course_name])

    def move_up(self, course):
        """Give the free seats to those who wait and can still take the course."""
        while course.waiting and len(course.students) < course.seats:
            student = course.waiting.pop(0)
            try:
                self.check_needs(student, course)
                self.check_credits(student, course, "")
            except CommandError as error:
                self.emit(f"{student} cannot move up into {course.name}: {error}")
                continue
            course.students.add(student)
            self.emit(f"{student} moves up into {course.name}")

    # ------------------------------------------------------------ people in courses

    def courses_of(self, student):
        return [name for name in sorted(self.courses) if student in self.courses[name].students]

    def check_needs(self, student, course):
        best = self.best_results(student)
        for other in sorted(course.needs):
            grade = course.needs[other]
            if not self.reaches(best, other, grade):
                raise CommandError(f"{student} needs {other} with {grade}")

    def check_credits(self, student, course, left):
        """Check the credits with this course, not counting the one named left."""
        credits = course.credits + sum([self.courses[n].credits for n in self.courses_of(student)
                                        if n != left])
        if credits > MAX_CREDITS:
            raise CommandError(f"{student} would have {credits} credits")

    def check_enrol(self, student, course, left):
        """All errors of enrol, for a student who leaves the course named left."""
        weight = course.total_weight()
        if weight != 100:
            raise CommandError(f"weights of {course.name} come to {weight}")
        if student in course.students:
            raise CommandError(f"{student} is in {course.name} already")
        if student in course.waiting:
            raise CommandError(f"{student} waits for {course.name} already")
        tries = len([r for r in self.results if r.student == student and r.course == course.name])
        if tries >= MAX_TRIES:
            raise CommandError(f"{student} had {course.name} {tries} times already")
        self.check_needs(student, course)
        self.check_credits(student, course, left)

    def enrol(self, student, course):
        self.check_enrol(student, course, "")
        self.take_place(student, course)

    def take_place(self, student, course):
        """Put a student into a course or its waiting line."""
        if len(course.students) < course.seats and not course.waiting:
            course.students.add(student)
            free = course.seats - len(course.students)
            self.emit(f"{student} is in {course.name}, {free} seats free")
        else:
            course.waiting.append(student)
            self.emit(f"{student} waits for {course.name} at place {len(course.waiting)}")

    def leave(self, student, course):
        if student in course.students:
            course.forget_student(student)
            self.move_up(course)
        elif student in course.waiting:
            course.waiting.remove(student)
        else:
            raise CommandError(f"{student} is not in {course.name}")

    def change(self, student, old, new):
        self.check_member(student, old)
        if old is new:
            raise CommandError("both courses are the same")
        self.check_enrol(student, new, old.name)
        old.forget_student(student)
        self.take_place(student, new)
        self.move_up(old)

    def check_member(self, student, course):
        if student not in course.students:
            raise CommandError(f"{student} is not in {course.name}")

    # ------------------------------------------------------------ marks

    def find_piece(self, course, part_name, piece):
        part = course.part(part_name)
        if part is None:
            raise CommandError(f"{course.name} has no part {part_name}")
        if piece > part.count:
            raise CommandError(f"{course.name} has only {part.count} {part_name}")
        return part

    def mark(self, course, part, piece, student, mark):
        self.check_member(student, course)
        if mark.points > 10 * part.most:
            raise CommandError(f"{show_points(mark.points)} is above {part.most}")
        key = (part.name, piece, student)
        if key in course.marks:
            old = course.marks[key]
            if old.points != mark.points or old.is_late != mark.is_late:
                self.emit(f"{student}: {mark.show()} instead of {old.show()}")
        course.marks[key] = mark
        course.excused.discard(key)

    def mark_block(self, course, part, piece, block):
        for number, fields in block:
            try:
                if len(fields) != 2 and len(fields) != 3:
                    raise CommandError("wrong number of fields")
                student = fields[0]
                text = fields[1]
                is_late = len(fields) == 3
                if not is_name(student):
                    raise CommandError(f"bad field {student}")
                points = parse_points(text, 10000)
                if points is None:
                    raise CommandError(f"bad field {text}")
                if is_late and fields[2] != "late":
                    raise CommandError(f"bad field {fields[2]}")
                self.find_student(student)
                self.mark(course, part, piece, student, Mark(points, is_late))
            except CommandError as error:
                self.emit(f"line {number}: {error}")

    def excuse(self, course, part, piece, student):
        self.check_member(student, course)
        key = (part.name, piece, student)
        course.marks.pop(key, None)
        course.excused.add(key)

    def missing(self, course):
        found = False
        students = sorted(course.students)
        for part in course.parts:
            for piece in range(1, part.count + 1):
                names = [s for s in students if course.is_open(part, piece, s)]
                if names:
                    found = True
                    self.emit(f"{part.name} {piece}: {', '.join(names)}")
        if not found:
            self.emit("nothing is missing")

    # ------------------------------------------------------------ totals

    def standing(self, student, course):
        self.check_member(student, course)
        for part in course.parts:
            score = score_part(course, part, student, None)
            value = "-"
            if score.value is not None:
                value = tenths(round_half_up(score.value * 1000)) + "%"
            late = f", {score.late} late" if score.late > 0 else ""
            self.emit(f"{part.name}: {value}, weight {part.weight}, "
                      f"{score.marked} of {part.count}, {score.dropped} dropped{late}")
        total = total_of(course, student, None)
        if total is None:
            self.emit("now: -")
        else:
            self.emit(f"now: {tenths(total)}% {self.grade_for(total).name}")

    def target(self, student, course, grade):
        self.check_member(student, course)
        self.check_grade(grade)
        open_pieces = sum([1 for part in course.parts for piece in range(1, part.count + 1)
                           if course.is_open(part, piece, student)])
        if open_pieces == 0:
            raise CommandError("no open marks")
        wanted = self.rank_of_grade(grade)
        total = 0
        for percent in range(101):
            total = total_of(course, student, Fraction(percent, 100))
            if self.rank_of_grade(self.grade_for(total).name) <= wanted:
                if percent == 0:
                    self.emit(f"{student} has {grade} in any case")
                else:
                    self.emit(f"{student} needs {percent}% in {open_pieces} open marks")
                return
        self.emit(f"{student} cannot reach {grade}, at most {tenths(total)}% "
                  f"{self.grade_for(total).name}")

    def sheet(self, course, by_total):
        if not course.students:
            raise CommandError(f"nobody is in {course.name}")
        header = ["student"] + [p.name for p in course.parts] + ["total", "grade"]
        rows = [header]
        totals = []
        order = []
        for student in course.students:
            total = total_of(course, student, None)
            # Those without a total come after a total of 0.
            place = 1 if total is None else -total
            order.append((place if by_total else 0, student))
        for _, student in sorted(order):
            row = [student]
            for part in course.parts:
                value = score_part(course, part, student, None).value
                row.append("-" if value is None else tenths(round_half_up(value * 1000)))
            total = total_of(course, student, None)
            if total is None:
                row.extend(["-", "-"])
            else:
                totals.append(total)
                row.extend([tenths(total), self.grade_for(total).name])
            rows.append(row)
        for line in format_table(rows):
            self.emit(line)
        self.emit(f"mean {mean_tenths(totals)}" if totals else "mean -")
        if course.waiting:
            self.emit("waiting: " + ", ".join(course.waiting))

    def close(self, course):
        if not course.students:
            raise CommandError(f"nobody is in {course.name}")
        for student in sorted(course.students):
            total = total_of(course, student, Fraction(0))
            if total is None:
                self.emit(f"{student}: no result")
                continue
            grade = self.grade_for(total)
            self.results.append(Result(student, course.name, self.terms[-1], total,
                                       grade.name, grade.points, course.credits))
            self.emit(f"{student}: {tenths(total)}% {grade.name}")
        course.students = set()
        course.marks = {}
        course.excused = set()
        course.bonus = 0
        course.runs += 1

    # ------------------------------------------------------------ reports

    def average(self, student):
        """(mean grade points as a Fraction, credits that are passed)."""
        best = self.best_results(student).values()
        weighted = sum([r.points * r.credits for r in best])
        credits = sum([r.credits for r in best])
        passed = sum([r.credits for r in best if r.points > 0])
        return Fraction(weighted, 10 * credits), passed

    def format_average(self, mean):
        hundredths = round_half_up(mean * 100)
        return f"{hundredths // 100}.{hundredths % 100:02d}"

    def transcript(self, student):
        self.emit(f"{student}, {self.students[student]}")
        own = [r for r in self.results if r.student == student]
        best = self.best_results(student)
        for term in self.terms:
            in_term = [r for r in own if r.term == term]
            if in_term:
                self.emit(f"term {term}")
            for result in in_term:
                line = (f"  {result.course}, {result.credits} credits: "
                        f"{tenths(result.total)}% {result.grade}")
                if best[result.course] is not result:
                    line += ", does not count"
                self.emit(line)
        current = self.courses_of(student)
        if current:
            self.emit("now in " + ", ".join(current))
        if not own:
            self.emit("no results")
            return
        mean, passed = self.average(student)
        self.emit(f"average {self.format_average(mean)}, {passed} credits")

    def rank(self):
        standings = []
        for student in sorted({r.student for r in self.results}):
            mean, passed = self.average(student)
            standings.append((-mean, -passed, student))
        standings.sort()
        place = 1
        for i, (mean, passed, student) in enumerate(standings):
            if i > 0 and (mean, passed) != (standings[i - 1][0], standings[i - 1][1]):
                place = i + 1
            self.emit(f"{place}. {student} {self.format_average(-mean)}, {-passed} credits")
        if not standings:
            self.emit("no results")

    def spread(self, course):
        grades = [r.grade for r in self.results if r.course == course.name]
        if not grades:
            raise CommandError(f"no results in {course.name}")
        for grade in self.scale:
            count = grades.count(grade.name)
            marks = " " + "#" * count if count else ""
            self.emit(f"{grade.name}: {count}{marks}")

    def list_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for name in sorted(self.courses):
            course = self.courses[name]
            results = [r for r in self.results if r.course == name]
            passed = "-"
            mean = "-"
            if results:
                good = len([r for r in results if r.points > 0])
                passed = f"{good * 100 // len(results)}%"
                mean = mean_tenths([r.total for r in results])
            rows.append([name, str(course.credits), str(course.runs), str(len(results)),
                         passed, mean])
        for line in format_table(rows):
            self.emit(line)

    def compare(self, first, second):
        pairs = []
        for student in self.students:
            best = self.best_results(student)
            if first.name in best and second.name in best:
                pairs.append((best[first.name].total, best[second.name].total))
        if not pairs:
            raise CommandError("nobody has both")
        self.emit(f"{len(pairs)} students, {first.name} {mean_tenths([p[0] for p in pairs])}, "
                  f"{second.name} {mean_tenths([p[1] for p in pairs])}")
        better_first = len([p for p in pairs if p[0] > p[1]])
        better_second = len([p for p in pairs if p[1] > p[0]])
        self.emit(f"better in {first.name}: {better_first}, "
                  f"better in {second.name}: {better_second}")

    def plan(self, student, course):
        best = self.best_results(student)
        unmet = {}  # course in the plan -> the needs that are not reached
        stack = [course.name]
        while stack:
            name = stack.pop()
            if name in unmet:
                continue
            needs = self.courses[name].needs
            unmet[name] = [other for other in needs if not self.reaches(best, other, needs[other])]
            stack.extend(unmet[name])
        steps = {}
        stack = [course.name]
        stack.extend(unmet)
        while stack:
            name = stack[-1]
            if name in steps:
                stack.pop()
                continue
            if not unmet[name]:
                steps[name] = 1
                stack.pop()
                continue
            before = [other for other in self.courses[name].needs if other in unmet]
            waiting = [other for other in before if other not in steps]
            if waiting:
                stack.extend(waiting)
            else:
                steps[name] = 1 + max([steps[other] for other in before])
                stack.pop()
        for step in range(1, max(steps.values()) + 1):
            names = sorted([name for name in steps if steps[name] == step])
            self.emit(f"step {step}: {', '.join(names)}")

    # ------------------------------------------------------------ commands

    def find_student(self, name):
        if name not in self.students:
            raise CommandError(f"no student {name}")

    def find_course(self, name):
        if name not in self.courses:
            raise CommandError(f"no course {name}")
        return self.courses[name]

    def run_command(self, command, args, start, block):
        if command == "scale":
            self.set_scale(start, block)
        elif command == "student":
            self.add_student(args[0], args[1:])
        elif command == "course":
            self.add_course(args[0], int(args[1]), int(args[2]), args[3:])
        elif command == "part":
            course = self.find_course(args[0])
            self.add_part(course, args[1], int(args[2]), int(args[3]), int(args[4]), int(args[5]))
        elif command == "need":
            course = self.find_course(args[0])
            self.add_need(course, self.find_course(args[1]), args[2])
        elif command == "bonus":
            self.find_course(args[0]).bonus = int(args[1])
        elif command == "late":
            self.find_course(args[0]).late_loss = int(args[1])
        elif command == "term":
            self.new_term(args[0])
        elif command == "enrol" or command == "leave" or command == "standing":
            self.find_student(args[0])
            course = self.find_course(args[1])
            if command == "enrol":
                self.enrol(args[0], course)
            elif command == "leave":
                self.leave(args[0], course)
            else:
                self.standing(args[0], course)
        elif command == "change":
            self.find_student(args[0])
            old = self.find_course(args[1])
            self.change(args[0], old, self.find_course(args[2]))
        elif command == "mark" or command == "excuse":
            course = self.find_course(args[0])
            piece = int(args[2])
            part = self.find_piece(course, args[1], piece)
            self.find_student(args[3])
            if command == "mark":
                mark = Mark(parse_points(args[4], 10000), len(args) > 5)
                self.mark(course, part, piece, args[3], mark)
            else:
                self.excuse(course, part, piece, args[3])
        elif command == "marks":
            course = self.find_course(args[0])
            piece = int(args[2])
            part = self.find_piece(course, args[1], piece)
            self.mark_block(course, part, piece, block)
        elif command == "missing":
            self.missing(self.find_course(args[0]))
        elif command == "target":
            self.find_student(args[0])
            self.target(args[0], self.find_course(args[1]), args[2])
        elif command == "sheet":
            self.sheet(self.find_course(args[0]), len(args) > 1)
        elif command == "close":
            self.close(self.find_course(args[0]))
        elif command == "transcript":
            self.find_student(args[0])
            self.transcript(args[0])
        elif command == "rank":
            self.rank()
        elif command == "spread":
            self.spread(self.find_course(args[0]))
        elif command == "courses":
            self.list_courses()
        elif command == "compare":
            first = self.find_course(args[0])
            self.compare(first, self.find_course(args[1]))
        else:
            self.find_student(args[0])
            self.plan(args[0], self.find_course(args[1]))


# ---------------------------------------------------------------- fields

# The fields of each command. A "words" field stands for one or more words.
FORMS = {
    "scale": [],
    "student": ["name", "words"],
    "course": ["name", "credits", "seats", "words"],
    "part": ["name", "name", "weight", "count", "most", "drop"],
    "need": ["name", "name", "grade"],
    "bonus": ["name", "bonus"],
    "late": ["name", "loss"],
    "term": ["name"],
    "enrol": ["name", "name"],
    "leave": ["name", "name"],
    "change": ["name", "name", "name"],
    "mark": ["name", "name", "piece", "name", "points"],
    "marks": ["name", "name", "piece"],
    "excuse": ["name", "name", "piece", "name"],
    "missing": ["name"],
    "standing": ["name", "name"],
    "target": ["name", "name", "grade"],
    "sheet": ["name"],
    "close": ["name"],
    "transcript": ["name"],
    "rank": [],
    "spread": ["name"],
    "courses": [],
    "compare": ["name", "name"],
    "plan": ["name", "name"],
}
# A word that can stand behind the fields of a command.
OPTIONAL_WORDS = {"mark": "late", "sheet": "total"}
BLOCK_COMMANDS = ("scale", "marks")
RANGES = {"credits": (1, 30), "seats": (1, 500), "weight": (1, 100), "count": (1, 20),
          "most": (1, 1000), "drop": (0, 19), "bonus": (0, 20), "piece": (1, 20),
          "loss": (0, 100)}


def is_name(text):
    if len(text) > 12 or not "a" <= text[0] <= "z":
        return False
    return all(["a" <= c <= "z" or "0" <= c <= "9" for c in text])


def is_grade(text):
    if not "A" <= text[0] <= "Z":
        return False
    return len(text) == 1 or (len(text) == 2 and text[1] in "+-")


def parse_integer(text, low, high):
    if not text.isdigit() or len(text.lstrip("0")) > 7:
        return None
    value = int(text)
    if value < low or value > high:
        return None
    return value


def parse_points(text, highest):
    """Points in tenths, up to highest tenths, or None."""
    whole, point, digit = text.partition(".")
    if point and (len(digit) != 1 or not digit.isdigit()):
        return None
    number = parse_integer(whole, 0, highest)
    if number is None:
        return None
    value = 10 * number + (int(digit) if point else 0)
    return value if value <= highest else None


def is_valid(form, text):
    if form == "name":
        return is_name(text)
    if form == "grade":
        return is_grade(text)
    if form == "points":
        return parse_points(text, 10000) is not None
    if form == "words":
        return True
    low, high = RANGES[form]
    return parse_integer(text, low, high) is not None


def check_fields(command, args):
    if command not in FORMS:
        raise CommandError(f"unknown command {command}")
    forms = FORMS[command]
    open_ended = "words" in forms
    has_option = command in OPTIONAL_WORDS and len(args) == len(forms) + 1
    if len(args) < len(forms) or (len(args) > len(forms) and not open_ended and not has_option):
        raise CommandError("wrong number of fields")
    for form, text in zip(forms, args):
        if not is_valid(form, text):
            raise CommandError(f"bad field {text}")
    if has_option and args[-1] != OPTIONAL_WORDS[command]:
        raise CommandError(f"bad field {args[-1]}")


def read_block(lines, start):
    """The lines up to "end" as (number, fields), and the index behind them.

    The index is None if there is no "end".
    """
    block = []
    for i in range(start, len(lines)):
        fields = [f for f in lines[i].split(" ") if f]
        if not fields or fields[0].startswith("#"):
            continue
        if fields == ["end"]:
            return block, i + 1
        block.append((i + 1, fields))
    return block, None


def main():
    lines = sys.stdin.read().split("\n")
    school = School()
    i = 0
    while i < len(lines):
        number = i + 1
        fields = [f for f in lines[i].split(" ") if f]
        i += 1
        if not fields or fields[0].startswith("#"):
            continue
        command = fields[0]
        block = []
        end = i
        if command in BLOCK_COMMANDS:
            block, end = read_block(lines, i)
        try:
            check_fields(command, fields[1:])
            if end is None:
                raise CommandError(f"{command} without end")
            school.run_command(command, fields[1:], number, block)
        except CommandError as error:
            school.emit(f"line {number}: {error}")
        i = len(lines) if end is None else end
    if school.output:
        print("\n".join(school.output))


if __name__ == "__main__":
    main()
