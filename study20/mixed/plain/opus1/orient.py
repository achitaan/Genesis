"""Results, split times and series tables for an orienteering club.

  orient.py results [options] COURSES ENTRIES CARDS...
  orient.py splits  [options] COURSES ENTRIES CARDS...
  orient.py series  [options] RESULTS...
"""
import os
import re
import sys
from collections import namedtuple

STATUSES = ("OK", "MP", "OVER", "NT", "DNF", "DNS")      # as they are listed
ENTRIES_HEADING = "card,name,club,class,start"
RESULTS_HEADING = "class,place,card,name,club,status,time,behind"

RaceClass = namedtuple("RaceClass", "name course controls limit")
Entry = namedtuple("Entry", "card name club class_name start")
Record = namedtuple("Record", "start punches finish")     # punches: pairs
SeriesLine = namedtuple("SeriesLine", "class_name name club status place time")


class UsageError(Exception):
    """Exit status 2, nothing on stdout."""


class BadLine(Exception):
    """A line of an input file is not as described."""


# ---------------------------------------------------------- small parts

def require(condition):
    if not condition:
        raise BadLine


def is_number(text):
    return bool(re.fullmatch("[0-9]+", text))


def is_name(text):
    return bool(re.fullmatch("[A-Za-z0-9-]+", text))


def parse_card(text):
    require(re.fullmatch("[1-9][0-9]*", text))
    return int(text)


def parse_control(text):
    require(re.fullmatch("[1-9][0-9]{0,2}", text))
    return int(text)


def parse_time(text):
    """A time of day in seconds."""
    match = re.fullmatch("([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])", text)
    require(match)
    return seconds(match)


def parse_duration(text):
    match = re.fullmatch("(0|[1-9][0-9]*):([0-5][0-9]):([0-5][0-9])", text)
    require(match)
    return seconds(match)


def seconds(match):
    hours, minutes, rest = map(int, match.groups())
    return hours * 3600 + minutes * 60 + rest


def duration(time):
    return f"{time // 3600}:{time // 60 % 60:02}:{time % 60:02}"


def places(values):
    """The place of each value: 1 plus the number of smaller ones."""
    first = {}
    for index, value in enumerate(sorted(values), 1):
        first.setdefault(value, index)
    return [first[value] for value in values]


# --------------------------------------------------------- command line

def number_value(least):
    def parse(text):
        if not is_number(text) or int(text) < least:
            raise ValueError(text)
        return int(text)
    return parse


def name_value(text):
    if not is_name(text):
        raise ValueError(text)
    return text


def points_value(text):
    if text not in ("place", "time"):
        raise ValueError(text)
    return text


def table_value(text):
    return [number_value(0)(part) for part in text.split(",")]


DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

# option: (how its value is read, default)
OPTIONS = {
    "results": {"--class": (name_value, None), "--csv": (str, None),
                "--missing": (number_value(0), None)},
    "splits": {"--class": (name_value, None), "--dir": (str, None),
               "--slow": (number_value(0), 50)},
    "series": {"--class": (name_value, None), "--best": (number_value(1), None),
               "--points": (points_value, "place"),
               "--table": (table_value, DEFAULT_TABLE)},
}
LEAST_FILES = {"results": 3, "splits": 3, "series": 1}


def parse_arguments(args):
    """Return the command, the options and the files. The value of --class is
    a list of all classes given, or None."""
    if not args or args[0] not in OPTIONS:
        raise UsageError("expected a command: " + ", ".join(OPTIONS))
    command, known = args[0], OPTIONS[args[0]]
    options = {name: default for name, (_, default) in known.items()}
    position = 1
    while position < len(args) and args[position].startswith("-"):
        option = args[position]
        if option not in known:
            raise UsageError(f"unknown option {option}")
        if position + 1 == len(args):
            raise UsageError(f"{option} needs a value")
        try:
            value = known[option][0](args[position + 1])
        except ValueError:
            raise UsageError(f"{option}: wrong value") from None
        if option == "--class":
            value = (options[option] or []) + [value]
        options[option] = value
        position += 2
    files = args[position:]
    if len(files) < LEAST_FILES[command]:
        raise UsageError("too few files")
    return command, options, files


# --------------------------------------------------------- input files

def read_file(path, parse, heading=None, comments=False):
    """Call `parse` for each line that is not blank, after the heading if
    there is one, and return the results."""
    with open(path, encoding="utf-8", errors="surrogateescape") as file:
        lines = file.read().split("\n")
    if lines[-1] == "":
        lines.pop()
    results = []
    for number, line in enumerate(lines, 1):
        if comments:
            line = line.partition("#")[0]
        line = line.strip(" \t")
        if not line:
            continue
        try:
            if heading is not None:
                require(line == heading)
                heading = None
            else:
                results.append(parse(line))
        except BadLine:
            raise BadLine(f"{path}:{number}: bad line") from None
    if heading is not None:
        raise BadLine(f"{path}:{len(lines) + 1}: bad line")
    return results


def words_of(line):
    return re.findall("[^ \t]+", line)


def fields_of(line, count):
    fields = [field.strip(" \t") for field in line.split(",")]
    require(len(fields) == count)
    return fields


def read_courses(path):
    """Return the RaceClasses by name."""
    courses, classes = {}, {}

    def parse(line):
        keyword, *words = words_of(line)
        require(len(words) >= 2 and is_name(words[0]))
        name = words[0]
        if keyword == "course":
            require(name not in courses)
            courses[name] = [parse_control(word) for word in words[1:]]
            return
        require(keyword == "class" and name not in classes)
        require(words[1] in courses)
        limit = None
        if len(words) > 2:
            require(len(words) == 4 and words[2] == "limit"
                    and is_number(words[3]))
            limit = int(words[3]) * 60
        classes[name] = RaceClass(name, words[1], courses[words[1]], limit)

    read_file(path, parse, comments=True)
    return classes


def read_entries(path, classes):
    """Return the Entries by card."""
    entries = {}

    def parse(line):
        card, name, club, class_name, start = fields_of(line, 5)
        card = parse_card(card)
        require(card not in entries and name and club and class_name in classes)
        entries[card] = Entry(card, name, club, class_name,
                              parse_time(start) if start else None)

    read_file(path, parse, heading=ENTRIES_HEADING)
    return entries


def parse_record(line):
    """Return the card and the Record."""
    card, *words = words_of(line)
    card = parse_card(card)
    marks = []
    for word in words:
        mark, equals, time = word.partition("=")
        require(equals)
        marks.append((mark, parse_time(time)))
    times = [time for _, time in marks]
    require(times == sorted(times))
    start = finish = None
    if marks and marks[0][0] == "S":
        start = marks.pop(0)[1]
    if marks and marks[-1][0] == "F":
        finish = marks.pop()[1]
    punches = [(parse_control(mark), time) for mark, time in marks]
    return card, Record(start, punches, finish)


def read_race(files):
    """Return classes, entries and the last record of each card."""
    classes = read_courses(files[0])
    entries = read_entries(files[1], classes)
    records = {}
    for path in files[2:]:
        records.update(read_file(path, parse_record))
    return classes, entries, records


# -------------------------------------------------- results of a runner

class Runner:
    """An entry with its result; `penalty` is the time in seconds for each
    missing control, or None if none may be missing."""

    def __init__(self, entry, race_class, record, penalty):
        self.entry = entry
        self.start = entry.start
        self.time = None              # without a start or finish: None
        self.missing = []             # controls
        self.control_times = []       # of the controls that were found
        self.place = None
        self.behind = None
        if record is None:
            self.status = "DNS"
            return
        if record.start is not None:
            self.start = record.start
        self.find_controls(race_class.controls, record.punches)
        if record.finish is None:
            self.status = "DNF"
        elif self.missing and penalty is None:
            self.status = "MP"
        elif self.start is None or self.start > (
                record.punches[0][1] if record.punches else record.finish):
            self.status = "NT"
        else:
            self.finish = record.finish
            self.time = (record.finish - self.start
                         + len(self.missing) * (penalty or 0))
            late = race_class.limit is not None and self.time > race_class.limit
            self.status = "OVER" if late else "OK"

    def find_controls(self, controls, punches):
        position = 0
        for control in controls:
            for index in range(position, len(punches)):
                if punches[index][0] == control:
                    self.control_times.append(punches[index][1])
                    position = index + 1
                    break
            else:
                self.missing.append(control)

    @property
    def order(self):
        return (STATUSES.index(self.status),
                self.time if self.status == "OK" else 0,
                self.entry.name, self.entry.card)

    @property
    def title(self):
        place = "-" if self.place is None else self.place
        return f"{place}. {self.entry.name} ({self.entry.club})"

    def legs(self):
        """The times of the legs of a runner with all controls."""
        times = [self.start, *self.control_times, self.finish]
        return [b - a for a, b in zip(times, times[1:])]


def rank_classes(classes, entries, records, chosen, penalty=None):
    """Return pairs of a class and its Runners in order, for each of the
    chosen classes (None: all) that has runners."""
    for name in chosen or []:
        if name not in classes:
            raise UsageError(f"no class {name}")
    members = {name: [] for name in classes
               if chosen is None or name in chosen}
    for entry in entries.values():
        if entry.class_name in members:
            members[entry.class_name].append(Runner(
                entry, classes[entry.class_name], records.get(entry.card),
                penalty))
    result = []
    for name, runners in members.items():
        if not runners:
            continue
        runners.sort(key=lambda runner: runner.order)
        finished = [r for r in runners if r.status == "OK"]
        for runner, place in zip(finished, places([r.time for r in finished])):
            runner.place = place
            runner.behind = runner.time - finished[0].time
        result.append((classes[name], runners))
    return result


# ------------------------------------------------------------- commands
# Each returns blocks of lines, between which a blank line is printed.

def write_file(path, lines):
    with open(path, "w", encoding="utf-8", errors="surrogateescape",
              newline="\n") as file:
        file.writelines(line + "\n" for line in lines)


def class_title(race_class):
    return f"Class {race_class.name}, course {race_class.course}"


def results(options, files):
    classes, entries, records = read_race(files)
    ranking = rank_classes(classes, entries, records, options["--class"],
                           options["--missing"])
    blocks = []
    for race_class, runners in ranking:
        blocks.append([f"{class_title(race_class)}, {len(runners)} runners",
                       *map(result_line, runners)])
    unknown = sorted(card for card in records if card not in entries)
    if unknown:
        blocks.append(["Unknown cards: " + " ".join(map(str, unknown))])
    if options["--csv"] is not None:
        write_file(options["--csv"], [RESULTS_HEADING] + [
            csv_line(runner) for _, runners in ranking for runner in runners])
    return blocks


def result_line(runner):
    if runner.status != "OK":
        line = f"{runner.title} {runner.status}"
        if runner.status == "MP":
            line += "".join(f" {control}" for control in runner.missing)
        return line
    line = f"{runner.title} {duration(runner.time)}"
    if runner.place > 1:
        line += f" +{duration(runner.behind)}"
    if runner.missing:
        line += f" ({len(runner.missing)} missing)"
    return line


def csv_line(runner):
    entry = runner.entry
    place = time = behind = ""
    if runner.status == "OK":
        place, time = str(runner.place), duration(runner.time)
        behind = duration(runner.behind)
    return ",".join([entry.class_name, place, str(entry.card), entry.name,
                     entry.club, runner.status, time, behind])


def splits(options, files):
    classes, entries, records = read_race(files)
    ranking = rank_classes(classes, entries, records, options["--class"])
    blocks = [(race_class.name, split_lines(race_class, runners,
                                            options["--slow"]))
              for race_class, runners in ranking]
    folder = options["--dir"]
    if folder is None:
        return [lines for _, lines in blocks]
    written = []
    for name, lines in blocks:
        os.makedirs(folder, exist_ok=True)
        path = f"{folder}/{name}.txt"
        write_file(path, lines)
        written.append(f"wrote {path}")
    return [written] if written else []


def split_lines(race_class, runners, slow_percent):
    lines = [class_title(race_class)]
    runners = [runner for runner in runners if runner.status == "OK"]
    if not runners:
        return lines
    columns = list(zip(*(runner.legs() for runner in runners)))
    best = [min(column) for column in columns]
    ranks = list(zip(*map(places, columns)))
    marks = [*race_class.controls, "F"]
    for runner, runner_ranks in zip(runners, ranks):
        lines.append(f"{runner.title} {duration(runner.time)}")
        total = 0
        for mark, leg, rank, shortest in zip(marks, runner.legs(),
                                             runner_ranks, best):
            total += leg
            slow = leg * 100 > shortest * (100 + slow_percent)
            lines.append(f"    {mark} {duration(leg)} ({rank})"
                         f"{'!' if slow else ''} {duration(total)}")
    return lines + [f"Best legs: {duration(sum(best))}"]


def read_series_file(path):
    seen = set()

    def parse(line):
        fields = fields_of(line, 8)
        class_name, place, _, name, club, status, time, _ = fields
        require(is_name(class_name) and name and club and status in STATUSES)
        require((class_name, name, club) not in seen)
        seen.add((class_name, name, club))
        if status != "OK":
            return SeriesLine(class_name, name, club, status, None, None)
        require(is_number(place) and int(place) >= 1)
        return SeriesLine(class_name, name, club, status, int(place),
                          parse_duration(time))

    return read_file(path, parse, heading=RESULTS_HEADING)


def series(options, files):
    races = [read_series_file(path) for path in files]
    classes = {}        # name -> (runner's name, club) -> points in each race
    for number, lines in enumerate(races):
        points = race_points(lines, options)
        for line, value in zip(lines, points):
            runners = classes.setdefault(line.class_name, {})
            row = runners.setdefault((line.name, line.club),
                                     [None] * len(races))
            row[number] = value
    chosen = options["--class"]
    return [series_block(name, runners, options["--best"])
            for name, runners in sorted(classes.items())
            if chosen is None or name in chosen]


def race_points(lines, options):
    """The points for each line of one race."""
    best = {}
    for line in lines:
        if line.status == "OK":
            best[line.class_name] = min(line.time,
                                        best.get(line.class_name, line.time))
    table = options["--table"]
    points = []
    for line in lines:
        if line.status != "OK":
            points.append(0)
        elif options["--points"] == "place":
            points.append(table[line.place - 1] if line.place <= len(table)
                          else 0)
        elif line.time == 0:
            points.append(1000)
        else:
            points.append(1000 * best[line.class_name] // line.time)
    return points


def series_block(class_name, runners, best_count):
    rows = []
    for (name, club), points in runners.items():
        present = [i for i, value in enumerate(points) if value is not None]
        present.sort(key=lambda i: (-points[i], i))
        counting = present[:best_count]
        total = sum(points[i] for i in counting)
        cells = ["-" if value is None else str(value) if i in counting
                 else f"({value})" for i, value in enumerate(points)]
        rows.append((-total, name, club, " ".join(cells)))
    rows.sort()
    lines = [f"Class {class_name}, {len(rows)} runners"]
    for place, (total, name, club, cells) in zip(
            places([row[0] for row in rows]), rows):
        lines.append(f"{place}. {name} ({club}) {-total}: {cells}")
    return lines


COMMANDS = {"results": results, "splits": splits, "series": series}


def main():
    sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        command, options, files = parse_arguments(sys.argv[1:])
        blocks = COMMANDS[command](options, files)
    except BadLine as error:
        print(error)
        return 1
    except (UsageError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    if blocks:
        print("\n\n".join("\n".join(lines) for lines in blocks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
