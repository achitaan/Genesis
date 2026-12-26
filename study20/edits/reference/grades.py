from fractions import Fraction as F
import re
import sys


class Bad(Exception):
    def __init__(self, text, line=None):
        super().__init__(text)
        self.text, self.line = text, line


def num(low, high):
    def check(field):
        if not (field.isdigit() and low <= int(field) <= high):
            raise ValueError
        return int(field)
    return check


def word(*choices):
    def check(field):
        if field not in choices:
            raise ValueError
        return field
    return check


def fields_of(form, rest):
    """form: list of checkers; a list in the last place means one or more; None: anything."""
    least = len(form)
    if form and isinstance(form[-1], tuple):
        checker, low, high = form[-1]
        if not least - 1 + low <= len(rest) <= least - 1 + high:
            raise Bad("wrong number of fields")
        checks = form[:-1] + [checker] * (len(rest) - least + 1)
    else:
        if len(rest) != least:
            raise Bad("wrong number of fields")
        checks = form
    out = []
    for check, field in zip(checks, rest):
        try:
            out.append(check(field))
        except ValueError:
            raise Bad("bad field " + field) from None
    return out


def drive(forms, blocks, texts, app):
    """forms: word -> form; blocks: words with a block; texts: words whose handler gets (line, column)."""
    lines = sys.stdin.read().split("\n")
    out = []
    app.out = out
    at = 0
    while at < len(lines):
        number, line = at + 1, lines[at]
        at += 1
        words = line.split()
        if not words or words[0][0] == "#":
            continue
        name = words[0]
        block, closed = [], False
        if name in blocks:
            while at < len(lines):
                inner = lines[at].split()
                at += 1
                if inner == ["end"]:
                    closed = True
                    break
                if inner and inner[0][0] != "#":
                    block.append((at, inner))
        mark = len(out)
        try:
            if name in texts:
                if len(words) == 1:
                    raise Bad("wrong number of fields")
                getattr(app, "do_" + name)(line.rstrip(), line.index(name) + len(name))
                continue
            if name not in forms:
                raise Bad("unknown command " + name)
            args = fields_of(forms[name], words[1:])
            if name in blocks:
                if not closed:
                    raise Bad(name + " without end")
                args.append(block)
            app.line = number
            getattr(app, "do_" + name)(*args)
        except Bad as bad:
            del out[mark:]
            out.append("line %d: %s" % (bad.line or number, bad.text))
    if out:
        sys.stdout.write("\n".join(out) + "\n")


def name(field):
    if not re.fullmatch("[a-z][a-z0-9]{0,11}", field):
        raise ValueError
    return field


def grade(field):
    if not re.fullmatch("[A-Z][+-]?", field):
        raise ValueError
    return field


def amount(high):
    def check(field):
        if not re.fullmatch(r"[0-9]+(\.[0-9])?", field) or F(field) > high:
            raise ValueError
        return F(field)
    return check


def anything(field):
    return field


def one_word(word):
    def check(field):
        if field != word:
            raise ValueError
        return field
    return check


def half_up(x, digits):
    """x as text with so many digits after the point, halves up"""
    n = (2 * x * 10 ** digits + 1) // 2
    return "%d.%0*d" % (n // 10 ** digits, digits, n % 10 ** digits)


def percent(tenths):
    return "%d.%d%%" % divmod(tenths, 10)


def plain(x):
    return str(x) if x.denominator == 1 else half_up(x, 1)


class Mark:
    def __init__(self, points, late):
        self.points, self.late = points, late

    def text(self):
        return plain(self.points) + " late" * self.late

    def share(self, most, off):
        """The share of a piece; off is what percentage a late one loses."""
        return self.points / most * F(100 - off * self.late, 100)


class Part:
    def __init__(self, title, weight, count, most, drop):
        self.title, self.weight, self.count, self.most, self.drop = title, weight, count, most, drop


class Course:
    def __init__(self, title, credits, seats, text):
        self.title, self.credits, self.seats, self.text = title, credits, seats, text
        self.parts, self.needs, self.bonus, self.runs, self.off = {}, {}, 0, 0, 0
        self.inside, self.waiting = {}, []          # inside: student -> {(part, n): Mark or None if excused}


class Record:
    def __init__(self, term, course, tenths, mark, points):
        self.term, self.course, self.credits, self.tenths, self.grade, self.points = term, course.title, course.credits, tenths, mark, points


class App:
    def __init__(self):
        self.scale = [("A", 90, F(4)), ("B", 80, F(3)), ("C", 70, F(2)), ("D", 60, F(1)), ("F", 0, F(0))]
        self.students, self.courses, self.records = {}, {}, {}
        self.terms = ["first"]

    # ------------------------------------------------- help
    def student(self, s):
        if s not in self.students:
            raise Bad("no student " + s)

    def course(self, c):
        if c not in self.courses:
            raise Bad("no course " + c)
        return self.courses[c]

    def level(self, g):
        for k, row in enumerate(self.scale):
            if row[0] == g:
                return k
        raise Bad("no grade " + g)

    def grade(self, tenths):
        return next(row for row in self.scale if tenths >= row[1] * 10)

    def inside(self, s, c):
        self.student(s)
        course = self.course(c)
        if s not in course.inside:
            raise Bad("%s is not in %s" % (s, c))
        return course

    def best(self, s, c):
        found = [r for r in self.records[s] if r.course == c]
        return max(found, key=lambda r: r.tenths) if found else None

    def reached(self, s, c, g):
        r = self.best(s, c)
        return r is not None and self.level(r.grade) <= self.level(g)

    @staticmethod
    def shares(course, marks, part, open_):
        """Shares of the pieces that count, and how many were dropped; open_ is the share of open ones or None."""
        got = []
        for n in range(1, part.count + 1):
            mark = marks.get((part.title, n))
            if mark:
                got.append(mark.share(part.most, course.off))
            elif (part.title, n) not in marks and open_ is not None:
                got.append(open_)
        drop = min(part.drop, max(len(got) - 1, 0))
        return sorted(got)[drop:], drop

    def total(self, course, marks, open_=None):
        top = weight = 0
        for part in course.parts.values():
            got, _ = self.shares(course, marks, part, open_)
            if got:
                top += part.weight * F(sum(got)) / len(got)
                weight += part.weight
        if not weight:
            return None
        return min(1000, int((2 * (F(top) / weight * 1000 + course.bonus * 10) + 1) // 2))

    def table(self, rows):
        wide = [max(map(len, c)) for c in zip(*rows)]
        self.out += ["  ".join([r[0].ljust(wide[0])] + [x.rjust(w) for x, w in zip(r[1:], wide[1:])]) for r in rows]

    # ------------------------------------------------- setting up
    def do_scale(self, block):
        if any(c.needs for c in self.courses.values()) or any(self.records.values()):
            raise Bad("grades are in use")
        rows = []
        for number, words in block:
            try:
                g, p, points = fields_of([grade, num(0, 100), amount(F(99, 10))], words)
            except Bad as bad:
                raise Bad(bad.text, number)
            if g in [r[0] for r in rows]:
                raise Bad("grade %s is there twice" % g, number)
            if rows and p >= rows[-1][1]:
                raise Bad("%d is not below %d" % (p, rows[-1][1]), number)
            rows.append((g, p, points))
        if not rows or rows[-1][1]:
            raise Bad("no grade for 0")
        self.scale = rows

    def do_student(self, s, *words):
        if s in self.students:
            raise Bad("student %s is there already" % s)
        self.students[s] = " ".join(words)
        self.records[s] = []

    def do_course(self, c, credits, seats, *words):
        if c in self.courses:
            raise Bad("course %s is there already" % c)
        self.courses[c] = Course(c, credits, seats, " ".join(words))

    def do_part(self, c, title, weight, count, most, drop):
        course = self.course(c)
        if course.inside:
            raise Bad("%s is running" % c)
        if drop >= count:
            raise Bad("nothing is left of " + title)
        weights = sum(p.weight for p in course.parts.values() if p.title != title) + weight
        if weights > 100:
            raise Bad("weights of %s come to %d" % (c, weights))
        course.parts[title] = Part(title, weight, count, most, drop)

    def do_need(self, a, b, g):
        course = self.course(a)
        self.course(b)
        self.level(g)
        stack, seen = [b], set()
        while stack:
            here = stack.pop()
            if here == a:
                raise Bad("%s would need itself" % a)
            if here not in seen:
                seen.add(here)
                stack += self.courses[here].needs
        course.needs[b] = g

    def do_bonus(self, c, n):
        self.course(c).bonus = n

    def do_late(self, c, n):
        self.course(c).off = n

    def do_term(self, title):
        for c in sorted(self.courses):
            if self.courses[c].inside:
                raise Bad("%s is running" % c)
        if title in self.terms:
            raise Bad("term %s was there already" % title)
        self.terms.append(title)
        for c in sorted(self.courses):
            self.move_up(self.courses[c])

    # ------------------------------------------------- people in courses
    def check_enrol(self, s, course, without=None):
        """The errors of enrol; without is a course that the student gives up for it."""
        c = course.title
        weights = sum(p.weight for p in course.parts.values())
        if weights != 100:
            raise Bad("weights of %s come to %d" % (c, weights))
        if s in course.inside:
            raise Bad("%s is in %s already" % (s, c))
        if s in course.waiting:
            raise Bad("%s waits for %s already" % (s, c))
        if sum(r.course == c for r in self.records[s]) >= TRIES:
            raise Bad("%s had %s %d times already" % (s, c, TRIES))
        self.check_ready(s, course, without)

    def check_ready(self, s, course, without=None):
        """The errors that can come up while somebody waits."""
        for b in sorted(course.needs):
            if not self.reached(s, b, course.needs[b]):
                raise Bad("%s needs %s with %s" % (s, b, course.needs[b]))
        credits = course.credits + sum(k.credits for k in self.courses.values() if s in k.inside and k is not without)
        if credits > 40:
            raise Bad("%s would have %d credits" % (s, credits))

    def do_enrol(self, s, c):
        self.student(s)
        self.course(c)
        self.check_enrol(s, self.courses[c])
        self.put_in(s, self.courses[c])

    def do_change(self, s, a, b):
        self.student(s)
        self.course(a)
        self.course(b)
        old = self.inside(s, a)
        if a == b:
            raise Bad("both courses are the same")
        self.check_enrol(s, self.courses[b], old)
        del old.inside[s]
        self.put_in(s, self.courses[b])
        self.move_up(old)

    def put_in(self, s, course):
        c = course.title
        if len(course.inside) < course.seats and not course.waiting:
            course.inside[s] = {}
            self.out.append("%s is in %s, %d seats free" % (s, c, course.seats - len(course.inside)))
        else:
            course.waiting.append(s)
            self.out.append("%s waits for %s at place %d" % (s, c, len(course.waiting)))

    def move_up(self, course):
        while course.waiting and len(course.inside) < course.seats:
            s = course.waiting.pop(0)
            try:
                self.check_ready(s, course)
            except Bad as bad:
                self.out.append("%s cannot move up into %s: %s" % (s, course.title, bad.text))
                continue
            course.inside[s] = {}
            self.out.append("%s moves up into %s" % (s, course.title))

    def do_leave(self, s, c):
        self.student(s)
        course = self.course(c)
        if s in course.waiting:
            course.waiting.remove(s)
            return
        self.inside(s, c)
        del course.inside[s]
        self.move_up(course)

    # ------------------------------------------------- marks
    def piece(self, c, title, n):
        course = self.course(c)
        if title not in course.parts:
            raise Bad("%s has no part %s" % (c, title))
        part = course.parts[title]
        if n > part.count:
            raise Bad("%s has only %d %s" % (c, part.count, title))
        return part

    def do_mark(self, c, title, n, s, points, late=None):
        part = self.piece(c, title, n)
        marks = self.inside(s, c).inside[s]
        if points > part.most:
            raise Bad("%s is above %d" % (plain(points), part.most))
        new, old = Mark(points, late is not None), marks.get((title, n))
        if old and old.text() != new.text():
            self.out.append("%s: %s instead of %s" % (s, new.text(), old.text()))
        marks[title, n] = new

    def do_marks(self, c, title, n, block):
        self.piece(c, title, n)
        for number, words in block:
            try:
                self.do_mark(c, title, n, *fields_of([name, amount(1000), LATE], words))
            except Bad as bad:
                self.out.append("line %d: %s" % (number, bad.text))

    def do_excuse(self, c, title, n, s):
        self.piece(c, title, n)
        self.inside(s, c).inside[s][title, n] = None

    def open_(self, course, s):
        return [(p.title, n) for p in course.parts.values() for n in range(1, p.count + 1) if (p.title, n) not in course.inside[s]]

    def do_missing(self, c):
        course = self.course(c)
        found = False
        for p in course.parts.values():
            for n in range(1, p.count + 1):
                who = [s for s in sorted(course.inside) if (p.title, n) not in course.inside[s]]
                if who:
                    found = True
                    self.out.append("%s %d: %s" % (p.title, n, ", ".join(who)))
        if not found:
            self.out.append("nothing is missing")

    def verdict(self, tenths):
        return "%s %s" % (percent(tenths), self.grade(tenths)[0])

    def do_standing(self, s, c):
        course = self.inside(s, c)
        marks = course.inside[s]
        for part in course.parts.values():
            got, dropped = self.shares(course, marks, part, None)
            mean = half_up(sum(got) / len(got) * 100, 1) + "%" if got else "-"
            late = sum(mark.late for (title, _), mark in marks.items() if mark and title == part.title)
            text = "%s: %s, weight %d, %d of %d, %d dropped" % (part.title, mean, part.weight, len(got) + dropped, part.count, dropped)
            self.out.append(text + (", %d late" % late if late else ""))
        now = self.total(course, marks)
        self.out.append("now: " + ("-" if now is None else self.verdict(now)))

    def do_target(self, s, c, g):
        course = self.inside(s, c)
        need = self.scale[self.level(g)][1] * 10
        marks, left = course.inside[s], len(self.open_(course, s))
        if not left:
            raise Bad("no open marks")
        for p in range(101):
            if self.total(course, marks, F(p, 100)) >= need:
                self.out.append("%s has %s in any case" % (s, g) if p == 0 else "%s needs %d%% in %d open marks" % (s, p, left))
                return
        self.out.append("%s cannot reach %s, at most %s" % (s, g, self.verdict(self.total(course, marks, F(1)))))

    def do_sheet(self, c, by=None):
        course = self.course(c)
        if not course.inside:
            raise Bad("nobody is in " + c)
        rows, totals = [["student"] + list(course.parts) + ["total", "grade"]], []
        order = sorted(course.inside)
        if by:
            ends = {s: self.total(course, course.inside[s]) for s in order}
            order.sort(key=lambda s: -1 if ends[s] is None else ends[s], reverse=True)
        for s in order:
            row = [s]
            for part in course.parts.values():
                got, _ = self.shares(course, course.inside[s], part, None)
                row.append(half_up(sum(got) / len(got) * 100, 1) if got else "-")
            now = self.total(course, course.inside[s])
            row += ["-", "-"] if now is None else [percent(now)[:-1], self.grade(now)[0]]
            totals += [] if now is None else [now]
            rows.append(row)
        self.table(rows)
        self.out.append("mean " + (half_up(F(sum(totals), 10 * len(totals)), 1) if totals else "-"))
        if course.waiting:
            self.out.append("waiting: " + ", ".join(course.waiting))

    def do_close(self, c):
        course = self.course(c)
        if not course.inside:
            raise Bad("nobody is in " + c)
        for s in sorted(course.inside):
            end = self.total(course, course.inside[s], F(0))
            if end is None:
                self.out.append("%s: no result" % s)
                continue
            g, _, points = self.grade(end)
            self.records[s].append(Record(self.terms[-1], course, end, g, points))
            self.out.append("%s: %s" % (s, self.verdict(end)))
        course.inside, course.bonus = {}, 0
        course.runs += 1

    # ------------------------------------------------- reports
    def average(self, s):
        """Mean of the points and the credits passed; None without results."""
        best = [self.best(s, c) for c in dict.fromkeys(r.course for r in self.records[s])]
        if not best:
            return None
        return F(sum(r.points * r.credits for r in best)) / sum(r.credits for r in best), sum(r.credits for r in best if r.points > 0)

    def do_transcript(self, s):
        self.student(s)
        self.out.append("%s, %s" % (s, self.students[s]))
        for t in self.terms:
            mine = [r for r in self.records[s] if r.term == t]
            if mine:
                self.out.append("term " + t)
                self.out += ["  %s, %d credits: %s %s%s" % (r.course, r.credits, percent(r.tenths), r.grade, "" if self.best(s, r.course) is r else ", does not count")
                             for r in mine]
        now = [c for c in sorted(self.courses) if s in self.courses[c].inside]
        if now:
            self.out.append("now in " + ", ".join(now))
        got = self.average(s)
        self.out.append("average %s, %d credits" % (half_up(got[0], 2), got[1]) if got else "no results")

    def do_rank(self):
        rows = sorted((-a[0], -a[1], s) for s in self.students for a in [self.average(s)] if a)
        for k, row in enumerate(rows):
            if k == 0 or row[:2] != rows[k - 1][:2]:
                place = k + 1
            self.out.append("%d. %s %s, %d credits" % (place, row[2], half_up(-row[0], 2), -row[1]))
        if not rows:
            self.out.append("no results")

    def results(self, c):
        return [r for s in self.records for r in self.records[s] if r.course == c]

    def do_spread(self, c):
        self.course(c)
        got = [r.grade for r in self.results(c)]
        if not got:
            raise Bad("no results in " + c)
        for g, _, _ in self.scale:
            n = got.count(g)
            self.out.append(("%s: %d %s" % (g, n, "#" * n)).rstrip())

    def do_courses(self):
        rows = [["course", "credits", "runs", "results", "passed", "mean"]]
        for c, course in sorted(self.courses.items()):
            got = self.results(c)
            passed = "%d%%" % (100 * sum(r.points > 0 for r in got) // len(got)) if got else "-"
            rows.append([c, str(course.credits), str(course.runs), str(len(got)), passed, half_up(F(sum(r.tenths for r in got), 10 * len(got)), 1) if got else "-"])
        self.table(rows)

    def do_compare(self, a, b):
        self.course(a)
        self.course(b)
        both = [(x.tenths, y.tenths) for s in self.students for x, y in [(self.best(s, a), self.best(s, b))] if x and y]
        if not both:
            raise Bad("nobody has both")
        means = [half_up(F(sum(t), 10 * len(both)), 1) for t in zip(*both)]
        self.out.append("%d students, %s %s, %s %s" % (len(both), a, means[0], b, means[1]))
        self.out.append("better in %s: %d, better in %s: %d" % (a, sum(x > y for x, y in both), b, sum(y > x for x, y in both)))

    def do_plan(self, s, c):
        self.student(s)
        self.course(c)
        step = {}

        def visit(title):
            if title not in step:
                course = self.courses[title]
                step[title] = 1 + max([visit(b) for b, g in course.needs.items() if not self.reached(s, b, g)], default=0)
            return step[title]
        for k in range(1, visit(c) + 1):
            self.out.append("step %d: %s" % (k, ", ".join(sorted(t for t in step if step[t] == k))))


TRIES = 3                                       # so many results in a course are enough
LATE = (one_word("late"), 0, 1)
FORMS = {
    "scale": [], "student": [name, (anything, 1, 999)], "course": [name, num(1, 30), num(1, 500), (anything, 1, 999)],
    "part": [name, name, num(1, 100), num(1, 20), num(1, 1000), num(0, 19)], "need": [name, name, grade], "bonus": [name, num(0, 20)], "late": [name, num(0, 100)], "term": [name],
    "enrol": [name, name], "change": [name, name, name], "leave": [name, name], "mark": [name, name, num(1, 20), name, amount(1000), LATE], "marks": [name, name, num(1, 20)],
    "excuse": [name, name, num(1, 20), name], "missing": [name], "standing": [name, name], "target": [name, name, grade], "sheet": [name, (one_word("total"), 0, 1)],
    "close": [name], "transcript": [name], "rank": [], "spread": [name], "courses": [], "compare": [name, name], "plan": [name, name]}

if __name__ == "__main__":
    drive(FORMS, ("scale", "marks"), (), App())
