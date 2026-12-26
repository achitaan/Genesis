"""Results, split times and series tables for an orienteering club."""

import os
import re
import sys

NAME = "[A-Za-z0-9-]+"
CONTROL = "[1-9][0-9]{0,2}"
CARD = "[1-9][0-9]*"
NUMBER = "[0-9]+"
TIME = re.compile("([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])")
DURATION = re.compile("(0|[1-9][0-9]*):([0-5][0-9]):([0-5][0-9])")

ENTRIES_HEADING = "card,name,club,class,start"
RESULTS_HEADING = "class,place,card,name,club,status,time,behind"
STATUSES = ("OK", "MP", "OVER", "NT", "DNF", "DNS")  # in the order of the results

DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]


class UsageError(Exception):
    """Wrong command line: exit status 2."""


class BadLine(Exception):
    """A line of an input file is not as described: exit status 1."""


class Faulty(Exception):
    """Raised while reading a line that is not as described."""


def require(condition):
    if not condition:
        raise Faulty


def seconds(pattern, text):
    match = pattern.fullmatch(text)
    require(match)
    return int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3])


def duration(time):
    return "%d:%02d:%02d" % (time // 3600, time // 60 % 60, time % 60)


# ---- input files ----

def read_file(name, handle, heading=None, comments=False):
    """Call handle with each line that is not blank, without the blanks at its ends.

    If a heading is given, the first such line must be equal to it.
    """
    with open(name, encoding="utf-8", errors="surrogateescape", newline="") as file:
        lines = file.read().replace("\r\n", "\n").split("\n")
    if not lines[-1]:
        lines.pop()
    for number, line in enumerate(lines, 1):
        if comments:
            line = line.split("#", 1)[0]
        line = line.strip(" \t")
        if not line:
            continue
        try:
            if heading is None:
                handle(line)
            else:
                require(line == heading)
                heading = None
        except Faulty:
            raise BadLine("%s:%d: bad line" % (name, number)) from None
    if heading is not None:
        raise BadLine("%s:%d: bad line" % (name, len(lines) + 1))


def fields(line, count):
    parts = [part.strip(" \t") for part in line.split(",")]
    require(len(parts) == count)
    return parts


class RaceClass:
    def __init__(self, name, course, controls, limit):
        self.name = name
        self.course = course
        self.controls = controls
        self.limit = limit     # in seconds, or None
        self.runners = []


class Record:
    def __init__(self, start, punches, finish):
        self.start = start
        self.punches = punches  # pairs (control, time)
        self.finish = finish


def read_courses(name):
    """The classes by name."""
    courses = {}
    classes = {}

    def handle(line):
        words = re.findall("[^ \t]+", line)
        require(len(words) >= 3 and re.fullmatch(NAME, words[1]))
        if words[0] == "course":
            require(words[1] not in courses)
            require(all(re.fullmatch(CONTROL, word) for word in words[2:]))
            courses[words[1]] = words[2:]
        else:
            require(words[0] == "class" and words[1] not in classes and words[2] in courses)
            limit = None
            if len(words) > 3:
                require(len(words) == 5 and words[3] == "limit"
                        and re.fullmatch(NUMBER, words[4]))
                limit = int(words[4]) * 60
            classes[words[1]] = RaceClass(words[1], words[2], courses[words[2]], limit)

    read_file(name, handle, comments=True)
    return classes


def read_entries(name, classes):
    """The runners by card; they are also added to their classes."""
    runners = {}

    def handle(line):
        card, runner, club, class_name, start = fields(line, 5)
        require(re.fullmatch(CARD, card) and card not in runners)
        require(runner and club and class_name in classes)
        start = seconds(TIME, start) if start else None
        runners[card] = Runner(card, runner, club, start, classes[class_name])
        classes[class_name].runners.append(runners[card])

    read_file(name, handle, ENTRIES_HEADING)
    return runners


def read_cards(name, records):
    """Add the records of a file to the dict card -> Record."""
    def handle(line):
        card, *words = re.findall("[^ \t]+", line)
        require(re.fullmatch(CARD, card))
        marks = []
        for word in words:
            key, equals, time = word.partition("=")
            require(equals)
            marks.append((key, seconds(TIME, time)))
        times = [time for _, time in marks]
        require(times == sorted(times))
        start = marks.pop(0)[1] if marks and marks[0][0] == "S" else None
        finish = marks.pop()[1] if marks and marks[-1][0] == "F" else None
        require(all(re.fullmatch(CONTROL, key) for key, _ in marks))
        records[card] = Record(start, marks, finish)

    read_file(name, handle)


# ---- the result of a runner ----

class Runner:
    def __init__(self, card, name, club, start, race_class):
        self.card = card
        self.name = name
        self.club = club
        self.start = start
        self.race_class = race_class
        self.status = "DNS"
        self.time = None      # only with status OK, like place and behind
        self.place = None
        self.behind = None
        self.found = []       # times at the controls found
        self.missing = []     # controls not found
        self.finish = None

    def evaluate(self, record, penalty):
        """Work out status and time. penalty is in seconds for each missing control or None."""
        if record is None:
            return
        self.look_for_controls(record.punches)
        self.finish = record.finish
        if record.start is not None:
            self.start = record.start
        if record.finish is None:
            self.status = "DNF"
        elif self.missing and penalty is None:
            self.status = "MP"
        elif self.start is None or self.start > (record.punches or [(None, record.finish)])[0][1]:
            self.status = "NT"
        else:
            time = record.finish - self.start + len(self.missing) * (penalty or 0)
            limit = self.race_class.limit
            if limit is not None and time > limit:
                self.status = "OVER"
            else:
                self.status = "OK"
                self.time = time

    def look_for_controls(self, punches):
        position = 0
        for control in self.race_class.controls:
            for index in range(position, len(punches)):
                if punches[index][0] == control:
                    self.found.append(punches[index][1])
                    position = index + 1
                    break
            else:
                self.missing.append(control)

    @property
    def title(self):
        """The runner as printed in front of a time or status."""
        place = "-" if self.place is None else self.place
        return "%s. %s (%s) " % (place, self.name, self.club)

    @property
    def legs(self):
        """The times of the legs of a runner with status OK who found all controls."""
        moments = [self.start] + self.found + [self.finish]
        return [end - start for start, end in zip(moments, moments[1:])]


def rank(value, values):
    """1 plus the number of smaller values."""
    return 1 + sum(other < value for other in values)


def read_race(files, options):
    """Return the chosen classes that have runners, all runners in order, and unknown cards."""
    courses, entries, *cards = files
    classes = read_courses(courses)
    runners = read_entries(entries, classes)
    records = {}
    for name in cards:
        read_cards(name, records)
    chosen = options["--class"]
    for name in chosen:
        if name not in classes:
            raise UsageError("no class " + name)
    for card, runner in runners.items():
        runner.evaluate(records.get(card), options.get("--missing"))
    result = [race_class for race_class in classes.values()
              if race_class.runners and (not chosen or race_class.name in chosen)]
    for race_class in result:
        race_class.runners.sort(key=lambda runner: (
            STATUSES.index(runner.status), runner.time or 0, runner.name, int(runner.card)))
        first = race_class.runners[0]
        for index, runner in enumerate(race_class.runners):
            if runner.status == "OK":
                before = race_class.runners[index - 1]
                tied = index > 0 and before.time == runner.time
                runner.place = before.place if tied else index + 1
                runner.behind = runner.time - first.time
    return result, sorted((card for card in records if card not in runners), key=int)


# ---- commands: each returns the lines to print ----

def join_blocks(blocks):
    """Put a blank line between blocks of lines."""
    lines = []
    for block in blocks:
        if lines and block:
            lines.append("")
        lines += block
    return lines


def results(options, files):
    classes, unknown = read_race(files, options)
    blocks = []
    table = [RESULTS_HEADING]
    for race_class in classes:
        block = ["Class %s, course %s, %d runners"
                 % (race_class.name, race_class.course, len(race_class.runners))]
        for runner in race_class.runners:
            block.append(result_line(runner))
            timed = ["", ""]
            if runner.status == "OK":
                timed = [duration(runner.time), duration(runner.behind)]
            table.append(",".join([race_class.name, str(runner.place or ""), runner.card,
                                   runner.name, runner.club, runner.status] + timed))
        blocks.append(block)
    if unknown:
        blocks.append(["Unknown cards: " + " ".join(unknown)])
    if options["--csv"] is not None:
        write_file(options["--csv"], table)
    return join_blocks(blocks)


def result_line(runner):
    if runner.status != "OK":
        missing = runner.missing if runner.status == "MP" else []
        return runner.title + " ".join([runner.status] + missing)
    line = runner.title + duration(runner.time)
    if runner.place > 1:
        line += " +" + duration(runner.behind)
    if runner.missing:
        line += " (%d missing)" % len(runner.missing)
    return line


def splits(options, files):
    classes, _ = read_race(files, options)
    blocks = [splits_block(race_class, options["--slow"]) for race_class in classes]
    folder = options["--dir"]
    if folder is None:
        return join_blocks(blocks)
    names = ["%s/%s.txt" % (folder, race_class.name) for race_class in classes]
    if names:
        os.makedirs(folder, exist_ok=True)
    for name, block in zip(names, blocks):
        write_file(name, block)
    return ["wrote " + name for name in names]


def splits_block(race_class, percent):
    lines = ["Class %s, course %s" % (race_class.name, race_class.course)]
    runners = [runner for runner in race_class.runners if runner.status == "OK"]
    if not runners:
        return lines
    columns = list(zip(*(runner.legs for runner in runners)))  # for each leg all its times
    best = [min(column) for column in columns]
    for runner in runners:
        lines.append(runner.title + duration(runner.time))
        total = 0
        for control, leg, column, shortest in zip(race_class.controls + ["F"], runner.legs,
                                                  columns, best):
            total += leg
            slow = leg * 100 > shortest * (100 + percent)
            lines.append("    %s %s (%d)%s %s" % (control, duration(leg), rank(leg, column),
                                                  "!" * slow, duration(total)))
    return lines + ["Best legs: " + duration(sum(best))]


def read_results(name):
    """The results of a race: (class, name, club) -> (place, time), or None if not OK."""
    race = {}

    def handle(line):
        class_name, place, _, runner, club, status, time, _ = fields(line, 8)
        key = (class_name, runner, club)
        require(re.fullmatch(NAME, class_name) and runner and club and status in STATUSES)
        require(key not in race)
        race[key] = None
        if status == "OK":
            require(re.fullmatch(NUMBER, place) and int(place) >= 1)
            race[key] = (int(place), seconds(DURATION, time))

    read_file(name, handle, RESULTS_HEADING)
    return race


def race_points(race, options):
    """The points of each runner in a race."""
    best = {}  # class -> shortest time
    for key, result in race.items():
        if result:
            best[key[0]] = min(result[1], best.get(key[0], result[1]))
    points = {}
    for key, result in race.items():
        if not result:
            points[key] = 0
        elif options["--points"] == "time":
            points[key] = 1000 * best[key[0]] // result[1] if result[1] else 1000
        else:
            table = options["--table"]
            points[key] = table[result[0] - 1] if result[0] <= len(table) else 0
    return points


def series(options, files):
    races = [race_points(race, options) for race in [read_results(name) for name in files]]
    classes = {}  # class -> list of (-total, name, club, texts of the points)
    for key in dict.fromkeys(key for race in races for key in race):
        class_name, runner, club = key
        if options["--class"] and class_name not in options["--class"]:
            continue
        points = [race.get(key) for race in races]
        run = [index for index, value in enumerate(points) if value is not None]
        run.sort(key=lambda index: -points[index])  # stable: earlier races first
        counting = run[:options["--best"]]
        texts = ["-" if value is None else str(value) if index in counting else "(%d)" % value
                 for index, value in enumerate(points)]
        total = sum(points[index] for index in counting)
        classes.setdefault(class_name, []).append((-total, runner, club, texts))
    blocks = []
    for class_name, rows in sorted(classes.items()):
        rows.sort()
        totals = [row[0] for row in rows]
        block = ["Class %s, %d runners" % (class_name, len(rows))]
        block += ["%d. %s (%s) %d: %s" % (totals.index(total) + 1, runner, club, -total,
                                          " ".join(texts))
                  for total, runner, club, texts in rows]
        blocks.append(block)
    return join_blocks(blocks)


# ---- command line ----

def matching(pattern, convert=str):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise UsageError("wrong value: " + text)
        return convert(text)
    return parse


def number_list(text):
    return [int(part) for part in text.split(",")]


CLASS = {"--class": (matching(NAME), [])}
# For each command: function, least number of files, options with parser and default.
COMMANDS = {
    "results": (results, 3, CLASS | {"--missing": (matching(NUMBER, int), None),
                                     "--csv": (str, None)}),
    "splits": (splits, 3, CLASS | {"--slow": (matching(NUMBER, int), 50),
                                   "--dir": (str, None)}),
    "series": (series, 1, CLASS | {
        "--points": (matching("place|time"), "place"),
        "--table": (matching(NUMBER + "(," + NUMBER + ")*", number_list), DEFAULT_TABLE),
        "--best": (matching("0*[1-9][0-9]*", int), None)}),
}


def parse_arguments(args):
    """Return (function, options, files)."""
    if not args or args[0] not in COMMANDS:
        raise UsageError("the first argument must be results, splits or series")
    function, least, known = COMMANDS[args[0]]
    options = {name: default for name, (_, default) in known.items()}
    options["--class"] = []
    position = 1
    while position < len(args) and args[position].startswith("-"):
        option = args[position]
        if option not in known:
            raise UsageError("unknown option " + option)
        if position + 1 == len(args):
            raise UsageError("no value for " + option)
        value = known[option][0](args[position + 1])
        if option == "--class":
            options[option].append(value)
        else:
            options[option] = value
        position += 2
    files = args[position:]
    if len(files) < least or any(name.startswith("-") for name in files):
        raise UsageError("wrong number of files")
    return function, options, files


def write_file(name, lines):
    with open(name, "w", encoding="utf-8", errors="surrogateescape", newline="\n") as file:
        file.writelines(line + "\n" for line in lines)


def main(args):
    sys.set_int_max_str_digits(0)
    try:
        function, options, files = parse_arguments(args)
        lines, status = function(options, files), 0
    except BadLine as error:
        lines, status = [str(error)], 1
    except (UsageError, OSError, ValueError) as error:
        print("orient: %s" % error, file=sys.stderr)
        return 2
    text = "".join(line + "\n" for line in lines)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
