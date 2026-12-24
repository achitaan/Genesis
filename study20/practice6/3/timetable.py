# Build a weekly school timetable by constraint search.
#
#   days Mon Tue Wed Thu Fri
#   periods 6
#   teacher Name [off=Mon,Fri] [max=N per day]
#   room Name kind
#   class Name size
#   seats Room N
#   lesson CLASS SUBJECT TEACHER COUNT [room=kind] [double]
#   fix CLASS SUBJECT Day Period

import sys
from collections import Counter


class InputError(Exception):
    pass


def positive(text, what):
    if not text.isdigit() or int(text) < 1:
        raise InputError("%s must be a positive whole number, not %r" % (what, text))
    return int(text)


class School:
    def __init__(self):
        self.days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
        self.periods = 6
        self.teachers = {}   # name -> (blocked days, daily max)
        self.rooms = {}      # name -> [kind, seats]
        self.classes = {}    # name -> size
        self.lessons = []    # dicts
        self.fixed = []

    def parse_line(self, words):
        cmd, args = words[0], words[1:]
        method = getattr(self, "do_" + cmd, None)
        if method is None:
            raise InputError("unknown keyword " + cmd)
        method(args)

    def do_days(self, args):
        if not args or len(set(args)) != len(args):
            raise InputError("days must be a list of distinct names")
        self.days = args

    def do_periods(self, args):
        if len(args) != 1 or positive(args[0], "periods") > 12:
            raise InputError("periods must be between 1 and 12")
        self.periods = int(args[0])

    def do_teacher(self, args):
        if not args:
            raise InputError("teacher needs a name")
        off, limit = set(), self.periods
        for opt in args[1:]:
            key, _, value = opt.partition("=")
            if key == "off":
                off = set(value.split(","))
                unknown = off.difference(self.days)
                if unknown:
                    raise InputError("unknown day " + ", ".join(sorted(unknown)))
            elif key == "max":
                limit = positive(value, "max")
            else:
                raise InputError("unknown teacher option " + opt)
        self.teachers[args[0]] = (off, limit)

    def do_room(self, args):
        if len(args) != 2:
            raise InputError("room needs a name and a kind")
        self.rooms[args[0]] = [args[1], 30]

    def do_seats(self, args):
        if len(args) != 2 or args[0] not in self.rooms:
            raise InputError("seats needs a known room and a number")
        self.rooms[args[0]][1] = positive(args[1], "seats")

    def do_class(self, args):
        if len(args) != 2:
            raise InputError("class needs a name and a size")
        self.classes[args[0]] = positive(args[1], "size")

    def do_lesson(self, args):
        if len(args) < 4:
            raise InputError("lesson needs CLASS SUBJECT TEACHER COUNT")
        group, subject, teacher, count = args[:4]
        if group not in self.classes:
            raise InputError("unknown class " + group)
        if teacher not in self.teachers:
            raise InputError("unknown teacher " + teacher)
        count = positive(count, "count")
        kind, length = "general", 1
        for opt in args[4:]:
            if opt == "double":
                length = 2
            elif opt.startswith("room="):
                kind = opt[5:]
            else:
                raise InputError("unknown lesson option " + opt)
        fitting = [name for name, (k, seats) in self.rooms.items()
                   if k == kind and seats >= self.classes[group]]
        if not fitting:
            raise InputError("no %s room seats class %s" % (kind, group))
        # try the smallest adequate room first
        fitting.sort(key=lambda name: (self.rooms[name][1], name))
        for n in range(count):
            self.lessons.append({
                "class": group, "subject": subject, "teacher": teacher,
                "length": length, "rooms": fitting,
            })

    def do_fix(self, args):
        if len(args) != 4:
            raise InputError("fix needs CLASS SUBJECT Day Period")
        group, subject, day, period = args
        if day not in self.days:
            raise InputError("unknown day " + day)
        period = positive(period, "period")
        if period > self.periods:
            raise InputError("there is no period %d" % period)
        self.fixed.append((group, subject, self.days.index(day), period - 1))


class Solver:
    """Backtracking with the most constrained lesson chosen first.

    Each resource (class, teacher, room) has one bit per weekly slot.
    """

    def __init__(self, school, node_limit=200_000):
        self.school = school
        self.busy = {}
        self.placed = [None] * len(school.lessons)
        self.per_day = Counter()      # (teacher, day) -> periods taught
        self.subject_day = set()      # (class, subject, day)
        self.nodes = 0
        self.node_limit = node_limit

    def mask(self, day, period, length):
        return ((1 << length) - 1) << (day * self.school.periods + period)

    def options(self, index):
        lesson = self.school.lessons[index]
        off, limit = self.school.teachers[lesson["teacher"]]
        length = lesson["length"]
        taken = (self.busy.get(("c", lesson["class"]), 0)
                 | self.busy.get(("t", lesson["teacher"]), 0))
        for day, name in enumerate(self.school.days):
            if name in off:
                continue
            if self.per_day[lesson["teacher"], day] + length > limit:
                continue
            if (lesson["class"], lesson["subject"], day) in self.subject_day:
                continue
            for period in range(self.school.periods - length + 1):
                bits = self.mask(day, period, length)
                if taken & bits:
                    continue
                for room in lesson["rooms"]:
                    if not self.busy.get(("r", room), 0) & bits:
                        yield day, period, room
                        break

    def apply(self, index, day, period, room, sign):
        lesson = self.school.lessons[index]
        bits = self.mask(day, period, lesson["length"])
        for key in (("c", lesson["class"]), ("t", lesson["teacher"]), ("r", room)):
            self.busy[key] = self.busy.get(key, 0) ^ bits
        self.per_day[lesson["teacher"], day] += sign * lesson["length"]
        tag = (lesson["class"], lesson["subject"], day)
        if sign > 0:
            self.subject_day.add(tag)
            self.placed[index] = (day, period, room)
        else:
            self.subject_day.discard(tag)
            self.placed[index] = None

    def pin(self):
        problems = []
        for group, subject, day, period in self.school.fixed:
            for i, lesson in enumerate(self.school.lessons):
                if (lesson["class"], lesson["subject"]) != (group, subject):
                    continue
                if self.placed[i] is not None:
                    continue
                spot = next((o for o in self.options(i) if o[:2] == (day, period)), None)
                if spot:
                    self.apply(i, *spot, sign=1)
                else:
                    problems.append("cannot fix %s %s at %s period %d"
                                    % (group, subject, self.school.days[day], period + 1))
                break
            else:
                problems.append("nothing left to fix for %s %s" % (group, subject))
        return problems

    def solve(self):
        best_index, best = None, None
        for i, spot in enumerate(self.placed):
            if spot is not None:
                continue
            choices = list(self.options(i))
            if best is None or len(choices) < len(best):
                best_index, best = i, choices
                if not choices:
                    return False
        if best_index is None:
            return True
        # spread lessons across the week: prefer the class's lightest day
        group = self.school.lessons[best_index]["class"]
        load = self.busy.get(("c", group), 0)
        width = self.school.periods
        best.sort(key=lambda o: (bin(load >> (o[0] * width) & ((1 << width) - 1)).count("1"),
                                 o[1], o[0]))
        for choice in best:
            self.nodes += 1
            if self.nodes > self.node_limit:
                raise TimeoutError
            self.apply(best_index, *choice, sign=1)
            if self.solve():
                return True
            self.apply(best_index, *choice, sign=-1)
        return False


def overload_report(school):
    """Cheap necessary conditions, so hopeless inputs get a clear reason."""
    reasons = []
    week = len(school.days) * school.periods
    by_class, by_teacher = Counter(), Counter()
    for lesson in school.lessons:
        by_class[lesson["class"]] += lesson["length"]
        by_teacher[lesson["teacher"]] += lesson["length"]
    for name, total in sorted(by_class.items()):
        if total > week:
            reasons.append("class %s needs %d periods, week has %d" % (name, total, week))
    for name, total in sorted(by_teacher.items()):
        off, limit = school.teachers[name]
        room = (len(school.days) - len(off)) * min(limit, school.periods)
        if total > room:
            reasons.append("teacher %s is asked for %d periods but has %d" % (name, total, room))
    return reasons


def grid(school, solver, group):
    cells = [["." for _ in school.days] for _ in range(school.periods)]
    for i, lesson in enumerate(school.lessons):
        if lesson["class"] != group:
            continue
        day, period, room = solver.placed[i]
        for offset in range(lesson["length"]):
            cells[period + offset][day] = "%s/%s" % (lesson["subject"], room)
    width = max([len(c) for row in cells for c in row] + [len(d) for d in school.days])
    lines = ["Class %s (%d pupils)" % (group, school.classes[group])]
    lines.append("   " + " ".join(d.ljust(width) for d in school.days).rstrip())
    for number, row in enumerate(cells, 1):
        lines.append("%2d " % number + " ".join(c.ljust(width) for c in row).rstrip())
    return "\n".join(lines)


def teacher_summary(school, solver):
    for name in sorted(school.teachers):
        daily = [solver.per_day[name, d] for d in range(len(school.days))]
        if not sum(daily):
            continue
        yield "%-8s %2d periods  %s" % (
            name, sum(daily),
            " ".join("%s:%d" % pair for pair in zip(school.days, daily)))


def main():
    school = School()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            school.parse_line(words)
        except InputError as err:
            print("input line %d: %s" % (number, err))
    if not school.lessons:
        print("no lessons to schedule")
        return
    reasons = overload_report(school)
    if reasons:
        print("Impossible:")
        for reason in reasons:
            print("  " + reason)
        return
    solver = Solver(school)
    for problem in solver.pin():
        print("warning: " + problem)
    try:
        found = solver.solve()
    except TimeoutError:
        print("gave up after %d placements" % solver.node_limit)
        return
    if not found:
        print("no timetable satisfies every constraint")
        return
    print("Scheduled %d lessons (%d placements tried)\n" % (len(school.lessons), solver.nodes))
    for group in sorted({lesson["class"] for lesson in school.lessons}):
        print(grid(school, solver, group))
        print()
    for row in teacher_summary(school, solver):
        print(row)


if __name__ == "__main__":
    main()
