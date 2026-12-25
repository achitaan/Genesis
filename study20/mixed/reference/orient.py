"""Results, split times and series tables. See orient.txt."""
import argparse
import os
import re
import sys
from dataclasses import dataclass, field

NAME = re.compile(r"[A-Za-z0-9-]+")
NUMBER = re.compile(r"[0-9]+")
CARD = re.compile(r"[1-9][0-9]*")
CONTROL = re.compile(r"[1-9][0-9]{0,2}")
CLOCK = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])")
DURATION = re.compile(r"(0|[1-9][0-9]*):([0-5][0-9]):([0-5][0-9])")
ENTRY_HEADING = "card,name,club,class,start"
RESULT_HEADING = "class,place,card,name,club,status,time,behind"
STATUSES = ("OK", "MP", "OVER", "NT", "DNF", "DNS")      # in the order of the results


class Stop(Exception):
    """End with an exit status; text goes to stdout."""

    def __init__(self, status, text=""):
        super().__init__(text)
        self.status = status
        self.text = text


class BadLine(Exception):
    pass


def need(condition):
    if not condition:
        raise BadLine()


def seconds(match):
    need(match)
    hours, minutes, rest = map(int, match.groups())
    return hours * 3600 + minutes * 60 + rest


def clock(text):
    return seconds(CLOCK.fullmatch(text))


def duration(total):
    return f"{total // 3600}:{total // 60 % 60:02}:{total % 60:02}"


# --- Input files ---------------------------------------------------------------------

@dataclass
class Class:
    name: str
    course: str
    controls: list
    limit: int | None           # seconds
    entries: list = field(default_factory=list)


@dataclass
class Entry:
    card: str
    name: str
    club: str
    group: str                  # name of the class
    start: int | None


@dataclass
class Record:
    """What a card has recorded."""
    start: int | None
    punches: list               # (control, time)
    finish: int | None


def read_lines(path, handle, comments=False, heading=None):
    """Give each line that is not blank to handle. The first one must be the heading."""
    with open(path) as file:
        lines = file.read().splitlines()
    waiting = heading is not None
    for number, line in enumerate(lines, 1):
        if comments:
            line = line.split("#", 1)[0]
        line = line.strip()
        if not line:
            continue
        try:
            if waiting:
                need(line == heading)
                waiting = False
            else:
                handle(line)
        except BadLine:
            raise Stop(1, f"{path}:{number}: bad line\n") from None
    if waiting:
        raise Stop(1, f"{path}:{len(lines) + 1}: bad line\n")


def fields_of(line, count):
    fields = [part.strip() for part in line.split(",")]
    need(len(fields) == count)
    return fields


def read_courses(path):
    """The classes by name, in order."""
    courses, classes = {}, {}

    def handle(line):
        keyword, *parts = line.split()
        need(len(parts) >= 2 and NAME.fullmatch(parts[0]))
        name = parts[0]
        if keyword == "course":
            need(name not in courses and all(map(CONTROL.fullmatch, parts[1:])))
            courses[name] = parts[1:]
        else:
            need(keyword == "class" and name not in classes and parts[1] in courses)
            limit = None
            if len(parts) > 2:
                need(len(parts) == 4 and parts[2] == "limit" and NUMBER.fullmatch(parts[3]))
                limit = int(parts[3]) * 60
            classes[name] = Class(name, parts[1], courses[parts[1]], limit)

    read_lines(path, handle, comments=True)
    return classes


def read_entries(path, classes):
    """Put the entries into their classes; gives the set of all cards."""
    cards = set()

    def handle(line):
        card, name, club, group, start = fields_of(line, 5)
        need(CARD.fullmatch(card) and card not in cards and name and club)
        need(group in classes)
        cards.add(card)
        classes[group].entries.append(
            Entry(card, name, club, group, clock(start) if start else None))

    read_lines(path, handle, heading=ENTRY_HEADING)
    return cards


def read_cards(paths):
    records = {}

    def handle(line):
        card, *parts = line.split()
        need(CARD.fullmatch(card))
        times = []
        for part in parts:
            key, equals, time = part.partition("=")
            need(equals)
            times.append((key, clock(time)))
        need(all(a[1] <= b[1] for a, b in zip(times, times[1:])))
        start = times.pop(0)[1] if times and times[0][0] == "S" else None
        finish = times.pop()[1] if times and times[-1][0] == "F" else None
        need(all(CONTROL.fullmatch(key) for key, _ in times))
        records[card] = Record(start, times, finish)

    for path in paths:
        read_lines(path, handle)
    return records


# --- Results -------------------------------------------------------------------------

@dataclass
class Result:
    entry: Entry
    status: str
    time: int | None = None
    missing: list = field(default_factory=list)
    legs: list = field(default_factory=list)        # one per control, one for the finish
    place: int | None = None


def visit(controls, punches):
    """(times of the controls found, controls missing)"""
    found, missing = [], []
    position = 0
    for control in controls:
        for index in range(position, len(punches)):
            if punches[index][0] == control:
                found.append(punches[index][1])
                position = index + 1
                break
        else:
            missing.append(control)
    return found, missing


def result_of(entry, group, record, penalty):
    if record is None:
        return Result(entry, "DNS")
    if record.finish is None:
        return Result(entry, "DNF")
    found, missing = visit(group.controls, record.punches)
    if missing and penalty is None:
        return Result(entry, "MP", missing=missing)
    start = entry.start if record.start is None else record.start
    first = record.punches[0][1] if record.punches else record.finish
    if start is None or start > first:
        return Result(entry, "NT")
    time = record.finish - start + len(missing) * (penalty or 0)
    if group.limit is not None and time > group.limit:
        return Result(entry, "OVER")
    points = [start, *found, record.finish]
    return Result(entry, "OK", time, missing, [b - a for a, b in zip(points, points[1:])])


def class_results(group, records, penalty=None):
    results = [result_of(e, group, records.get(e.card), penalty) for e in group.entries]
    results.sort(key=lambda r: (STATUSES.index(r.status), r.time or 0, r.entry.name,
                                int(r.entry.card)))
    good = [r for r in results if r.status == "OK"]
    for result, place in zip(good, places([r.time for r in good])):
        result.place = place
    return results


def places(values):
    """The place of each value: 1 plus the number of smaller ones."""
    first = {}
    for index, value in enumerate(sorted(values), 1):
        first.setdefault(value, index)
    return [first[value] for value in values]


# --- Commands: each gives the text for stdout and a list of (path, text) to write -----

def load(options):
    """The files of a race: the wanted classes with runners, all cards entered, records."""
    classes = read_courses(options.courses)
    cards = read_entries(options.entries, classes)
    records = read_cards(options.cards)
    names = options.classes or list(classes)
    if any(name not in classes for name in names):
        raise Stop(2)
    groups = [c for c in classes.values() if c.entries and c.name in names]
    return groups, cards, records


def results(options):
    groups, cards, records = load(options)
    blocks, rows = [], [RESULT_HEADING]
    for group in groups:
        found = class_results(group, records, options.missing)
        blocks.append([f"Class {group.name}, course {group.course}, {len(found)} runners"])
        for result in found:
            blocks[-1].append(result_line(result, found[0].time))
            rows.append(result_row(result, found[0].time))
    unknown = sorted(map(int, records.keys() - cards))
    if unknown:
        blocks.append(["Unknown cards: " + " ".join(map(str, unknown))])
    return join(blocks), [(options.csv, join([rows]))] if options.csv else []


def result_line(result, best):
    who = f"{result.entry.name} ({result.entry.club})"
    if result.status != "OK":
        return " ".join([f"-. {who} {result.status}", *result.missing])
    line = f"{result.place}. {who} {duration(result.time)}"
    if result.place > 1:
        line += f" +{duration(result.time - best)}"
    return line + (f" ({len(result.missing)} missing)" if result.missing else "")


def result_row(result, best):
    entry = result.entry
    place = time = behind = ""
    if result.status == "OK":
        place, time, behind = result.place, duration(result.time), duration(result.time - best)
    return (f"{entry.group},{place},{entry.card},{entry.name},{entry.club},"
            f"{result.status},{time},{behind}")


def splits(options):
    groups, _, records = load(options)
    blocks = [split_block(group, records, options.slow) for group in groups]
    if options.dir is None:
        return join(blocks), []
    files = [(f"{options.dir}/{group.name}.txt", join([block]))
             for group, block in zip(groups, blocks)]
    return "".join(f"wrote {path}\n" for path, _ in files), files


def split_block(group, records, slow):
    lines = [f"Class {group.name}, course {group.course}"]
    good = [r for r in class_results(group, records) if r.status == "OK"]
    columns = list(zip(*(r.legs for r in good)))        # the times of all, for each leg
    best = [min(column) for column in columns]
    ranks = [places(column) for column in columns]
    for index, result in enumerate(good):
        lines.append(f"{result.place}. {result.entry.name} ({result.entry.club}) "
                     f"{duration(result.time)}")
        total = 0
        for number, (control, leg) in enumerate(zip([*group.controls, "F"], result.legs)):
            total += leg
            mark = "!" if leg * 100 > best[number] * (100 + slow) else ""
            lines.append(f"    {control} {duration(leg)} ({ranks[number][index]}){mark} "
                         f"{duration(total)}")
    if good:
        lines.append(f"Best legs: {duration(sum(best))}")
    return lines


def read_race(path):
    """{class: {(name, club): (place, time) or None}} of a results file."""
    race = {}

    def handle(line):
        group, place, _, name, club, status, time, _ = fields_of(line, 8)
        need(NAME.fullmatch(group) and name and club and status in STATUSES)
        runners = race.setdefault(group, {})
        need((name, club) not in runners)
        runners[name, club] = None
        if status == "OK":
            need(NUMBER.fullmatch(place) and int(place) > 0)
            runners[name, club] = int(place), seconds(DURATION.fullmatch(time))

    read_lines(path, handle, heading=RESULT_HEADING)
    return race


def race_points(runners, options):
    """{(name, club): points} for one class in one race."""
    best = min((r[1] for r in runners.values() if r), default=0)

    def points(result):
        if result is None:
            return 0
        place, time = result
        if options.points == "time":
            return 1000 * best // time if time else 1000
        return options.table[place - 1] if place <= len(options.table) else 0

    return {runner: points(result) for runner, result in runners.items()}


def series(options):
    races = [read_race(path) for path in options.results]
    names = {name for race in races for name in race}
    if options.classes:
        names &= set(options.classes)
    blocks = []
    for name in sorted(names):
        scores = [race_points(race.get(name, {}), options) for race in races]
        table = []
        for runner in {runner for score in scores for runner in score}:
            row = [score.get(runner) for score in scores]
            order = sorted((i for i, p in enumerate(row) if p is not None),
                           key=lambda i: -row[i])
            counted = set(order[:options.best])
            texts = ["-" if p is None else str(p) if i in counted else f"({p})"
                     for i, p in enumerate(row)]
            table.append((-sum(row[i] for i in counted), *runner, " ".join(texts)))
        table.sort()
        blocks.append([f"Class {name}, {len(table)} runners"])
        for (total, who, club, texts), place in zip(table, places([t[0] for t in table])):
            blocks[-1].append(f"{place}. {who} ({club}) {-total}: {texts}")
    return join(blocks), []


def join(blocks):
    """Blocks of lines with a blank line between them."""
    return "\n".join("".join(line + "\n" for line in block) for block in blocks)


# --- Command line --------------------------------------------------------------------

def number(text):
    """A type for argparse."""
    if not NUMBER.fullmatch(text):
        raise argparse.ArgumentTypeError("not a number")
    return int(text)


def positive(text):
    if number(text) < 1:
        raise argparse.ArgumentTypeError("too small")
    return int(text)


def parse_options(args):
    parser = argparse.ArgumentParser(prog="orient", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, function, *files):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.set_defaults(function=function)
        for file in files:
            sub.add_argument(file, nargs="+" if file in ("cards", "results") else None)
        sub.add_argument("--class", dest="classes", action="append", default=[])
        return sub

    sub = command("results", results, "courses", "entries", "cards")
    sub.add_argument("--missing", type=number)
    sub.add_argument("--csv")
    sub = command("splits", splits, "courses", "entries", "cards")
    sub.add_argument("--slow", type=number, default=50)
    sub.add_argument("--dir")
    sub = command("series", series, "results")
    sub.add_argument("--points", choices=["place", "time"], default="place")
    sub.add_argument("--table", default="25,20,16,13,11,10,9,8,7,6,5,4,3,2,1",
                     type=lambda text: [number(part) for part in text.split(",")])
    sub.add_argument("--best", type=positive)
    return parser.parse_args(args)


def main(args):
    options = parse_options(args)
    try:
        text, files = options.function(options)
        for path, content in files:
            if options.command == "splits":
                os.makedirs(options.dir, exist_ok=True)
            with open(path, "w") as file:
                file.write(content)
    except Stop as stop:
        sys.stdout.write(stop.text)
        return stop.status
    except OSError as error:
        print(f"orient: {error}", file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
