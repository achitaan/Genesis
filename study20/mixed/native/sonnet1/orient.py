import os
import sys

DIGITS = "0123456789"
NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
ENTRY_HEADING = "card,name,club,class,start"
RESULT_HEADING = "class,place,card,name,club,status,time,behind"
STATUSES = ["OK", "MP", "OVER", "NT", "DNF", "DNS"]
DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]


class UsageError(Exception):
    """Exit status 2 and an empty stdout."""


class BadLine(Exception):
    def __init__(self, path: str, line: int):
        super().__init__()
        self.path = path
        self.line = line


class Options:
    def __init__(self, command: str):
        self.command = command
        self.classes: set[str] = set()
        self.penalty = -1
        self.csv = ""
        self.has_csv = False
        self.slow = 50
        self.folder = ""
        self.has_folder = False
        self.by_time = False
        self.table: list[int] = DEFAULT_TABLE
        self.best = 0
        self.files: list[str] = []


class CourseClass:
    def __init__(self, name: str, course: str, limit: int):
        self.name = name
        self.course = course
        # In seconds; -1 without a limit.
        self.limit = limit


class Courses:
    def __init__(self):
        self.courses: dict[str, list[str]] = {}
        self.course_names: list[str] = []
        self.classes: dict[str, CourseClass] = {}


class Entry:
    def __init__(self, card: str, name: str, club: str, class_name: str, start: int):
        self.card = card
        self.name = name
        self.club = club
        self.class_name = class_name
        self.start = start


class Record:
    def __init__(self):
        self.start = -1
        self.finish = -1
        self.punches: list[tuple[str, int]] = []


class Runner:
    def __init__(self, entry: Entry):
        self.entry = entry
        self.status = "DNS"
        self.time = 0
        self.start = -1
        self.finish = -1
        self.missing: list[str] = []
        # The times of the controls found, in course order.
        self.found: list[int] = []
        self.place = 0
        self.behind = 0


# ---------------------------------------------------------------- small parsers

def all_in(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for ch in text:
        if ch not in allowed:
            return False
    return True


def is_number(text: str) -> bool:
    return all_in(text, DIGITS)


def is_positive(text: str) -> bool:
    """A number from 1 up without leading zeros."""
    return is_number(text) and text[0] != "0"


def is_control(text: str) -> bool:
    return is_positive(text) and len(text) <= 3


def parse_time(text: str) -> int:
    """Seconds after midnight, or -1 if it is not a time of day."""
    if len(text) != 8 or text[2] != ":" or text[5] != ":":
        return -1
    if not is_number(text[0:2] + text[3:5] + text[6:8]):
        return -1
    hours = int(text[0:2])
    minutes = int(text[3:5])
    seconds = int(text[6:8])
    if hours > 23 or minutes > 59 or seconds > 59:
        return -1
    return hours * 3600 + minutes * 60 + seconds


def parse_duration(text: str) -> int:
    parts = text.split(":")
    if len(parts) != 3 or not is_number(parts[0]):
        return -1
    if len(parts[0]) > 1 and parts[0][0] == "0":
        return -1
    for part in parts[1:]:
        if len(part) != 2 or not is_number(part) or int(part) > 59:
            return -1
    return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])


def duration(seconds: int) -> str:
    return (str(seconds // 3600) + ":" + str(seconds // 60 % 60).zfill(2) + ":"
            + str(seconds % 60).zfill(2))


def split_words(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


# ---------------------------------------------------------------- command line

def set_option(options: Options, name: str, value: str) -> None:
    command = options.command
    if name == "--class":
        options.classes.add(value)
    elif name == "--missing" and command == "results":
        if not is_number(value):
            raise UsageError()
        options.penalty = int(value)
    elif name == "--csv" and command == "results":
        options.csv = value
        options.has_csv = True
    elif name == "--slow" and command == "splits":
        if not is_number(value):
            raise UsageError()
        options.slow = int(value)
    elif name == "--dir" and command == "splits":
        options.folder = value
        options.has_folder = True
    elif name == "--points" and command == "series":
        if value != "place" and value != "time":
            raise UsageError()
        options.by_time = value == "time"
    elif name == "--table" and command == "series":
        table: list[int] = []
        for part in value.split(","):
            if not is_number(part):
                raise UsageError()
            table.append(int(part))
        options.table = table
    elif name == "--best" and command == "series":
        if not is_number(value) or int(value) < 1:
            raise UsageError()
        options.best = int(value)
    else:
        raise UsageError()


def parse_arguments(arguments: list[str]) -> Options:
    if len(arguments) == 0 or arguments[0] not in ["results", "splits", "series"]:
        raise UsageError()
    options = Options(arguments[0])
    position = 1
    while position < len(arguments) and arguments[position].startswith("-"):
        if position + 1 >= len(arguments):
            raise UsageError()
        set_option(options, arguments[position], arguments[position + 1])
        position += 2
    options.files = arguments[position:]
    for name in options.files:
        if name.startswith("-"):
            raise UsageError()
    needed = 1 if options.command == "series" else 3
    if len(options.files) < needed:
        raise UsageError()
    return options


# ---------------------------------------------------------------- input files

def read_lines(path: str) -> list[str]:
    """All lines, without the blanks at their ends."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().split("\n")
    except OSError:
        raise UsageError()
    if lines[-1] == "":
        lines.pop()
    return [line.strip(" \t") for line in lines]


def add_course_line(courses: Courses, words: list[str]) -> bool:
    if len(words) < 3 or not all_in(words[1], NAME_CHARS):
        return False
    name = words[1]
    if words[0] == "course":
        if name in courses.courses:
            return False
        for control in words[2:]:
            if not is_control(control):
                return False
        courses.courses[name] = words[2:]
        courses.course_names.append(name)
        return True
    if words[0] != "class" or name in courses.classes or words[2] not in courses.courses:
        return False
    limit = -1
    if len(words) == 5 and words[3] == "limit" and is_number(words[4]):
        limit = int(words[4]) * 60
    elif len(words) != 3:
        return False
    courses.classes[name] = CourseClass(name, words[2], limit)
    return True


def read_courses(path: str) -> Courses:
    courses = Courses()
    lines = read_lines(path)
    for index in range(len(lines)):
        words = split_words(lines[index].split("#")[0])
        if len(words) > 0 and not add_course_line(courses, words):
            raise BadLine(path, index + 1)
    return courses


def table_rows(path: str, heading: str) -> list[tuple[int, list[str]]]:
    """The lines after the heading, split into fields."""
    lines = read_lines(path)
    rows: list[tuple[int, list[str]]] = []
    seen_heading = False
    for index in range(len(lines)):
        line = lines[index]
        if line == "":
            continue
        if seen_heading:
            fields = [field.strip(" \t") for field in line.split(",")]
            rows.append((index + 1, fields))
        elif line == heading:
            seen_heading = True
        else:
            raise BadLine(path, index + 1)
    if not seen_heading:
        raise BadLine(path, len(lines) + 1)
    return rows


def read_entries(path: str, courses: Courses) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    for number, fields in table_rows(path, ENTRY_HEADING):
        good = (len(fields) == 5 and is_positive(fields[0]) and fields[0] not in entries
                and fields[1] != "" and fields[2] != "" and fields[3] in courses.classes)
        start = -1
        if good and fields[4] != "":
            start = parse_time(fields[4])
            good = start >= 0
        if not good:
            raise BadLine(path, number)
        entries[fields[0]] = Entry(fields[0], fields[1], fields[2], fields[3], start)
    return entries


def parse_record(words: list[str], record: Record) -> bool:
    if not is_positive(words[0]):
        return False
    previous = 0
    for index in range(1, len(words)):
        parts = words[index].split("=")
        if len(parts) != 2:
            return False
        time = parse_time(parts[1])
        if time < previous:
            return False
        previous = time
        if parts[0] == "S" and index == 1:
            record.start = time
        elif parts[0] == "F" and index == len(words) - 1:
            record.finish = time
        elif is_control(parts[0]):
            record.punches.append((parts[0], time))
        else:
            return False
    return True


def read_cards(path: str, records: dict[str, Record]) -> None:
    lines = read_lines(path)
    for index in range(len(lines)):
        words = split_words(lines[index])
        if len(words) == 0:
            continue
        record = Record()
        if not parse_record(words, record):
            raise BadLine(path, index + 1)
        records[words[0]] = record


# ---------------------------------------------------------------- one race

def judge(entry: Entry, records: dict[str, Record], courses: Courses, penalty: int) -> Runner:
    runner = Runner(entry)
    if entry.card not in records:
        return runner
    record = records[entry.card]
    group = courses.classes[entry.class_name]
    runner.start = record.start if record.start >= 0 else entry.start
    runner.finish = record.finish
    position = 0
    for control in courses.courses[group.course]:
        index = position
        while index < len(record.punches) and record.punches[index][0] != control:
            index += 1
        if index < len(record.punches):
            runner.found.append(record.punches[index][1])
            position = index + 1
        else:
            runner.missing.append(control)
    if record.finish < 0:
        runner.status = "DNF"
        return runner
    if len(runner.missing) > 0 and penalty < 0:
        runner.status = "MP"
        return runner
    first = record.finish
    if len(record.punches) > 0:
        first = record.punches[0][1]
    if runner.start < 0 or runner.start > first:
        runner.status = "NT"
        return runner
    runner.time = record.finish - runner.start
    if len(runner.missing) > 0:
        runner.time += penalty * len(runner.missing)
    if group.limit >= 0 and runner.time > group.limit:
        runner.status = "OVER"
    else:
        runner.status = "OK"
    return runner


def class_runners(name: str, entries: dict[str, Entry], records: dict[str, Record],
                  courses: Courses, penalty: int) -> list[Runner]:
    """The runners of a class in their order, with their places."""
    runners = [judge(e, records, courses, penalty) for e in entries.values()
               if e.class_name == name]
    keys: list[tuple[int, int, str, int, str, int]] = []
    for index in range(len(runners)):
        runner = runners[index]
        card = runner.entry.card
        time = runner.time if runner.status == "OK" else 0
        keys.append((STATUSES.index(runner.status), time, runner.entry.name,
                     len(card), card, index))
    keys.sort()
    ordered = [runners[key[5]] for key in keys]
    for index in range(len(ordered)):
        runner = ordered[index]
        if runner.status != "OK":
            continue
        if index > 0 and ordered[index - 1].time == runner.time:
            runner.place = ordered[index - 1].place
        else:
            runner.place = index + 1
        runner.behind = runner.time - ordered[0].time
    return ordered


def chosen_classes(options: Options, courses: Courses) -> list[CourseClass]:
    """In the order of the courses file."""
    result: list[CourseClass] = []
    for name in courses.classes:
        if len(options.classes) == 0 or name in options.classes:
            result.append(courses.classes[name])
    return result


def runner_title(runner: Runner) -> str:
    return runner.entry.name + " (" + runner.entry.club + ")"


def result_line(runner: Runner) -> str:
    if runner.status != "OK":
        line = "-. " + runner_title(runner) + " " + runner.status
        if runner.status == "MP":
            line += " " + " ".join(runner.missing)
        return line
    line = str(runner.place) + ". " + runner_title(runner) + " " + duration(runner.time)
    if runner.place > 1:
        line += " +" + duration(runner.behind)
    if len(runner.missing) > 0:
        line += " (" + str(len(runner.missing)) + " missing)"
    return line


def csv_line(runner: Runner) -> str:
    place = ""
    time = ""
    behind = ""
    if runner.status == "OK":
        place = str(runner.place)
        time = duration(runner.time)
        behind = duration(runner.behind)
    entry = runner.entry
    return ",".join([entry.class_name, place, entry.card, entry.name, entry.club,
                     runner.status, time, behind])


def write_file(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise UsageError()


def print_blocks(blocks: list[list[str]]) -> None:
    for index in range(len(blocks)):
        if index > 0:
            print("")
        for line in blocks[index]:
            print(line)


def results(options: Options, courses: Courses, entries: dict[str, Entry],
            records: dict[str, Record]) -> None:
    blocks: list[list[str]] = []
    rows = [RESULT_HEADING]
    for group in chosen_classes(options, courses):
        runners = class_runners(group.name, entries, records, courses, options.penalty)
        if len(runners) == 0:
            continue
        block = ["Class " + group.name + ", course " + group.course + ", "
                 + str(len(runners)) + " runners"]
        for runner in runners:
            block.append(result_line(runner))
            rows.append(csv_line(runner))
        blocks.append(block)
    unknown = sorted([(len(card), card) for card in records if card not in entries])
    if len(unknown) > 0:
        blocks.append(["Unknown cards: " + " ".join([pair[1] for pair in unknown])])
    if options.has_csv:
        write_file(options.csv, rows)
    print_blocks(blocks)


# ---------------------------------------------------------------- split times

def legs_of(runner: Runner) -> list[int]:
    legs: list[int] = []
    previous = runner.start
    for time in runner.found + [runner.finish]:
        legs.append(time - previous)
        previous = time
    return legs


def split_block(group: CourseClass, runners: list[Runner], courses: Courses,
                slow: int) -> list[str]:
    block = ["Class " + group.name + ", course " + group.course]
    finished = [r for r in runners if r.status == "OK"]
    if len(finished) == 0:
        return block
    labels = courses.courses[group.course] + ["F"]
    all_legs = [legs_of(r) for r in finished]
    # For each leg: the times of all runners, and the place of each time.
    best: list[int] = []
    ranks: list[dict[int, int]] = []
    for leg in range(len(labels)):
        times = sorted([legs[leg] for legs in all_legs])
        rank: dict[int, int] = {}
        for index in range(len(times)):
            if times[index] not in rank:
                rank[times[index]] = index + 1
        best.append(times[0])
        ranks.append(rank)
    for number in range(len(finished)):
        runner = finished[number]
        block.append(str(runner.place) + ". " + runner_title(runner) + " "
                     + duration(runner.time))
        total = 0
        for leg in range(len(labels)):
            time = all_legs[number][leg]
            total += time
            mark = "!" if time * 100 > best[leg] * (100 + slow) else ""
            block.append("    " + labels[leg] + " " + duration(time) + " ("
                         + str(ranks[leg][time]) + ")" + mark + " " + duration(total))
    sum_of_best = 0
    for time in best:
        sum_of_best += time
    block.append("Best legs: " + duration(sum_of_best))
    return block


def splits(options: Options, courses: Courses, entries: dict[str, Entry],
           records: dict[str, Record]) -> None:
    blocks: list[list[str]] = []
    names: list[str] = []
    for group in chosen_classes(options, courses):
        runners = class_runners(group.name, entries, records, courses, -1)
        if len(runners) == 0:
            continue
        blocks.append(split_block(group, runners, courses, options.slow))
        names.append(group.name)
    if not options.has_folder:
        print_blocks(blocks)
        return
    if len(blocks) == 0:
        return
    try:
        os.makedirs(options.folder, exist_ok=True)
    except OSError:
        raise UsageError()
    written: list[str] = []
    for index in range(len(blocks)):
        path = os.path.join(options.folder, names[index] + ".txt")
        write_file(path, blocks[index])
        written.append(path)
    for path in written:
        print("wrote " + path)


def race(options: Options) -> None:
    courses = read_courses(options.files[0])
    entries = read_entries(options.files[1], courses)
    records: dict[str, Record] = {}
    for path in options.files[2:]:
        read_cards(path, records)
    for name in options.classes:
        if name not in courses.classes:
            raise UsageError()
    if options.command == "results":
        results(options, courses, entries, records)
    else:
        splits(options, courses, entries, records)


# ---------------------------------------------------------------- series

class Finish:
    """The line of one runner in the results of one race."""

    def __init__(self, ok: bool, place: int, time: int):
        self.ok = ok
        self.place = place
        self.time = time


def read_results(path: str) -> dict[tuple[str, str, str], Finish]:
    found: dict[tuple[str, str, str], Finish] = {}
    for number, fields in table_rows(path, RESULT_HEADING):
        good = (len(fields) == 8 and all_in(fields[0], NAME_CHARS) and fields[3] != ""
                and fields[4] != "" and fields[5] in STATUSES)
        finish = Finish(False, 0, 0)
        if good and fields[5] == "OK":
            good = is_number(fields[1]) and parse_duration(fields[6]) >= 0
            if good:
                finish = Finish(True, int(fields[1]), parse_duration(fields[6]))
                good = finish.place >= 1
        if not good or (fields[0], fields[3], fields[4]) in found:
            raise BadLine(path, number)
        found[(fields[0], fields[3], fields[4])] = finish
    return found


def shortest_times(found: dict[tuple[str, str, str], Finish]) -> dict[str, int]:
    shortest: dict[str, int] = {}
    for key in found:
        finish = found[key]
        if finish.ok:
            name = key[0]
            if name not in shortest or finish.time < shortest[name]:
                shortest[name] = finish.time
    return shortest


def points_for(options: Options, finish: Finish, shortest: int) -> int:
    if not finish.ok:
        return 0
    if options.by_time:
        if finish.time == 0:
            return 1000
        return 1000 * shortest // finish.time
    if finish.place <= len(options.table):
        return options.table[finish.place - 1]
    return 0


def series(options: Options) -> None:
    races = [read_results(path) for path in options.files]
    # For each runner the points of each race; -1 where not in the results.
    points: dict[tuple[str, str, str], list[int]] = {}
    for number in range(len(races)):
        shortest = shortest_times(races[number])
        for key in races[number]:
            if key not in points:
                points[key] = [-1] * len(races)
            points[key][number] = points_for(options, races[number][key],
                                             shortest.get(key[0], 0))
    classes: dict[str, list[tuple[int, str, str, str]]] = {}
    for key in points:
        class_name = key[0]
        if len(options.classes) > 0 and class_name not in options.classes:
            continue
        scores = points[key]
        order = sorted([(-scores[i], i) for i in range(len(scores)) if scores[i] >= 0])
        counted = order
        if options.best > 0:
            counted = order[:options.best]
        counting = set([pair[1] for pair in counted])
        total = 0
        cells: list[str] = []
        for i in range(len(scores)):
            if scores[i] < 0:
                cells.append("-")
            elif i in counting:
                total += scores[i]
                cells.append(str(scores[i]))
            else:
                cells.append("(" + str(scores[i]) + ")")
        if class_name not in classes:
            classes[class_name] = []
        classes[class_name].append((-total, key[1], key[2], " ".join(cells)))
    blocks: list[list[str]] = []
    for class_name in sorted(classes):
        rows = sorted(classes[class_name])
        block = ["Class " + class_name + ", " + str(len(rows)) + " runners"]
        place = 0
        for index in range(len(rows)):
            row = rows[index]
            if index == 0 or rows[index - 1][0] != row[0]:
                place = index + 1
            block.append(str(place) + ". " + row[1] + " (" + row[2] + ") " + str(-row[0])
                         + ": " + row[3])
        blocks.append(block)
    print_blocks(blocks)


def main() -> int:
    try:
        options = parse_arguments(sys.argv[1:])
        if options.command == "series":
            series(options)
        else:
            race(options)
    except UsageError:
        sys.stderr.write("usage: orient.py results|splits|series [options] FILES\n")
        return 2
    except BadLine as error:
        print(error.path + ":" + str(error.line) + ": bad line")
        return 1
    return 0


sys.exit(main())
