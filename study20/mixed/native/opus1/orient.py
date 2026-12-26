"""Results, split times and series tables for an orienteering club (see orient.txt)."""
import os
import sys

STATUSES = ["OK", "MP", "OVER", "NT", "DNF", "DNS"]  # in the order of the result list
ENTRIES_HEADING = "card,name,club,class,start"
RESULTS_HEADING = "class,place,card,name,club,status,time,behind"
DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
NO_TIME = -1

ALLOWED = {
    "results": ["--class", "--missing", "--csv"],
    "splits": ["--class", "--slow", "--dir"],
    "series": ["--class", "--points", "--table", "--best"],
}


class UsageError(Exception):
    """Exit status 2, nothing on stdout."""


class BadLine(Exception):
    """The line at hand is not as described."""


class InputError(Exception):
    """The message is all that is printed, exit status 1."""


# --- Words, numbers and times ------------------------------------------------------------

def words_of(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def is_number(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if ch < "0" or ch > "9":
            return False
    return True


def is_counting_number(word: str) -> bool:
    """From 1 up without leading zeros."""
    return is_number(word) and word[0] != "0"


def is_control(word: str) -> bool:
    return is_counting_number(word) and len(word) <= 3


def is_name(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if not ("a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9" or ch == "-"):
            return False
    return True


def parse_time(word: str) -> int:
    """The seconds of a time of day HH:MM:SS."""
    if len(word) != 8 or word[2] != ":" or word[5] != ":":
        raise BadLine()
    if not (is_number(word[0:2]) and is_number(word[3:5]) and is_number(word[6:8])):
        raise BadLine()
    hours = int(word[0:2])
    minutes = int(word[3:5])
    seconds = int(word[6:8])
    if hours > 23 or minutes > 59 or seconds > 59:
        raise BadLine()
    return hours * 3600 + minutes * 60 + seconds


def parse_duration(word: str) -> int:
    """The seconds of H:MM:SS, the hours without leading zeros."""
    parts = word.split(":")
    if len(parts) != 3 or len(parts[1]) != 2 or len(parts[2]) != 2:
        raise BadLine()
    for part in parts:
        if not is_number(part):
            raise BadLine()
    if len(parts[0]) > 1 and parts[0][0] == "0":
        raise BadLine()
    minutes = int(parts[1])
    seconds = int(parts[2])
    if minutes > 59 or seconds > 59:
        raise BadLine()
    return int(parts[0]) * 3600 + minutes * 60 + seconds


def two(number: int) -> str:
    return str(number).rjust(2, "0")


def duration_text(seconds: int) -> str:
    return str(seconds // 3600) + ":" + two(seconds // 60 % 60) + ":" + two(seconds % 60)


# --- Command line ------------------------------------------------------------------------

class Options:
    def __init__(self, command: str) -> None:
        self.command = command
        self.files: list[str] = []
        self.classes: list[str] = []
        self.accept_missing = False
        self.penalty = 0
        self.has_csv = False
        self.csv = ""
        self.slow = 50
        self.has_dir = False
        self.dir = ""
        self.by_time = False
        self.table = DEFAULT_TABLE
        self.best = 0  # all

    def wants(self, name: str) -> bool:
        return len(self.classes) == 0 or name in self.classes


def number_value(value: str) -> int:
    if not is_number(value):
        raise UsageError("not a number: " + value)
    return int(value)


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--class":
        options.classes.append(value)
    elif name == "--missing":
        options.penalty = number_value(value)
        options.accept_missing = True
    elif name == "--csv":
        options.csv = value
        options.has_csv = True
    elif name == "--slow":
        options.slow = number_value(value)
    elif name == "--dir":
        options.dir = value
        options.has_dir = True
    elif name == "--points":
        if value != "place" and value != "time":
            raise UsageError("points are for place or time")
        options.by_time = value == "time"
    elif name == "--table":
        options.table = [number_value(part) for part in value.split(",")]
    else:
        options.best = number_value(value)
        if options.best < 1:
            raise UsageError("--best is at least 1")


def parse_options(args: list[str]) -> Options:
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the command is results, splits or series")
    options = Options(args[0])
    allowed = ALLOWED[args[0]]
    at = 1
    while at < len(args) and args[at].startswith("-"):
        if args[at] not in allowed:
            raise UsageError("unknown option " + args[at])
        if at + 1 >= len(args):
            raise UsageError("missing value of " + args[at])
        set_option(options, args[at], args[at + 1])
        at += 2
    options.files = args[at:]
    for path in options.files:
        if path.startswith("-"):
            raise UsageError("options stand before the files: " + path)
    if len(options.files) < (1 if options.command == "series" else 3):
        raise UsageError("too few files")
    return options


# --- Files -------------------------------------------------------------------------------

def read_lines(path: str) -> list[str]:
    """The lines without blanks at both ends."""
    text = ""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)
    lines = [line.strip(" \t") for line in text.split("\n")]
    if text == "" or text.endswith("\n"):
        lines.pop()
    return lines


def write_lines(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise UsageError("cannot write " + path)


class Course:
    def __init__(self, name: str, controls: list[str]) -> None:
        self.name = name
        self.controls = controls


class RaceClass:
    def __init__(self, name: str, course: Course, limit: int) -> None:
        self.name = name
        self.course = course
        self.limit = limit  # seconds, or NO_TIME


class Entry:
    def __init__(self, card: str, name: str, club: str, class_name: str, start: int) -> None:
        self.card = card
        self.name = name
        self.club = club
        self.class_name = class_name
        self.start = start


class Punch:
    def __init__(self, control: str, time: int) -> None:
        self.control = control
        self.time = time


class Record:
    """What a card holds."""

    def __init__(self) -> None:
        self.start = NO_TIME
        self.punches: list[Punch] = []
        self.finish = NO_TIME


class Race:
    """The contents of the three kinds of input files."""

    def __init__(self) -> None:
        self.courses: dict[str, Course] = {}
        self.classes: dict[str, RaceClass] = {}
        self.entries: dict[str, Entry] = {}
        self.records: dict[str, Record] = {}

    def course_line(self, line: str) -> None:
        words = words_of(line.split("#")[0])
        count = len(words)
        if count == 0:
            return
        if count < 3 or not is_name(words[1]):
            raise BadLine()
        name = words[1]
        if words[0] == "course":
            if name in self.courses:
                raise BadLine()
            for control in words[2:]:
                if not is_control(control):
                    raise BadLine()
            self.courses[name] = Course(name, words[2:])
        elif words[0] == "class":
            if name in self.classes or words[2] not in self.courses:
                raise BadLine()
            limit = NO_TIME
            if count > 3:
                if count != 5 or words[3] != "limit" or not is_number(words[4]):
                    raise BadLine()
                limit = int(words[4]) * 60
            self.classes[name] = RaceClass(name, self.courses[words[2]], limit)
        else:
            raise BadLine()

    def entry_line(self, line: str) -> None:
        fields = [field.strip(" \t") for field in line.split(",")]
        if len(fields) != 5:
            raise BadLine()
        card = fields[0]
        if not is_counting_number(card) or card in self.entries:
            raise BadLine()
        if fields[1] == "" or fields[2] == "" or fields[3] not in self.classes:
            raise BadLine()
        start = NO_TIME
        if fields[4] != "":
            start = parse_time(fields[4])
        self.entries[card] = Entry(card, fields[1], fields[2], fields[3], start)

    def card_line(self, line: str) -> None:
        words = words_of(line)
        if not is_counting_number(words[0]):
            raise BadLine()
        record = Record()
        before = 0
        for index, word in enumerate(words):
            if index == 0:
                continue
            equals = word.find("=")
            if equals < 0 or record.finish != NO_TIME:
                raise BadLine()
            what = word[:equals]
            time = parse_time(word[equals + 1:])
            if time < before:
                raise BadLine()
            before = time
            if what == "S" and index == 1:
                record.start = time
            elif what == "F":
                record.finish = time
            elif is_control(what):
                record.punches.append(Punch(what, time))
            else:
                raise BadLine()
        self.records[words[0]] = record


def bad_line(path: str, number: int) -> InputError:
    return InputError(path + ":" + str(number) + ": bad line")


def read_race(options: Options) -> Race:
    race = Race()
    for index, path in enumerate(options.files):
        lines = read_lines(path)
        headed = index != 1  # only ENTRIES has a heading
        for number, line in enumerate(lines):
            if line == "":
                continue
            try:
                if index == 0:
                    race.course_line(line)
                elif index > 1:
                    race.card_line(line)
                elif headed:
                    race.entry_line(line)
                elif line == ENTRIES_HEADING:
                    headed = True
                else:
                    raise BadLine()
            except BadLine:
                raise bad_line(path, number + 1)
        if not headed:
            raise bad_line(path, len(lines) + 1)
    for name in options.classes:
        if name not in race.classes:
            raise UsageError("unknown class " + name)
    return race


# --- The result of a race ----------------------------------------------------------------

class Runner:
    def __init__(self, entry: Entry) -> None:
        self.entry = entry
        self.status = "DNS"
        self.missing: list[str] = []
        self.time = 0
        self.start = NO_TIME
        self.finish = NO_TIME
        self.found: list[int] = []  # times at the controls of the course
        self.place = 0

    def judge(self, race_class: RaceClass, record: Record, options: Options) -> None:
        self.start = record.start if record.start != NO_TIME else self.entry.start
        self.finish = record.finish
        punches = record.punches
        after = 0
        for control in race_class.course.controls:
            at = after
            while at < len(punches) and punches[at].control != control:
                at += 1
            if at < len(punches):
                self.found.append(punches[at].time)
                after = at + 1
            else:
                self.missing.append(control)

        if self.finish == NO_TIME:
            self.status = "DNF"
            return
        if len(self.missing) > 0 and not options.accept_missing:
            self.status = "MP"
            return
        first = punches[0].time if len(punches) > 0 else self.finish
        if self.start == NO_TIME or self.start > first:
            self.status = "NT"
            return
        self.time = self.finish - self.start + options.penalty * len(self.missing)
        if race_class.limit != NO_TIME and self.time > race_class.limit:
            self.status = "OVER"
            return
        self.status = "OK"

    def sort_time(self) -> int:
        return self.time if self.status == "OK" else 0

    def title(self) -> str:
        return self.entry.name + " (" + self.entry.club + ")"


class ClassResult:
    """The runners of a class in the order of the result list."""

    def __init__(self, race_class: RaceClass, runners: list[Runner]) -> None:
        self.race_class = race_class
        self.runners = runners
        runners.sort(key=lambda r: (len(r.entry.card), r.entry.card))
        runners.sort(key=lambda r: r.entry.name)
        runners.sort(key=lambda r: (STATUSES.index(r.status), r.sort_time()))
        for index, runner in enumerate(runners):
            if runner.status != "OK":
                break
            runner.place = index + 1
            if index > 0 and runners[index - 1].time == runner.time:
                runner.place = runners[index - 1].place

    def heading(self) -> str:
        return "Class " + self.race_class.name + ", course " + self.race_class.course.name


def class_results(race: Race, options: Options) -> list[ClassResult]:
    """The wanted classes that have runners."""
    members: dict[str, list[Runner]] = {}
    for name in race.classes:
        members[name] = []
    for entry in race.entries.values():
        runner = Runner(entry)
        if entry.card in race.records:
            runner.judge(race.classes[entry.class_name], race.records[entry.card], options)
        members[entry.class_name].append(runner)
    results: list[ClassResult] = []
    for name in race.classes:
        if options.wants(name) and len(members[name]) > 0:
            results.append(ClassResult(race.classes[name], members[name]))
    return results


# --- Commands ----------------------------------------------------------------------------

def join_blocks(blocks: list[list[str]]) -> list[str]:
    """The lines of all blocks with a blank line between two of them."""
    lines: list[str] = []
    for block in blocks:
        if len(lines) > 0:
            lines.append("")
        lines.extend(block)
    return lines


def result_line(runner: Runner, best: int) -> str:
    if runner.status != "OK":
        line = "-. " + runner.title() + " " + runner.status
        if runner.status == "MP":
            line += " " + " ".join(runner.missing)
        return line
    line = str(runner.place) + ". " + runner.title() + " " + duration_text(runner.time)
    if runner.place > 1:
        line += " +" + duration_text(runner.time - best)
    if len(runner.missing) > 0:
        line += " (" + str(len(runner.missing)) + " missing)"
    return line


def csv_line(class_name: str, runner: Runner, best: int) -> str:
    place = ""
    time = ""
    behind = ""
    if runner.status == "OK":
        place = str(runner.place)
        time = duration_text(runner.time)
        behind = duration_text(runner.time - best)
    entry = runner.entry
    return ",".join([class_name, place, entry.card, entry.name, entry.club, runner.status, time,
                     behind])


def results_command(options: Options) -> list[str]:
    race = read_race(options)
    blocks: list[list[str]] = []
    csv_lines = [RESULTS_HEADING]
    for result in class_results(race, options):
        runners = result.runners
        best = runners[0].time  # only used if there is a runner with OK
        block = [result.heading() + ", " + str(len(runners)) + " runners"]
        for runner in runners:
            block.append(result_line(runner, best))
            csv_lines.append(csv_line(result.race_class.name, runner, best))
        blocks.append(block)
    unknown = [card for card in race.records if card not in race.entries]
    if len(unknown) > 0:
        unknown.sort(key=lambda c: (len(c), c))
        blocks.append(["Unknown cards: " + " ".join(unknown)])
    if options.has_csv:
        write_lines(options.csv, csv_lines)
    return join_blocks(blocks)


def split_lines(result: ClassResult, slow: int) -> list[str]:
    lines = [result.heading()]
    runners = [r for r in result.runners if r.status == "OK"]
    if len(runners) == 0:
        return lines
    names = result.race_class.course.controls + ["F"]
    totals: list[list[int]] = []  # of each runner at each control and the finish
    legs: list[list[int]] = []
    for runner in runners:
        total = [time - runner.start for time in runner.found]
        total.append(runner.finish - runner.start)
        totals.append(total)
        legs.append([total[i] - (total[i - 1] if i > 0 else 0) for i in range(len(total))])
    # The legs of all runners, for each leg in rising order
    ordered = [sorted([leg[i] for leg in legs]) for i in range(len(names))]
    for index, runner in enumerate(runners):
        lines.append(str(runner.place) + ". " + runner.title() + " " + duration_text(runner.time))
        for column, name in enumerate(names):
            leg_time = legs[index][column]
            rank = ordered[column].index(leg_time) + 1
            mark = ""
            if leg_time * 100 > ordered[column][0] * (100 + slow):
                mark = "!"
            lines.append("    " + name + " " + duration_text(leg_time) + " (" + str(rank) + ")"
                         + mark + " " + duration_text(totals[index][column]))
    best = 0
    for times in ordered:
        best += times[0]
    lines.append("Best legs: " + duration_text(best))
    return lines


def splits_command(options: Options) -> list[str]:
    race = read_race(options)
    results = class_results(race, options)
    if not options.has_dir:
        return join_blocks([split_lines(result, options.slow) for result in results])
    lines: list[str] = []
    if len(results) > 0:
        try:
            os.makedirs(options.dir, exist_ok=True)
        except OSError:
            raise UsageError("cannot create " + options.dir)
    for result in results:
        path = options.dir + "/" + result.race_class.name + ".txt"
        write_lines(path, split_lines(result, options.slow))
        lines.append("wrote " + path)
    return lines


# --- Series ------------------------------------------------------------------------------

class Score:
    """A line of a results file."""

    def __init__(self, class_name: str, name: str, club: str) -> None:
        self.class_name = class_name
        self.name = name
        self.club = club
        self.place = 0  # 0 without OK
        self.time = 0


class SeriesRunner:
    def __init__(self, name: str, club: str, races: int) -> None:
        self.name = name
        self.club = club
        self.points = [-1 for _ in range(races)]  # -1: not in the results of the race
        self.counts = [False for _ in range(races)]
        self.total = 0

    def add_up(self, best: int) -> None:
        there = [i for i in range(len(self.points)) if self.points[i] >= 0]
        there.sort(key=lambda i: -self.points[i])
        if best > 0:
            there = there[:best]
        for index in there:
            self.counts[index] = True
            self.total += self.points[index]


def parse_score(line: str) -> Score:
    fields = [field.strip(" \t") for field in line.split(",")]
    if len(fields) != 8 or not is_name(fields[0]) or fields[3] == "" or fields[4] == "":
        raise BadLine()
    status = fields[5]
    if status not in STATUSES:
        raise BadLine()
    score = Score(fields[0], fields[3], fields[4])
    if status == "OK":
        if not is_number(fields[1]):
            raise BadLine()
        score.place = int(fields[1])
        if score.place < 1:
            raise BadLine()
        score.time = parse_duration(fields[6])
    return score


def runner_key(score: Score) -> str:
    return score.class_name + "," + score.name + "," + score.club


def read_scores(path: str) -> list[Score]:
    scores: list[Score] = []
    seen: set[str] = set()
    lines = read_lines(path)
    headed = False
    for number, line in enumerate(lines):
        if line == "":
            continue
        try:
            if not headed:
                if line != RESULTS_HEADING:
                    raise BadLine()
                headed = True
                continue
            score = parse_score(line)
            if runner_key(score) in seen:
                raise BadLine()
            seen.add(runner_key(score))
            scores.append(score)
        except BadLine:
            raise bad_line(path, number + 1)
    if not headed:
        raise bad_line(path, len(lines) + 1)
    return scores


def points_for(score: Score, shortest: dict[str, int], options: Options) -> int:
    if score.place == 0:
        return 0
    if options.by_time:
        if score.time == 0:
            return 1000
        return 1000 * shortest[score.class_name] // score.time
    if score.place > len(options.table):
        return 0
    return options.table[score.place - 1]


def series_block(name: str, runners: list[SeriesRunner], best: int) -> list[str]:
    for runner in runners:
        runner.add_up(best)
    runners.sort(key=lambda r: (r.name, r.club))
    runners.sort(key=lambda r: -r.total)
    lines = ["Class " + name + ", " + str(len(runners)) + " runners"]
    place = 0
    for index, runner in enumerate(runners):
        if index == 0 or runners[index - 1].total != runner.total:
            place = index + 1
        line = (str(place) + ". " + runner.name + " (" + runner.club + ") " + str(runner.total)
                + ":")
        for number, points in enumerate(runner.points):
            if points < 0:
                line += " -"
            elif runner.counts[number]:
                line += " " + str(points)
            else:
                line += " (" + str(points) + ")"
        lines.append(line)
    return lines


def series_command(options: Options) -> list[str]:
    races = [read_scores(path) for path in options.files]
    known: dict[str, SeriesRunner] = {}
    classes: dict[str, list[SeriesRunner]] = {}
    for number, scores in enumerate(races):
        shortest: dict[str, int] = {}
        for score in scores:
            if score.place > 0:
                before = shortest.get(score.class_name, score.time)
                shortest[score.class_name] = min(before, score.time)
        for score in scores:
            if not options.wants(score.class_name):
                continue
            key = runner_key(score)
            if key not in known:
                known[key] = SeriesRunner(score.name, score.club, len(races))
                if score.class_name not in classes:
                    classes[score.class_name] = []
                classes[score.class_name].append(known[key])
            known[key].points[number] = points_for(score, shortest, options)
    return join_blocks([series_block(name, classes[name], options.best)
                        for name in sorted(classes.keys())])


def run_program(args: list[str]) -> list[str]:
    options = parse_options(args)
    if options.command == "results":
        return results_command(options)
    if options.command == "splits":
        return splits_command(options)
    return series_command(options)


def main() -> int:
    try:
        lines = run_program(sys.argv[1:])
        sys.stdout.write("".join([line + "\n" for line in lines]))
        return 0
    except UsageError as error:
        sys.stderr.write("orient: " + str(error) + "\n")
        return 2
    except InputError as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
