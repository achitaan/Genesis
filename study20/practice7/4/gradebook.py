"""Term gradebook: weighted categories, late penalties, dropped scores, report cards."""

from __future__ import annotations

import statistics
import sys
import textwrap
from dataclasses import dataclass, field


LETTER_BANDS: tuple[tuple[float, str, float], ...] = (
    (93.0, "A", 4.0),
    (90.0, "A-", 3.7),
    (87.0, "B+", 3.3),
    (83.0, "B", 3.0),
    (80.0, "B-", 2.7),
    (77.0, "C+", 2.3),
    (73.0, "C", 2.0),
    (70.0, "C-", 1.7),
    (60.0, "D", 1.0),
    (0.0, "F", 0.0),
)


class GradebookError(ValueError):
    """A line that cannot be applied to the gradebook."""


@dataclass
class Category:
    name: str
    weight: float
    drop_lowest: int = 0


@dataclass
class Assignment:
    code: str
    category: str
    points: float
    due_day: int
    title: str


@dataclass
class Submission:
    score: float | None
    day: int
    excused: bool = False


@dataclass
class Student:
    sid: str
    name: str
    work: dict[str, Submission] = field(default_factory=dict)
    absences: int = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class CategoryResult:
    percent: float | None
    counted: int
    dropped: list[str]
    missing: list[str]


class Gradebook:
    def __init__(self) -> None:
        self.course = "Untitled course"
        self.late_rate = 0.0
        self.late_cap = 100.0
        self.categories: dict[str, Category] = {}
        self.assignments: dict[str, Assignment] = {}
        self.students: dict[str, Student] = {}

    def apply(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        handler = getattr(self, f"cmd_{command.lower()}", None)
        if handler is None:
            raise GradebookError(f"unknown command {command!r}")
        handler(rest.strip())

    def cmd_course(self, rest: str) -> None:
        if not rest:
            raise GradebookError("course needs a name")
        self.course = rest

    def cmd_late(self, rest: str) -> None:
        rate, cap = self._numbers(rest.split(), 2)
        if rate < 0 or not 0 <= cap <= 100:
            raise GradebookError("late policy out of range")
        self.late_rate, self.late_cap = rate, cap

    def cmd_category(self, rest: str) -> None:
        parts = rest.split()
        if len(parts) not in (2, 3):
            raise GradebookError("category NAME WEIGHT [DROP]")
        weight = self._numbers(parts[1:2], 1)[0]
        if weight <= 0:
            raise GradebookError("weight must be positive")
        drop = int(self._numbers(parts[2:], 1)[0]) if len(parts) == 3 else 0
        self.categories[parts[0]] = Category(parts[0], weight, drop)

    def cmd_assign(self, rest: str) -> None:
        parts = rest.split(maxsplit=4)
        if len(parts) != 5:
            raise GradebookError("assign CODE CATEGORY POINTS DUE TITLE")
        code, category, points_text, due_text, title = parts
        if category not in self.categories:
            raise GradebookError(f"no category {category}")
        if code in self.assignments:
            raise GradebookError(f"assignment {code} already exists")
        points, due = self._numbers([points_text, due_text], 2)
        if points <= 0:
            raise GradebookError("points must be positive")
        self.assignments[code] = Assignment(code, category, points, int(due), title)

    def cmd_student(self, rest: str) -> None:
        sid, _, name = rest.partition(" ")
        if not sid or not name.strip():
            raise GradebookError("student ID NAME")
        if sid in self.students:
            raise GradebookError(f"duplicate student {sid}")
        self.students[sid] = Student(sid, name.strip())

    def cmd_score(self, rest: str) -> None:
        parts = rest.split()
        if len(parts) not in (3, 4):
            raise GradebookError("score ID CODE VALUE [DAY]")
        student = self._student(parts[0])
        assignment = self.assignments.get(parts[1])
        if assignment is None:
            raise GradebookError(f"no assignment {parts[1]}")
        day = int(self._numbers(parts[3:], 1)[0]) if len(parts) == 4 else assignment.due_day
        if parts[2].upper() == "EX":
            student.work[assignment.code] = Submission(None, day, excused=True)
            return
        value = self._numbers(parts[2:3], 1)[0]
        if not 0 <= value <= assignment.points * 1.1:
            raise GradebookError(f"score {value:g} out of range for {assignment.code}")
        student.work[assignment.code] = Submission(value, day)

    def cmd_absent(self, rest: str) -> None:
        sid, _, count = rest.partition(" ")
        student = self._student(sid)
        student.absences += int(self._numbers([count or "1"], 1)[0])

    def cmd_note(self, rest: str) -> None:
        sid, _, text = rest.partition(" ")
        self._student(sid).notes.append(text.strip())

    def _student(self, sid: str) -> Student:
        try:
            return self.students[sid]
        except KeyError:
            raise GradebookError(f"no student {sid}") from None

    @staticmethod
    def _numbers(parts: list[str], expected: int) -> list[float]:
        if len(parts) != expected:
            raise GradebookError(f"expected {expected} number(s)")
        try:
            values = [float(p) for p in parts]
        except ValueError:
            raise GradebookError(f"not a number: {' '.join(parts)}") from None
        if any(v != v or v in (float("inf"), float("-inf")) for v in values):
            raise GradebookError("number must be finite")
        return values

    def effective_score(self, assignment: Assignment, sub: Submission) -> float:
        assert sub.score is not None
        days_late = max(0, sub.day - assignment.due_day)
        penalty = min(self.late_cap, days_late * self.late_rate)
        return sub.score * (1 - penalty / 100)

    def category_result(self, student: Student, category: Category) -> CategoryResult:
        graded: list[tuple[float, float, str]] = []
        missing: list[str] = []
        for item in self.assignments.values():
            if item.category != category.name:
                continue
            sub = student.work.get(item.code)
            if sub is None:
                missing.append(item.code)
                graded.append((0.0, item.points, item.code))
            elif not sub.excused:
                graded.append((self.effective_score(item, sub), item.points, item.code))
        graded.sort(key=lambda g: (g[0] / g[1], g[2]))
        drop = min(category.drop_lowest, max(0, len(graded) - 1))
        kept = graded[drop:]
        if not kept:
            return CategoryResult(None, 0, [], missing)
        percent = 100 * sum(g[0] for g in kept) / sum(g[1] for g in kept)
        return CategoryResult(percent, len(kept), [g[2] for g in graded[:drop]], missing)

    def overall(self, results: dict[str, CategoryResult]) -> float | None:
        total = weight = 0.0
        for name, result in results.items():
            if result.percent is None:
                continue
            total += result.percent * self.categories[name].weight
            weight += self.categories[name].weight
        return total / weight if weight else None


def letter(percent: float) -> tuple[str, float]:
    for floor, mark, points in LETTER_BANDS:
        if round(percent, 1) >= floor:
            return mark, points
    return "F", 0.0


def report_card(book: Gradebook, student: Student) -> tuple[list[str], float | None]:
    results = {name: book.category_result(student, cat) for name, cat in book.categories.items()}
    final = book.overall(results)
    lines = [f"{student.name} ({student.sid})", "-" * 44]
    for name, result in results.items():
        shown = "  --  " if result.percent is None else f"{result.percent:5.1f}%"
        extra = f"  dropped {', '.join(result.dropped)}" if result.dropped else ""
        lines.append(f"  {name:<12} {shown}  ({result.counted} counted){extra}")
        if result.missing:
            lines.append(f"    missing: {', '.join(sorted(result.missing))}")
    if final is None:
        lines.append("  Final: no graded work")
    else:
        mark, _ = letter(final)
        lines.append(f"  Final: {final:.1f}% {mark}   absences: {student.absences}")
    if student.notes:
        joined = " ".join(student.notes)
        lines.extend(textwrap.wrap(joined, width=44, initial_indent="  Note: ", subsequent_indent="        "))
    return lines, final


def class_summary(book: Gradebook, finals: dict[str, float]) -> list[str]:
    lines = ["CLASS SUMMARY", "=" * 44]
    if not finals:
        return lines + ["No grades recorded."]
    values = list(finals.values())
    lines.append(f"Students graded: {len(values)}")
    lines.append(f"Mean {statistics.fmean(values):.2f}  median {statistics.median(values):.2f}")
    if len(values) > 1:
        lines.append(f"Std deviation {statistics.stdev(values):.2f}")
    histogram: dict[str, int] = {}
    for value in values:
        key = letter(value)[0][0]
        histogram[key] = histogram.get(key, 0) + 1
    for key in "ABCDF":
        lines.append(f"  {key} {'*' * histogram.get(key, 0)}")
    gpa = statistics.fmean(letter(v)[1] for v in values)
    lines.append(f"Class GPA {gpa:.2f}")
    ranking = sorted(finals, key=lambda s: (-finals[s], book.students[s].name))
    lines.append("Ranking:")
    place, previous = 0, None
    for index, sid in enumerate(ranking, start=1):
        rounded = round(finals[sid], 1)
        if rounded != previous:
            place, previous = index, rounded
        lines.append(f"  {place:>2}. {book.students[sid].name:<24}{rounded:6.1f}")
    hardest: list[tuple[float, str]] = []
    for item in book.assignments.values():
        ratios = [
            sub.score / item.points
            for s in book.students.values()
            if (sub := s.work.get(item.code)) is not None and sub.score is not None
        ]
        if ratios:
            hardest.append((statistics.fmean(ratios), item.code))
    if hardest:
        ratio, code = min(hardest)
        lines.append(f"Hardest: {book.assignments[code].title} (average {ratio:.0%})")
    return lines


def main() -> None:
    book = Gradebook()
    problems: list[str] = []
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            book.apply(line)
        except GradebookError as exc:
            problems.append(f"line {number}: {exc}")

    print(f"REPORT CARDS - {book.course}")
    finals: dict[str, float] = {}
    for student in sorted(book.students.values(), key=lambda s: s.name.split()[-1]):
        lines, final = report_card(book, student)
        print()
        print("\n".join(lines))
        if final is not None:
            finals[student.sid] = final
    print()
    print("\n".join(class_summary(book, finals)))
    if problems:
        print(f"\nRejected lines: {len(problems)}")
        for problem in problems:
            print(f"  {problem}")


if __name__ == "__main__":
    main()
