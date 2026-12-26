#!/usr/bin/env python3
"""orient - results, split times and series tables (see orient.txt)."""
import os
import re
import sys

ENTRIES_HEADING = "card,name,club,class,start"
RESULTS_HEADING = "class,place,card,name,club,status,time,behind"
STATUSES = ("OK", "MP", "OVER", "NT", "DNF", "DNS")   # in result order
DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

NAME = r"[A-Za-z0-9-]+"
NUMBER = r"[0-9]+"
CARD = r"[1-9][0-9]*"
CONTROL = r"[1-9][0-9]{0,2}"
CLOCK = r"([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])"
DURATION = r"(0|[1-9][0-9]*):([0-5][0-9]):([0-5][0-9])"


class Usage(Exception):
    """Exit status 2."""


class BadLine(Exception):
    pass


class BadInput(Exception):
    """Exit status 1 with a line on stdout."""


def require(condition):
    if not condition:
        raise BadLine


def matching(pattern, text):
    match = re.fullmatch(pattern, text)
    require(match)
    return match


def seconds(pattern, text):
    hours, minutes, secs = map(int, matching(pattern, text).groups())
    return hours * 3600 + minutes * 60 + secs


def duration(value):
    return "%d:%02d:%02d" % (value // 3600, value // 60 % 60, value % 60)


def words_of(line):
    return [w for w in re.split(r"[ \t]+", line) if w]


def fields_of(line, count):
    fields = [f.strip(" \t") for f in line.split(",")]
    require(len(fields) == count)
    return fields


# ----- command line -----

def number_option(low):
    def parse(text):
        if not re.fullmatch(NUMBER, text) or int(text) < low:
            raise ValueError(text)
        return int(text)
    return parse


def table_option(text):
    return [number_option(0)(part) for part in text.split(",")]


def points_option(text):
    if text not in ("place", "time"):
        raise ValueError(text)
    return text


def path_option(text):
    if not text:
        raise ValueError(text)
    return text


# command -> (least number of files, options)
COMMANDS = {
    "results": (3, {"--class": str, "--missing": number_option(0),
                    "--csv": path_option}),
    "splits": (3, {"--class": str, "--slow": number_option(0),
                   "--dir": path_option}),
    "series": (1, {"--points": points_option, "--table": table_option,
                   "--best": number_option(1), "--class": str}),
}


def parse_args(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Usage("missing or unknown command")
    command = argv[0]
    least, allowed = COMMANDS[command]
    raw, classes = {}, []
    position = 1
    while position < len(argv) and argv[position].startswith("-"):
        option = argv[position]
        if option not in allowed or position + 1 >= len(argv):
            raise Usage("unknown option or missing value: " + option)
        value = argv[position + 1]
        if option == "--class":
            classes.append(value)
        else:
            raw[option] = value
        position += 2
    paths = argv[position:]
    if len(paths) < least or any(p.startswith("-") for p in paths):
        raise Usage("wrong number of files, or an option after them")
    options = {"--missing": None, "--csv": None, "--slow": 50, "--dir": None,
               "--points": "place", "--table": DEFAULT_TABLE, "--best": None}
    for option, value in raw.items():
        try:
            options[option] = allowed[option](value)
        except ValueError:
            raise Usage("wrong value for " + option)
    options["--class"] = set(classes)
    return command, options, paths


# ----- input files -----

def read_lines(path):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except OSError as error:
        raise Usage(str(error))
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.strip(" \t\r") for line in lines]


def parse_file(path, handle, heading=None):
    """Call handle(line) for each line that is not blank, after the heading."""
    lines = read_lines(path)
    seen_heading = heading is None
    for number, line in enumerate(lines, 1):
        if not line:
            continue
        try:
            if seen_heading:
                handle(line)
            else:
                require(line == heading)
                seen_heading = True
        except BadLine:
            raise BadInput("%s:%d: bad line" % (path, number))
    if not seen_heading:
        raise BadInput("%s:%d: bad line" % (path, len(lines) + 1))


class Courses:
    def __init__(self, path):
        self.courses = {}   # name -> controls
        self.classes = {}   # name -> (course name, limit in seconds or None)
        parse_file_comments(path, self.add)

    def add(self, line):
        words = words_of(line)
        if words[0] == "course":
            require(len(words) >= 3)
            name = words[1]
            matching(NAME, name)
            require(name not in self.courses)
            for control in words[2:]:
                matching(CONTROL, control)
            self.courses[name] = words[2:]
        else:
            require(words[0] == "class" and len(words) in (3, 5))
            name, course = words[1], words[2]
            matching(NAME, name)
            require(name not in self.classes and course in self.courses)
            limit = None
            if len(words) == 5:
                require(words[3] == "limit")
                limit = int(matching(NUMBER, words[4])[0]) * 60
            self.classes[name] = (course, limit)


def parse_file_comments(path, handle):
    """As parse_file, for a file where # starts a comment."""
    def uncommented(line):
        line = line.split("#", 1)[0].strip(" \t\r")
        if line:
            handle(line)

    parse_file(path, uncommented)


class Runner:
    def __init__(self, card, name, club, cls, start):
        self.card, self.name, self.club = card, name, club
        self.cls, self.entry_start = cls, start


def read_entries(path, courses):
    runners = {}   # card as written -> Runner

    def add(line):
        card, name, club, cls, start = fields_of(line, 5)
        matching(CARD, card)
        require(card not in runners and name and club
                and cls in courses.classes)
        runners[card] = Runner(card, name, club, cls,
                               seconds(CLOCK, start) if start else None)

    parse_file(path, add, ENTRIES_HEADING)
    return runners


class Record:
    def __init__(self, line):
        words = words_of(line)
        self.card = matching(CARD, words[0])[0]
        self.start = self.finish = None
        self.punches = []   # (control, time)
        previous = 0
        for index, word in enumerate(words[1:], 1):
            key, _, value = word.partition("=")
            time = seconds(CLOCK, value)
            require(time >= previous)
            previous = time
            if key == "S":
                require(index == 1)
                self.start = time
            elif key == "F":
                require(index == len(words) - 1)
                self.finish = time
            else:
                matching(CONTROL, key)
                self.punches.append((key, time))


def read_cards(paths):
    records = {}

    def add(line):
        record = Record(line)
        records[record.card] = record

    for path in paths:
        parse_file(path, add)
    return records


# ----- evaluating a runner -----

def evaluate(runner, record, course, limit, penalty):
    """Set status, time, missing controls and split times of a runner."""
    runner.time, runner.missing, runner.splits = None, [], []
    runner.place = None
    if record is None:
        runner.status = "DNS"
        return
    positions = {}
    for index, (control, _) in enumerate(record.punches):
        positions.setdefault(control, []).append(index)
    following = 0
    found = []
    taken = {}   # control -> number of its positions already passed
    for control in course:
        places = positions.get(control, [])
        next_one = taken.get(control, 0)
        while next_one < len(places) and places[next_one] < following:
            next_one += 1
        taken[control] = next_one
        if next_one < len(places):
            following = places[next_one] + 1
            found.append((control, record.punches[places[next_one]][1]))
        else:
            runner.missing.append(control)
    if record.finish is None:
        runner.status = "DNF"
        return
    if runner.missing and penalty is None:
        runner.status = "MP"
        return
    start = record.start if record.start is not None else runner.entry_start
    first = record.punches[0][1] if record.punches else record.finish
    if start is None or start > first:
        runner.status = "NT"
        return
    runner.time = record.finish - start + len(runner.missing) * (penalty or 0)
    if limit is not None and runner.time > limit:
        runner.status = "OVER"
        return
    runner.status = "OK"
    previous = start
    for control, time in found + [("F", record.finish)]:
        runner.splits.append((control, time - previous, time - start))
        previous = time


def ranks(values):
    """value -> 1 plus the number of smaller values."""
    result = {}
    for index, value in enumerate(sorted(values), 1):
        result.setdefault(value, index)
    return result


def classes_with_runners(courses, runners, records, options):
    """[(class, course name, runners in result order)] to be printed."""
    wanted = options["--class"]
    if wanted - set(courses.classes):
        raise Usage("no such class")
    members = {}
    for runner in runners.values():
        members.setdefault(runner.cls, []).append(runner)
    result = []
    for cls, (course, limit) in courses.classes.items():
        if cls not in members or (wanted and cls not in wanted):
            continue
        group = members[cls]
        for runner in group:
            evaluate(runner, records.get(runner.card),
                     courses.courses[course], limit, options["--missing"])
        group.sort(key=lambda r: (
            STATUSES.index(r.status), r.time if r.status == "OK" else 0,
            r.name, len(r.card), r.card))
        place = ranks(r.time for r in group if r.status == "OK")
        for runner in group:
            if runner.status == "OK":
                runner.place = place[runner.time]
        result.append((cls, course, group))
    return result


def who(runner):
    return "%s (%s)" % (runner.name, runner.club)


# ----- output -----

def join_blocks(blocks):
    return "\n".join("".join(line + "\n" for line in block)
                     for block in blocks if block)


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def write_file(path, text):
    try:
        with open(path, "wb") as handle:
            handle.write(text.encode("utf-8", "surrogateescape"))
    except (OSError, ValueError) as error:
        raise Usage(str(error))


# ----- commands -----

def results(options, paths):
    courses = Courses(paths[0])
    runners = read_entries(paths[1], courses)
    records = read_cards(paths[2:])
    blocks, rows = [], [RESULTS_HEADING]
    for cls, course, group in classes_with_runners(courses, runners, records,
                                                   options):
        block = ["Class %s, course %s, %d runners" % (cls, course, len(group))]
        for r in group:
            place = time = behind = ""
            if r.status == "OK":
                place, time = str(r.place), duration(r.time)
                behind = duration(r.time - group[0].time)
                line = "%s. %s %s" % (place, who(r), time)
                if r.place > 1:
                    line += " +" + behind
                if r.missing:
                    line += " (%d missing)" % len(r.missing)
            else:
                line = "-. %s %s" % (who(r), r.status)
                if r.status == "MP":
                    line += " " + " ".join(r.missing)
            block.append(line)
            rows.append(",".join((cls, place, r.card, r.name, r.club,
                                  r.status, time, behind)))
        blocks.append(block)
    unknown = sorted(set(records) - set(runners), key=lambda c: (len(c), c))
    if unknown:
        blocks.append(["Unknown cards: " + " ".join(unknown)])
    if options["--csv"] is not None:
        write_file(options["--csv"], join_blocks([rows]))
    emit(join_blocks(blocks))


def split_block(cls, course, group, slow):
    block = ["Class %s, course %s" % (cls, course)]
    finishers = [r for r in group if r.status == "OK"]
    if not finishers:
        return block
    # One column of leg times for each control of the course and the finish.
    columns = list(zip(*([leg for _, leg, _ in r.splits] for r in finishers)))
    leg_ranks = [ranks(column) for column in columns]
    best = [min(column) for column in columns]
    for r in finishers:
        block.append("%d. %s %s" % (r.place, who(r), duration(r.time)))
        for i, (control, leg, total) in enumerate(r.splits):
            mark = "!" if leg * 100 > best[i] * (100 + slow) else ""
            block.append("    %s %s (%d)%s %s" % (
                control, duration(leg), leg_ranks[i][leg], mark,
                duration(total)))
    block.append("Best legs: " + duration(sum(best)))
    return block


def splits(options, paths):
    courses = Courses(paths[0])
    runners = read_entries(paths[1], courses)
    records = read_cards(paths[2:])
    names, blocks = [], []
    for cls, course, group in classes_with_runners(courses, runners, records,
                                                   options):
        names.append(cls)
        blocks.append(split_block(cls, course, group, options["--slow"]))
    folder = options["--dir"]
    if folder is None:
        emit(join_blocks(blocks))
        return
    if not blocks:
        return
    try:
        os.makedirs(folder, exist_ok=True)
    except (OSError, ValueError) as error:
        raise Usage(str(error))
    written = []
    for cls, block in zip(names, blocks):
        path = "%s/%s.txt" % (folder, cls)
        write_file(path, join_blocks([block]))
        written.append("wrote " + path)
    emit(join_blocks([written]))


def read_race(path):
    """(class, name, club) -> (place, time), or None if the status is not OK."""
    race = {}

    def add(line):
        cls, place, _, name, club, status, time, _ = fields_of(line, 8)
        matching(NAME, cls)
        require(name and club and status in STATUSES
                and (cls, name, club) not in race)
        value = None
        if status == "OK":
            number = int(matching(NUMBER, place)[0])
            require(number >= 1)
            value = (number, seconds(DURATION, time))
        race[cls, name, club] = value

    parse_file(path, add, RESULTS_HEADING)
    return race


def race_points(race, options):
    """(class, name, club) -> points in one race."""
    table = options["--table"]
    best = {}
    for (cls, _, _), value in race.items():
        if value:
            best[cls] = min(value[1], best.get(cls, value[1]))
    points = {}
    for key, value in race.items():
        if not value:
            points[key] = 0
        elif options["--points"] == "place":
            points[key] = table[value[0] - 1] if value[0] <= len(table) else 0
        else:
            points[key] = 1000 * best[key[0]] // value[1] if value[1] else 1000
    return points


def series(options, paths):
    races = [race_points(read_race(path), options) for path in paths]
    wanted = options["--class"]
    classes = {}
    for key in {key for race in races for key in race}:
        if not wanted or key[0] in wanted:
            classes.setdefault(key[0], []).append(key)
    blocks = []
    for cls in sorted(classes):
        standings = []
        for key in classes[cls]:
            run = [i for i, race in enumerate(races) if key in race]
            run.sort(key=lambda i: (-races[i][key], i))
            counted = set(run[:options["--best"]])
            total = sum(races[i][key] for i in counted)
            cells = []
            for i, race in enumerate(races):
                if key not in race:
                    cells.append("-")
                else:
                    cells.append(str(race[key]) if i in counted
                                 else "(%d)" % race[key])
            standings.append((-total, key[1], key[2], cells))
        standings.sort()
        place = ranks(row[0] for row in standings)
        block = ["Class %s, %d runners" % (cls, len(standings))]
        block += ["%d. %s (%s) %d: %s" % (place[total], name, club, -total,
                                          " ".join(cells))
                  for total, name, club, cells in standings]
        blocks.append(block)
    emit(join_blocks(blocks))


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    try:
        command, options, paths = parse_args(argv)
        {"results": results, "splits": splits,
         "series": series}[command](options, paths)
    except Usage as error:
        print("orient: %s" % error, file=sys.stderr)
        return 2
    except BadInput as error:
        emit("%s\n" % error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
