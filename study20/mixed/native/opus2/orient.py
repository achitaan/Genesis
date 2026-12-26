"""Results, split times and series tables for an orienteering club.

All times and durations are whole numbers of seconds, -1 where there is none.
"""
import os
import sys

DIGITS = "0123456789"
NAME_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-"
STATUSES = ["OK", "MP", "OVER", "NT", "DNF", "DNS"]  # in the order of the results
ENTRIES_HEADING = "card,name,club,class,start"
RESULTS_HEADING = "class,place,card,name,club,status,time,behind"
ALLOWED = {
    "results": ["--class", "--missing", "--csv"],
    "splits": ["--class", "--slow", "--dir"],
    "series": ["--class", "--points", "--table", "--best"],
}


class UsageError(Exception):
    """Wrong usage or a file that cannot be used: exit status 2."""


class FileError(Exception):
    """A line of a file is wrong; the text is printed, exit status 1."""


class BadLine(Exception):
    """Something is not as described."""


class Record:
    """What a card has recorded."""

    def __init__(self, start: int) -> None:
        self.start = start
        self.controls: list[str] = []
        self.times: list[int] = []
        self.finish = -1


class Runner:
    def __init__(self, card: int, name: str, club: str, start: int) -> None:
        self.card = card
        self.name = name
        self.club = club
        self.start = start
        self.status = "DNS"
        self.time = -1
        self.place = 0
        self.behind = 0
        self.missing: list[str] = []
        self.passed: list[int] = []  # start, controls and finish

    def title(self) -> str:
        return f"{self.name} ({self.club})"


class RunnerClass:
    def __init__(self, name: str, course: str, controls: list[str], limit: int) -> None:
        self.name = name
        self.course = course
        self.controls = controls
        self.limit = limit  # in seconds, or -1
        self.runners: list[Runner] = []


class Race:
    def __init__(self) -> None:
        self.courses: dict[str, list[str]] = {}
        self.classes: dict[str, RunnerClass] = {}
        self.cards: set[int] = set()
        self.records: dict[int, Record] = {}


class RaceResult:
    """One line of a RESULTS file."""

    def __init__(self, status: str, place: int, time: int) -> None:
        self.status = status
        self.place = place
        self.time = time


class SeriesRunner:
    def __init__(self, name: str, club: str) -> None:
        self.name = name
        self.club = club
        self.points: list[int] = []  # one per race, -1 if not in the results
        self.counts: list[bool] = []
        self.total = 0


class SeriesClass:
    """The runners of one class, by name and club, with their results in each race."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.runners: dict[tuple[str, str], SeriesRunner] = {}
        self.races: list[dict[tuple[str, str], RaceResult]] = []


class Options:
    def __init__(self) -> None:
        self.command = ""
        self.files: list[str] = []
        self.classes: list[str] = []
        self.missing = -1
        self.csv = ""
        self.has_csv = False
        self.slow = 50
        self.dir = ""
        self.has_dir = False
        self.by_time = False
        self.table = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
        self.best = 0  # 0 for all


# --------------------------------------------------------------- small texts

def require(condition: bool) -> None:
    if not condition:
        raise BadLine()


def consists_of(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


def parse_number(text: str) -> int:
    require(consists_of(text, DIGITS))
    return int(text)


def parse_time(text: str) -> int:
    require(len(text) == 8 and text[2] == ":" and text[5] == ":")
    hours = parse_number(text[0:2])
    minutes = parse_number(text[3:5])
    seconds = parse_number(text[6:8])
    require(hours < 24 and minutes < 60 and seconds < 60)
    return hours * 3600 + minutes * 60 + seconds


def parse_duration(text: str) -> int:
    parts = text.split(":")
    require(len(parts) == 3 and len(parts[1]) == 2 and len(parts[2]) == 2)
    require(len(parts[0]) == 1 or not parts[0].startswith("0"))
    hours = parse_number(parts[0])
    minutes = parse_number(parts[1])
    seconds = parse_number(parts[2])
    require(minutes < 60 and seconds < 60)
    return hours * 3600 + minutes * 60 + seconds


def format_duration(seconds: int) -> str:
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def parse_card(text: str) -> int:
    require(not text.startswith("0"))
    return parse_number(text)


def parse_control(text: str) -> str:
    require(consists_of(text, DIGITS) and not text.startswith("0") and len(text) <= 3)
    return text


def parse_name(text: str) -> str:
    require(consists_of(text, NAME_CHARS))
    return text


def split_blanks(line: str) -> list[str]:
    return [part for part in line.replace("\t", " ").split(" ") if part != ""]


def split_fields(line: str) -> list[str]:
    return [field.strip(" \t") for field in line.split(",")]


# -------------------------------------------------------------- command line

def set_option(options: Options, name: str, value: str) -> None:
    if name == "--class":
        options.classes.append(value)
    elif name == "--missing":
        options.missing = parse_number(value)
    elif name == "--csv":
        options.csv = value
        options.has_csv = True
    elif name == "--slow":
        options.slow = parse_number(value)
    elif name == "--dir":
        require(value != "")
        options.dir = value
        options.has_dir = True
    elif name == "--points":
        require(value == "place" or value == "time")
        options.by_time = value == "time"
    elif name == "--table":
        options.table = [parse_number(part) for part in value.split(",")]
    else:
        options.best = parse_number(value)
        require(options.best >= 1)


def parse_options(args: list[str]) -> Options:
    options = Options()
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the first argument must be results, splits or series")
    options.command = args[0]
    position = 1
    while position < len(args) and args[position].startswith("-"):
        name = args[position]
        if name not in ALLOWED[options.command]:
            raise UsageError("unknown option " + name)
        if position + 1 == len(args):
            raise UsageError("missing value of " + name)
        try:
            set_option(options, name, args[position + 1])
        except BadLine:
            raise UsageError("wrong value of " + name)
        position += 2
    options.files = args[position:]
    fewest = 1 if options.command == "series" else 3
    if len(options.files) < fewest:
        raise UsageError("wrong number of files")
    return options


# --------------------------------------------------------------- input files

def read_lines(path: str) -> list[str]:
    """The lines of a file without blanks at both ends."""
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)
    lines = [line.strip(" \t") for line in text.split("\n")]
    if text == "" or text.endswith("\n"):
        lines.pop()
    return lines


def bad_line(path: str, number: int) -> FileError:
    return FileError(f"{path}:{number}: bad line")


def skip_heading(path: str, lines: list[str], heading: str) -> int:
    """The number of lines up to the heading."""
    number = 0
    for line in lines:
        number += 1
        if line == heading:
            return number
        if line != "":
            raise bad_line(path, number)
    raise bad_line(path, len(lines) + 1)


def read_course_line(race: Race, parts: list[str]) -> None:
    require(len(parts) >= 3)
    name = parse_name(parts[1])
    if parts[0] == "course":
        require(name not in race.courses)
        race.courses[name] = [parse_control(part) for part in parts[2:]]
        return
    require(parts[0] == "class" and name not in race.classes and parts[2] in race.courses)
    limit = -1
    if len(parts) > 3:
        require(len(parts) == 5 and parts[3] == "limit")
        limit = parse_number(parts[4]) * 60
    race.classes[name] = RunnerClass(name, parts[2], race.courses[parts[2]], limit)


def read_courses(race: Race, path: str) -> None:
    number = 0
    for line in read_lines(path):
        number += 1
        comment = line.find("#")
        if comment >= 0:
            line = line[:comment]
        parts = split_blanks(line)
        if len(parts) == 0:
            continue
        try:
            read_course_line(race, parts)
        except BadLine:
            raise bad_line(path, number)


def read_entry(race: Race, fields: list[str]) -> None:
    require(len(fields) == 5)
    card = parse_card(fields[0])
    require(card not in race.cards and fields[1] != "" and fields[2] != "")
    require(fields[3] in race.classes)
    start = -1
    if fields[4] != "":
        start = parse_time(fields[4])
    race.cards.add(card)
    race.classes[fields[3]].runners.append(Runner(card, fields[1], fields[2], start))


def read_entries(race: Race, path: str) -> None:
    lines = read_lines(path)
    for i in range(skip_heading(path, lines, ENTRIES_HEADING), len(lines)):
        if lines[i] == "":
            continue
        try:
            read_entry(race, split_fields(lines[i]))
        except BadLine:
            raise bad_line(path, i + 1)


def read_record(race: Race, parts: list[str]) -> None:
    card = parse_card(parts[0])
    record = Record(-1)
    before = 0
    for i in range(1, len(parts)):
        equals = parts[i].find("=")
        require(equals > 0)
        key = parts[i][:equals]
        time = parse_time(parts[i][equals + 1:])
        require(time >= before)
        before = time
        if key == "S":
            require(i == 1)
            record.start = time
        elif key == "F":
            require(i == len(parts) - 1)
            record.finish = time
        else:
            record.controls.append(parse_control(key))
            record.times.append(time)
    race.records[card] = record


def read_cards(race: Race, path: str) -> None:
    number = 0
    for line in read_lines(path):
        number += 1
        if line == "":
            continue
        try:
            read_record(race, split_blanks(line))
        except BadLine:
            raise bad_line(path, number)


# ------------------------------------------------------------ the race itself

def follow_course(runner: Runner, controls: list[str], record: Record) -> None:
    """Look for the controls of the course in their order."""
    following = 0  # the first punch that may be used
    for control in controls:
        found = -1
        for i in range(following, len(record.controls)):
            if record.controls[i] == control:
                found = i
                break
        if found < 0:
            runner.missing.append(control)
        else:
            runner.passed.append(record.times[found])
            following = found + 1


def judge(runner: Runner, group: RunnerClass, record: Record, penalty: int) -> str:
    """The status of a runner with a record; sets also the time."""
    if record.finish < 0:
        return "DNF"
    start = record.start if record.start >= 0 else runner.start
    runner.passed.append(start)
    follow_course(runner, group.controls, record)
    runner.passed.append(record.finish)
    if len(runner.missing) > 0 and penalty < 0:
        return "MP"
    first = record.times[0] if len(record.times) > 0 else record.finish
    if start < 0 or start > first:
        return "NT"
    runner.time = record.finish - start
    if len(runner.missing) > 0:
        runner.time += len(runner.missing) * penalty
    if group.limit >= 0 and runner.time > group.limit:
        return "OVER"
    return "OK"


def rank_runners(group: RunnerClass) -> None:
    """Order the runners of a class and set the places."""
    group.runners.sort(key=lambda r: (STATUSES.index(r.status),
                                      r.time if r.status == "OK" else 0, r.name, r.card))
    finished = [runner for runner in group.runners if runner.status == "OK"]
    for i in range(len(finished)):
        runner = finished[i]
        runner.place = i + 1
        if i > 0 and finished[i - 1].time == runner.time:
            runner.place = finished[i - 1].place
        runner.behind = runner.time - finished[0].time


def read_race(options: Options) -> Race:
    race = Race()
    read_courses(race, options.files[0])
    read_entries(race, options.files[1])
    for path in options.files[2:]:
        read_cards(race, path)
    for name in options.classes:
        if name not in race.classes:
            raise UsageError("no class " + name)
    for group in race.classes.values():
        for runner in group.runners:
            if runner.card in race.records:
                record = race.records[runner.card]
                runner.status = judge(runner, group, record, options.missing)
        rank_runners(group)
    return race


def chosen_classes(race: Race, options: Options) -> list[RunnerClass]:
    chosen: list[RunnerClass] = []
    for group in race.classes.values():
        if len(options.classes) > 0 and group.name not in options.classes:
            continue
        if len(group.runners) > 0:
            chosen.append(group)
    return chosen


# -------------------------------------------------------------------- output

def write_file(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as file:
            for line in lines:
                file.write(line + "\n")
    except OSError:
        raise UsageError("cannot write " + path)


def join_sections(sections: list[list[str]]) -> list[str]:
    """The lines of all sections with a blank line between two of them."""
    lines: list[str] = []
    for section in sections:
        if len(lines) > 0:
            lines.append("")
        lines += section
    return lines


def result_line(runner: Runner) -> str:
    if runner.status != "OK":
        line = f"-. {runner.title()} {runner.status}"
        if runner.status == "MP":
            line += " " + " ".join(runner.missing)
        return line
    line = f"{runner.place}. {runner.title()} {format_duration(runner.time)}"
    if runner.place > 1:
        line += " +" + format_duration(runner.behind)
    if len(runner.missing) > 0:
        line += f" ({len(runner.missing)} missing)"
    return line


def csv_line(group: RunnerClass, runner: Runner) -> str:
    place = ""
    time = ""
    behind = ""
    if runner.status == "OK":
        place = str(runner.place)
        time = format_duration(runner.time)
        behind = format_duration(runner.behind)
    return ",".join([group.name, place, str(runner.card), runner.name, runner.club,
                     runner.status, time, behind])


def run_results(options: Options) -> list[str]:
    race = read_race(options)
    sections: list[list[str]] = []
    csv = [RESULTS_HEADING]
    for group in chosen_classes(race, options):
        section = [f"Class {group.name}, course {group.course}, {len(group.runners)} runners"]
        for runner in group.runners:
            section.append(result_line(runner))
            csv.append(csv_line(group, runner))
        sections.append(section)
    unknown = [card for card in race.records if card not in race.cards]
    if len(unknown) > 0:
        unknown.sort()
        sections.append(["Unknown cards: " + " ".join([str(card) for card in unknown])])
    if options.has_csv:
        write_file(options.csv, csv)
    return join_sections(sections)


def split_lines(group: RunnerClass, slow: int) -> list[str]:
    lines = [f"Class {group.name}, course {group.course}"]
    finished = [runner for runner in group.runners if runner.status == "OK"]
    if len(finished) == 0:
        return lines
    controls = group.controls + ["F"]
    legs: list[list[int]] = []  # for each leg the times of all runners
    best = 0
    for i in range(len(controls)):
        times = [runner.passed[i + 1] - runner.passed[i] for runner in finished]
        legs.append(times)
        best += min(times)
    for r in range(len(finished)):
        runner = finished[r]
        lines.append(f"{runner.place}. {runner.title()} {format_duration(runner.time)}")
        for i in range(len(controls)):
            leg = legs[i][r]
            rank = 1
            for other in legs[i]:
                if other < leg:
                    rank += 1
            mark = "!" if leg * 100 > min(legs[i]) * (100 + slow) else ""
            total = format_duration(runner.passed[i + 1] - runner.passed[0])
            lines.append(f"    {controls[i]} {format_duration(leg)} ({rank}){mark} {total}")
    lines.append("Best legs: " + format_duration(best))
    return lines


def run_splits(options: Options) -> list[str]:
    race = read_race(options)
    chosen = chosen_classes(race, options)
    if not options.has_dir:
        return join_sections([split_lines(group, options.slow) for group in chosen])
    output: list[str] = []
    for group in chosen:
        try:
            os.makedirs(options.dir, exist_ok=True)
        except OSError:
            raise UsageError("cannot create " + options.dir)
        path = f"{options.dir}/{group.name}.txt"
        write_file(path, split_lines(group, options.slow))
        output.append("wrote " + path)
    return output


# ---------------------------------------------------------------- the series

def read_result(classes: dict[str, SeriesClass], race: int, fields: list[str]) -> None:
    require(len(fields) == 8)
    name = parse_name(fields[0])
    require(fields[3] != "" and fields[4] != "" and fields[5] in STATUSES)
    place = 0
    time = 0
    if fields[5] == "OK":
        place = parse_number(fields[1])
        require(place >= 1)
        time = parse_duration(fields[6])
    if name not in classes:
        classes[name] = SeriesClass(name)
    group = classes[name]
    while len(group.races) <= race:
        group.races.append({})
    key = (fields[3], fields[4])
    require(key not in group.races[race])
    group.races[race][key] = RaceResult(fields[5], place, time)
    if key not in group.runners:
        group.runners[key] = SeriesRunner(fields[3], fields[4])


def points_for(result: RaceResult, shortest: int, options: Options) -> int:
    if result.status != "OK":
        return 0
    if options.by_time:
        if result.time == 0:
            return 1000
        return 1000 * shortest // result.time
    if result.place > len(options.table):
        return 0
    return options.table[result.place - 1]


def add_points(group: SeriesClass, races: int, options: Options) -> None:
    for race in range(races):
        results: dict[tuple[str, str], RaceResult] = {}
        if race < len(group.races):
            results = group.races[race]
        times = [result.time for result in results.values() if result.status == "OK"]
        shortest = min(times) if len(times) > 0 else 0
        for key in group.runners:
            points = -1
            if key in results:
                points = points_for(results[key], shortest, options)
            group.runners[key].points.append(points)


def choose_best(runner: SeriesRunner, best: int) -> None:
    """Mark the races that count and add them up."""
    order = [i for i in range(len(runner.points)) if runner.points[i] >= 0]
    order.sort(key=lambda i: (-runner.points[i], i))
    if best > 0:
        order = order[:best]
    for i in range(len(runner.points)):
        runner.counts.append(i in order)
        if i in order:
            runner.total += runner.points[i]


def series_section(group: SeriesClass) -> list[str]:
    runners = list(group.runners.values())
    runners.sort(key=lambda r: (-r.total, r.name, r.club))
    lines = [f"Class {group.name}, {len(runners)} runners"]
    place = 0
    for i in range(len(runners)):
        runner = runners[i]
        if i == 0 or runner.total != runners[i - 1].total:
            place = i + 1
        cells: list[str] = []
        for race in range(len(runner.points)):
            if runner.points[race] < 0:
                cells.append("-")
            elif runner.counts[race]:
                cells.append(str(runner.points[race]))
            else:
                cells.append(f"({runner.points[race]})")
        lines.append(f"{place}. {runner.name} ({runner.club}) {runner.total}: " + " ".join(cells))
    return lines


def run_series(options: Options) -> list[str]:
    classes: dict[str, SeriesClass] = {}
    for race in range(len(options.files)):
        path = options.files[race]
        lines = read_lines(path)
        for i in range(skip_heading(path, lines, RESULTS_HEADING), len(lines)):
            if lines[i] == "":
                continue
            try:
                read_result(classes, race, split_fields(lines[i]))
            except BadLine:
                raise bad_line(path, i + 1)
    sections: list[list[str]] = []
    for name in sorted(classes):
        if len(options.classes) > 0 and name not in options.classes:
            continue
        group = classes[name]
        add_points(group, len(options.files), options)
        for runner in group.runners.values():
            choose_best(runner, options.best)
        sections.append(series_section(group))
    return join_sections(sections)


def main() -> int:
    try:
        options = parse_options(sys.argv[1:])
        if options.command == "results":
            lines = run_results(options)
        elif options.command == "splits":
            lines = run_splits(options)
        else:
            lines = run_series(options)
    except UsageError as error:
        print("orient: " + str(error), file=sys.stderr)
        return 2
    except FileError as error:
        print(str(error))
        return 1
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
