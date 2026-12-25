"""Results, split times and series tables of orienteering races."""

import os
import re
import sys

NUMBER = re.compile(r"[0-9]+")
NAME = re.compile(r"[A-Za-z0-9-]+")
CARD = re.compile(r"[1-9][0-9]*")
CONTROL = re.compile(r"[1-9][0-9]{0,2}")
TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])")
DURATION = re.compile(r"(0|[1-9][0-9]*):([0-5][0-9]):([0-5][0-9])")
BLANKS = re.compile(r"[ \t]+")
ENTRY_HEADING = "card,name,club,class,start"
RESULT_HEADING = "class,place,card,name,club,status,time,behind"
STATUSES = ("OK", "MP", "OVER", "NT", "DNF", "DNS")


class Unusable(Exception):
    """Exit status 2."""


class BadLine(Exception):
    """Exit status 1."""


class Fault(Exception):
    """The line being read is not as described."""


def require(condition):
    if not condition:
        raise Fault


def encode(text):
    return text.encode("utf-8", "surrogateescape")


def seconds(pattern, text):
    match = pattern.fullmatch(text)
    require(match)
    hours, minutes, secs = map(int, match.groups())
    return hours * 3600 + minutes * 60 + secs


def clock(text):
    return seconds(TIME, text)


def duration(value):
    return "%d:%02d:%02d" % (value // 3600, value // 60 % 60, value % 60)


# Command line

def number(text):
    return int(text) if NUMBER.fullmatch(text) else None


def positive(text):
    value = number(text)
    return value if value else None


def number_list(text):
    values = [number(part) for part in text.split(",")]
    return None if None in values else values


def non_empty(text):
    return text or None


OPTIONS = {
    "results": {"--class": str, "--missing": number, "--csv": str},
    "splits": {"--class": str, "--slow": number, "--dir": non_empty},
    "series": {"--points": lambda t: t if t in ("place", "time") else None,
               "--table": number_list, "--best": positive, "--class": str},
}
DEFAULTS = {
    "--missing": None, "--csv": None, "--slow": 50, "--dir": None,
    "--points": "place", "--best": None,
    "--table": [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1],
}


def parse_arguments(argv):
    if not argv or argv[0] not in OPTIONS:
        raise Unusable("expected the command results, splits or series")
    command = argv[0]
    allowed = OPTIONS[command]
    raw, classes = {}, []
    position = 1
    while position < len(argv) and argv[position].startswith("-"):
        option = argv[position]
        if option not in allowed:
            raise Unusable("unknown option " + option)
        if position + 1 >= len(argv):
            raise Unusable(option + " needs a value")
        if option == "--class":
            classes.append(argv[position + 1])
        else:
            raw[option] = argv[position + 1]
        position += 2
    files = argv[position:]
    if (len(files) < (1 if command == "series" else 3)
            or any(f.startswith("-") for f in files)):
        raise Unusable("wrong number of files")
    options = dict(DEFAULTS)
    options["--class"] = set(classes)
    for name, text in raw.items():
        options[name] = allowed[name](text)
        if options[name] is None:
            raise Unusable("wrong value for " + name)
    return command, files, options


# Input files

def read_lines(path):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError) as error:
        raise Unusable("cannot read %s: %s" % (path, error))
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.strip(" \t\r") for line in lines]


def each_line(path, lines, handle, comments=False):
    """Call handle on every line that is not blank."""
    for line_number, line in enumerate(lines, 1):
        if comments:
            line = line.split("#", 1)[0].strip(" \t\r")
        if not line:
            continue
        try:
            handle(line)
        except Fault:
            raise BadLine("%s:%d: bad line" % (path, line_number))


def read_table(path, heading, handle):
    """Read a file with a heading; handle gets the fields of each line."""
    lines = read_lines(path)
    seen_heading = False

    def line_handler(line):
        nonlocal seen_heading
        if not seen_heading:
            require(line == heading)
            seen_heading = True
            return
        fields = [field.strip(" \t") for field in line.split(",")]
        require(len(fields) == heading.count(",") + 1)
        handle(fields)

    each_line(path, lines, line_handler)
    if not seen_heading:
        raise BadLine("%s:%d: bad line" % (path, len(lines) + 1))


class Course:
    def __init__(self, name, controls):
        self.name = name
        self.controls = controls


class OrienteeringClass:
    def __init__(self, name, course, limit):
        self.name = name
        self.course = course
        self.limit = limit  # seconds or None


def read_courses(path):
    courses, classes = {}, {}

    def handle(line):
        words = BLANKS.split(line)
        require(len(words) >= 3 and NAME.fullmatch(words[1]))
        keyword, name = words[0], words[1]
        if keyword == "course":
            require(name not in courses)
            require(all(CONTROL.fullmatch(w) for w in words[2:]))
            courses[name] = Course(name, [int(w) for w in words[2:]])
        else:
            require(keyword == "class" and name not in classes)
            require(words[2] in courses)
            limit = None
            if len(words) != 3:
                require(len(words) == 5 and words[3] == "limit"
                        and NUMBER.fullmatch(words[4]))
                limit = int(words[4]) * 60
            classes[name] = OrienteeringClass(name, courses[words[2]], limit)

    each_line(path, read_lines(path), handle, comments=True)
    return classes


class Runner:
    def __init__(self, card, name, club, class_name, start):
        self.card = card
        self.name = name
        self.club = club
        self.class_name = class_name
        self.start = start


def read_entries(path, classes):
    runners = {}

    def handle(fields):
        card, name, club, class_name, start = fields
        require(CARD.fullmatch(card) and card not in runners)
        require(name and club and class_name in classes)
        runners[card] = Runner(card, name, club, class_name,
                               clock(start) if start else None)

    read_table(path, ENTRY_HEADING, handle)
    return runners


class Record:
    def __init__(self):
        self.start = None
        self.finish = None
        self.punches = []  # (control, time)


def read_cards(path, records):
    def handle(line):
        words = BLANKS.split(line)
        require(CARD.fullmatch(words[0]))
        record = Record()
        times = []
        for index, word in enumerate(words[1:], 1):
            key, equals, value = word.partition("=")
            require(equals)
            time = clock(value)
            if key == "S":
                require(index == 1)
                record.start = time
            elif key == "F":
                require(index == len(words) - 1)
                record.finish = time
            else:
                require(CONTROL.fullmatch(key))
                record.punches.append((int(key), time))
            times.append(time)
        require(times == sorted(times))
        records[words[0]] = record

    each_line(path, read_lines(path), handle)


# Results

class Result:
    def __init__(self, runner, orienteering_class, record, penalty):
        self.runner = runner
        self.status = "DNS"
        self.time = None
        self.place = None
        self.behind = None
        self.missing = []
        self.splits = []  # time since the start at each control and finish
        if record is None:
            return
        if record.finish is None:
            self.status = "DNF"
            return
        start = record.start if record.start is not None else runner.start
        found = []
        position = 0
        punches = record.punches
        for control in orienteering_class.course.controls:
            index = next((i for i in range(position, len(punches))
                          if punches[i][0] == control), None)
            if index is None:
                self.missing.append(control)
            else:
                found.append(punches[index][1])
                position = index + 1
        first = punches[0][1] if punches else record.finish
        if self.missing and penalty is None:
            self.status = "MP"
        elif start is None or start > first:
            self.status = "NT"
        else:
            self.time = record.finish - start
            self.time += len(self.missing) * (penalty or 0)
            limit = orienteering_class.limit
            if limit is not None and self.time > limit:
                self.status = "OVER"
            else:
                self.status = "OK"
                self.splits = [t - start for t in found + [record.finish]]

    def order(self):
        return (STATUSES.index(self.status),
                self.time if self.status == "OK" else 0,
                encode(self.runner.name), int(self.runner.card))


def places(values):
    """{value: 1 + the number of smaller values}."""
    result = {}
    for index, value in enumerate(sorted(values)):
        result.setdefault(value, index + 1)
    return result


def class_results(classes, runners, records, options, penalty):
    """(class, ordered results) of every wanted class that has runners."""
    wanted = options["--class"]
    if not wanted <= set(classes):
        raise Unusable("no such class")
    grouped = {}
    for runner in runners.values():
        result = Result(runner, classes[runner.class_name],
                        records.get(runner.card), penalty)
        grouped.setdefault(runner.class_name, []).append(result)
    output = []
    for name, orienteering_class in classes.items():
        if name not in grouped or (wanted and name not in wanted):
            continue
        results = sorted(grouped[name], key=Result.order)
        times = [r.time for r in results if r.status == "OK"]
        ranking = places(times)
        for result in results:
            if result.status == "OK":
                result.place = ranking[result.time]
                result.behind = result.time - results[0].time
        output.append((orienteering_class, results))
    return output


def who(result):
    return "%s (%s)" % (result.runner.name, result.runner.club)


def result_line(result):
    if result.status != "OK":
        line = "-. %s %s" % (who(result), result.status)
        if result.status == "MP":
            line += "".join(" %d" % c for c in result.missing)
        return line
    line = "%d. %s %s" % (result.place, who(result), duration(result.time))
    if result.place > 1:
        line += " +" + duration(result.behind)
    if result.missing:
        line += " (%d missing)" % len(result.missing)
    return line


def results_command(output, unknown, options):
    """Return (files to write, lines to print)."""
    blocks = []
    rows = [RESULT_HEADING]
    for orienteering_class, results in output:
        block = ["Class %s, course %s, %d runners" % (
            orienteering_class.name, orienteering_class.course.name,
            len(results))]
        for r in results:
            block.append(result_line(r))
            ok = r.status == "OK"
            rows.append(",".join([
                orienteering_class.name, str(r.place) if ok else "",
                r.runner.card, r.runner.name, r.runner.club, r.status,
                duration(r.time) if ok else "",
                duration(r.behind) if ok else ""]))
        blocks.append(block)
    if unknown:
        blocks.append(["Unknown cards: " + " ".join(unknown)])
    files = [] if options["--csv"] is None else [(options["--csv"], rows)]
    return files, join_blocks(blocks)


def split_block(orienteering_class, results, slow):
    block = ["Class %s, course %s" % (orienteering_class.name,
                                      orienteering_class.course.name)]
    finished = [r for r in results if r.status == "OK"]
    if not finished:
        return block
    legs = [[b - a for a, b in zip([0] + r.splits, r.splits)]
            for r in finished]
    columns = list(zip(*legs))
    ranks = [places(column) for column in columns]
    best = [min(column) for column in columns]
    controls = [str(c) for c in orienteering_class.course.controls] + ["F"]
    for result, own in zip(finished, legs):
        block.append("%d. %s %s" % (result.place, who(result),
                                    duration(result.time)))
        for i, control in enumerate(controls):
            mark = "!" if own[i] * 100 > best[i] * (100 + slow) else ""
            block.append("    %s %s (%d)%s %s" % (
                control, duration(own[i]), ranks[i][own[i]], mark,
                duration(result.splits[i])))
    block.append("Best legs: " + duration(sum(best)))
    return block


def splits_command(output, options):
    blocks = [split_block(c, results, options["--slow"])
              for c, results in output]
    folder = options["--dir"]
    if folder is None:
        return [], join_blocks(blocks)
    files = [("%s/%s.txt" % (folder, c.name), block)
             for (c, _), block in zip(output, blocks)]
    return files, ["wrote " + path for path, _ in files]


def join_blocks(blocks):
    lines = []
    for block in blocks:
        if lines:
            lines.append("")
        lines += block
    return lines


# Series

def read_race(path):
    """{(class, name, club): (status, place, time)}"""
    race = {}

    def handle(fields):
        class_name, place, _, name, club, status, time, _ = fields
        require(NAME.fullmatch(class_name) and name and club)
        require(status in STATUSES)
        key = (class_name, name, club)
        require(key not in race)
        if status == "OK":
            require(NUMBER.fullmatch(place) and int(place) >= 1)
            race[key] = (status, int(place), seconds(DURATION, time))
        else:
            race[key] = (status, None, None)

    read_table(path, RESULT_HEADING, handle)
    return race


def race_points(race, options):
    best = {}
    for (class_name, _, _), (status, _, time) in race.items():
        if status == "OK":
            best[class_name] = min(time, best.get(class_name, time))
    table = options["--table"]
    points = {}
    for key, (status, place, time) in race.items():
        if status != "OK":
            points[key] = 0
        elif options["--points"] == "place":
            points[key] = table[place - 1] if place <= len(table) else 0
        else:
            points[key] = 1000 * best[key[0]] // time if time else 1000
    return points


def series_command(races, options):
    scored = [race_points(race, options) for race in races]
    wanted = options["--class"]
    classes = {}
    for race in scored:
        for key in race:
            if not wanted or key[0] in wanted:
                classes.setdefault(key[0], {})[key] = None
    blocks = []
    for class_name in sorted(classes, key=encode):
        standings = []
        for key in classes[class_name]:
            own = [race.get(key) for race in scored]
            held = [i for i, points in enumerate(own) if points is not None]
            held.sort(key=lambda i: (-own[i], i))
            counted = set(held[:options["--best"]])
            total = sum(own[i] for i in counted)
            cells = ["-" if p is None else str(p) if i in counted
                     else "(%d)" % p for i, p in enumerate(own)]
            standings.append((total, key[1], key[2], cells))
        standings.sort(key=lambda s: (-s[0], encode(s[1]), encode(s[2])))
        block = ["Class %s, %d runners" % (class_name, len(standings))]
        place = 0
        for position, (total, name, club, cells) in enumerate(standings):
            if position == 0 or total != standings[position - 1][0]:
                place = position + 1
            block.append("%d. %s (%s) %d: %s"
                         % (place, name, club, total, " ".join(cells)))
        blocks.append(block)
    return join_blocks(blocks)


def text_of(lines):
    return encode("".join(line + "\n" for line in lines))


def write_files(files, folder):
    try:
        if folder is not None and files:
            os.makedirs(folder, exist_ok=True)
        for path, lines in files:
            with open(path, "wb") as handle:
                handle.write(text_of(lines))
    except (OSError, ValueError) as error:
        raise Unusable("cannot write: %s" % error)


def execute(argv):
    command, paths, options = parse_arguments(argv)
    if command == "series":
        files, lines = [], series_command([read_race(p) for p in paths],
                                          options)
    else:
        classes = read_courses(paths[0])
        runners = read_entries(paths[1], classes)
        records = {}
        for path in paths[2:]:
            read_cards(path, records)
        output = class_results(classes, runners, records, options,
                               options["--missing"])
        if command == "results":
            unknown = sorted((c for c in records if c not in runners), key=int)
            files, lines = results_command(output, unknown, options)
        else:
            files, lines = splits_command(output, options)
    write_files(files, options["--dir"])
    sys.stdout.buffer.write(text_of(lines))


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    try:
        execute(argv)
    except Unusable as error:
        print("orient: %s" % error, file=sys.stderr)
        return 2
    except BadLine as error:
        sys.stdout.buffer.write(text_of([str(error)]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
