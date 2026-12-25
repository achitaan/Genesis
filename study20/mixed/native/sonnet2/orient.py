import os
import sys

DIGITS = "0123456789"
NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
STATUSES = ["OK", "MP", "OVER", "NT", "DNF", "DNS"]
ENTRY_HEADING = "card,name,club,class,start"
RESULT_HEADING = "class,place,card,name,club,status,time,behind"
ALLOWED = {
    "results": ("--class", "--missing", "--csv"),
    "splits": ("--class", "--slow", "--dir"),
    "series": ("--points", "--table", "--best", "--class"),
}
DEFAULT_TABLE = [25, 20, 16, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
LARGEST = 1000000000000


def usage_error(message):
    sys.stderr.write("orient: " + message + "\n")
    sys.exit(2)


def is_number(word):
    if word == "":
        return False
    for c in word:
        if c not in DIGITS:
            return False
    return True


def number_value(word):
    """The value of a NUMBER, kept below a bound that no time or count reaches."""
    stripped = word.lstrip("0")
    if stripped == "":
        return 0
    if len(stripped) > 12:
        return LARGEST
    return int(stripped)


def is_card(word):
    return is_number(word) and word[0] != "0"


def is_control(word):
    return is_card(word) and len(word) <= 3


def is_name(word):
    if word == "":
        return False
    for c in word:
        if c not in NAME_CHARS:
            return False
    return True


def parse_time(word):
    """Seconds after midnight, or -1."""
    if len(word) != 8 or word[2] != ":" or word[5] != ":":
        return -1
    if not (is_number(word[0:2]) and is_number(word[3:5]) and is_number(word[6:8])):
        return -1
    hours = int(word[0:2])
    minutes = int(word[3:5])
    seconds = int(word[6:8])
    if hours > 23 or minutes > 59 or seconds > 59:
        return -1
    return hours * 3600 + minutes * 60 + seconds


def parse_duration(word):
    """Seconds of a duration as printed, or -1."""
    parts = word.split(":")
    if len(parts) != 3 or not is_number(parts[0]):
        return -1
    if len(parts[0]) > 1 and parts[0][0] == "0":
        return -1
    for part in parts[1:]:
        if len(part) != 2 or not is_number(part) or int(part) > 59:
            return -1
    return number_value(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])


def duration(seconds):
    return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


def blank_parts(line):
    return [part for part in line.replace("\t", " ").split(" ") if part != ""]


def card_key(card):
    return (len(card), card)


class Options:
    def __init__(self):
        self.command = ""
        self.files = []
        self.classes = set()
        self.missing = -1
        self.csv = None
        self.slow = 50
        self.folder = None
        self.points = "place"
        self.table = DEFAULT_TABLE
        self.best = LARGEST


def parse_command_line(words):
    options = Options()
    if len(words) == 0 or words[0] not in ALLOWED:
        usage_error("expected results, splits or series")
    options.command = words[0]
    values = {}
    i = 1
    while i < len(words) and words[i].startswith("-"):
        word = words[i]
        if word not in ALLOWED[options.command]:
            usage_error("unknown option " + word)
        if i + 1 >= len(words):
            usage_error("missing value for " + word)
        if word == "--class":
            options.classes.add(words[i + 1])
        else:
            values[word] = words[i + 1]
        i += 2
    options.files = words[i:]
    for word in options.files:
        if word.startswith("-"):
            usage_error("options stand before the files")
    for name in values:
        set_option(options, name, values[name])
    wanted = 1 if options.command == "series" else 3
    if len(options.files) < wanted:
        usage_error("too few files")
    return options


def set_option(options, name, value):
    if name == "--csv":
        options.csv = value
    elif name == "--dir":
        options.folder = value
    elif name == "--points":
        if value != "place" and value != "time":
            usage_error("wrong --points")
        options.points = value
    elif name == "--table":
        table = []
        for part in value.split(","):
            if not is_number(part):
                usage_error("wrong --table")
            table.append(number_value(part))
        options.table = table
    else:
        if not is_number(value):
            usage_error("not a number: " + value)
        amount = number_value(value)
        if name == "--missing":
            options.missing = amount
        elif name == "--slow":
            options.slow = amount
        else:
            if amount < 1:
                usage_error("--best must be at least 1")
            options.best = amount


def read_lines(path):
    text = ""
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except OSError:
        usage_error("cannot read " + path)
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def bad_line(path, number):
    print(path + ":" + str(number) + ": bad line")
    sys.exit(1)


class Course:
    def __init__(self, controls):
        self.controls = controls


class RaceClass:
    def __init__(self, name, course, limit):
        self.name = name
        self.course = course
        self.limit = limit  # seconds, or -1


def read_courses(path):
    courses = {}
    classes = {}
    number = 0
    for line in read_lines(path):
        number += 1
        parts = blank_parts(line.split("#")[0])
        if len(parts) == 0:
            continue
        if parts[0] == "course":
            if len(parts) < 3 or not is_name(parts[1]) or parts[1] in courses:
                bad_line(path, number)
            for control in parts[2:]:
                if not is_control(control):
                    bad_line(path, number)
            courses[parts[1]] = Course(parts[2:])
        elif parts[0] == "class":
            if len(parts) != 3 and len(parts) != 5:
                bad_line(path, number)
            name = parts[1]
            if not is_name(name) or name in classes or parts[2] not in courses:
                bad_line(path, number)
            limit = -1
            if len(parts) == 5:
                if parts[3] != "limit" or not is_number(parts[4]):
                    bad_line(path, number)
                limit = number_value(parts[4]) * 60
            classes[name] = RaceClass(name, parts[2], limit)
        else:
            bad_line(path, number)
    return courses, classes


def table_rows(path, heading):
    """The numbered lines below the heading of a comma separated file."""
    lines = read_lines(path)
    rows = []
    found = False
    number = 0
    for line in lines:
        number += 1
        stripped = line.strip(" \t")
        if stripped == "":
            continue
        if not found:
            if stripped != heading:
                bad_line(path, number)
            found = True
        else:
            rows.append((number, [field.strip(" \t") for field in stripped.split(",")]))
    if not found:
        bad_line(path, len(lines) + 1)
    return rows


class Entry:
    def __init__(self, card, name, club, class_name, start):
        self.card = card
        self.name = name
        self.club = club
        self.class_name = class_name
        self.start = start  # seconds, or -1


def read_entries(path, classes):
    entries = {}
    for row in table_rows(path, ENTRY_HEADING):
        fields = row[1]
        if len(fields) != 5:
            bad_line(path, row[0])
        card = fields[0]
        start = -1
        if fields[4] != "":
            start = parse_time(fields[4])
            if start < 0:
                bad_line(path, row[0])
        if not is_card(card) or card in entries or fields[1] == "" or fields[2] == "":
            bad_line(path, row[0])
        if fields[3] not in classes:
            bad_line(path, row[0])
        entries[card] = Entry(card, fields[1], fields[2], fields[3], start)
    return entries


class Record:
    def __init__(self):
        self.start = -1
        self.finish = -1
        self.controls = []
        self.times = []


def parse_record(parts):
    """The record of the words after the card number, or None."""
    record = Record()
    latest = 0
    for i in range(len(parts)):
        sides = parts[i].split("=")
        if len(sides) != 2:
            return None
        time = parse_time(sides[1])
        if time < latest:
            return None
        latest = time
        if sides[0] == "S" and i == 0:
            record.start = time
        elif sides[0] == "F" and i == len(parts) - 1:
            record.finish = time
        elif is_control(sides[0]):
            record.controls.append(sides[0])
            record.times.append(time)
        else:
            return None
    return record


def read_cards(path, records):
    number = 0
    for line in read_lines(path):
        number += 1
        parts = blank_parts(line)
        if len(parts) == 0:
            continue
        record = parse_record(parts[1:])
        if not is_card(parts[0]) or record is None:
            bad_line(path, number)
        records[parts[0]] = record


class Outcome:
    def __init__(self, entry):
        self.entry = entry
        self.status = ""
        self.time = 0
        self.missing = []
        self.punches = []  # times of the controls found, then of the finish
        self.start = 0
        self.place = 0
        self.behind = 0

    def order(self):
        time = 0
        if self.status == "OK":
            time = self.time
        return (STATUSES.index(self.status), time, self.entry.name, card_key(self.entry.card))


def judge(entry, record, race_class, course, penalty):
    outcome = Outcome(entry)
    if record is None:
        outcome.status = "DNS"
        return outcome
    if record.finish < 0:
        outcome.status = "DNF"
        return outcome
    start = record.start
    if start < 0:
        start = entry.start
    position = 0
    for control in course.controls:
        found = position
        while found < len(record.controls) and record.controls[found] != control:
            found += 1
        if found < len(record.controls):
            outcome.punches.append(record.times[found])
            position = found + 1
        else:
            outcome.missing.append(control)
    outcome.punches.append(record.finish)
    if len(outcome.missing) > 0 and penalty < 0:
        outcome.status = "MP"
        return outcome
    first = record.finish
    if len(record.times) > 0:
        first = record.times[0]
    if start < 0 or start > first:
        outcome.status = "NT"
        return outcome
    outcome.start = start
    outcome.time = record.finish - start
    if len(outcome.missing) > 0:
        outcome.time += penalty * len(outcome.missing)
    if race_class.limit >= 0 and outcome.time > race_class.limit:
        outcome.status = "OVER"
    else:
        outcome.status = "OK"
    return outcome


def class_outcomes(race_class, course, entries, records, penalty):
    """The runners of a class in order, with their places."""
    outcomes = []
    for card in entries:
        entry = entries[card]
        if entry.class_name == race_class.name:
            outcomes.append(judge(entry, records.get(card), race_class, course, penalty))
    ordered = sorted(outcomes, key=lambda o: o.order())
    for i in range(len(ordered)):
        outcome = ordered[i]
        if outcome.status != "OK":
            continue
        if i > 0 and ordered[i - 1].time == outcome.time:
            outcome.place = ordered[i - 1].place
        else:
            outcome.place = i + 1
        outcome.behind = outcome.time - ordered[0].time
    return ordered


def who(entry):
    return entry.name + " (" + entry.club + ")"


def result_line(outcome):
    if outcome.status != "OK":
        line = "-. " + who(outcome.entry) + " " + outcome.status
        if outcome.status == "MP":
            line += " " + " ".join(outcome.missing)
        return line
    line = str(outcome.place) + ". " + who(outcome.entry) + " " + duration(outcome.time)
    if outcome.place > 1:
        line += " +" + duration(outcome.behind)
    if len(outcome.missing) > 0:
        line += " (" + str(len(outcome.missing)) + " missing)"
    return line


def csv_line(outcome):
    place = ""
    time = ""
    behind = ""
    if outcome.status == "OK":
        place = str(outcome.place)
        time = duration(outcome.time)
        behind = duration(outcome.behind)
    entry = outcome.entry
    return ",".join([entry.class_name, place, entry.card, entry.name, entry.club,
                     outcome.status, time, behind])


def write_file(path, lines):
    try:
        with open(path, "wb") as handle:
            text = "".join([line + "\n" for line in lines])
            handle.write(text.encode("utf-8", "surrogateescape"))
    except OSError:
        usage_error("cannot write " + path)


def print_blocks(blocks):
    for i in range(len(blocks)):
        if i > 0:
            print("")
        for line in blocks[i]:
            print(line)


def split_block(options, race_class, course, outcomes):
    lines = ["Class " + race_class.name + ", course " + race_class.course]
    good = [o for o in outcomes if o.status == "OK"]
    legs = []
    for outcome in good:
        times = []
        previous = outcome.start
        for punch in outcome.punches:
            times.append(punch - previous)
            previous = punch
        legs.append(times)
    names = course.controls + ["F"]
    shortest = []
    ordered = []
    if len(good) > 0:
        for k in range(len(names)):
            column = sorted([times[k] for times in legs])
            shortest.append(column[0])
            ranks = {}
            for i in range(len(column)):
                if column[i] not in ranks:
                    ranks[column[i]] = i + 1
            ordered.append(ranks)
    for i in range(len(good)):
        outcome = good[i]
        lines.append(str(outcome.place) + ". " + who(outcome.entry) + " " + duration(outcome.time))
        total = 0
        for k in range(len(names)):
            leg = legs[i][k]
            total += leg
            mark = ""
            if leg * 100 > shortest[k] * (100 + options.slow):
                mark = "!"
            lines.append("    " + names[k] + " " + duration(leg) + " (" + str(ordered[k][leg])
                         + ")" + mark + " " + duration(total))
    if len(good) > 0:
        lines.append("Best legs: " + duration(sum(shortest)))
    return lines


def race_commands(options):
    courses, classes = read_courses(options.files[0])
    entries = read_entries(options.files[1], classes)
    records = {}
    for path in options.files[2:]:
        read_cards(path, records)
    for name in options.classes:
        if name not in classes:
            usage_error("no class " + name)
    wanted = []
    for name in classes:
        if len(options.classes) == 0 or name in options.classes:
            wanted.append(classes[name])
    blocks = []
    printed_names = []
    rows = [RESULT_HEADING]
    for race_class in wanted:
        course = courses[race_class.course]
        outcomes = class_outcomes(race_class, course, entries, records, options.missing)
        if len(outcomes) == 0:
            continue
        printed_names.append(race_class.name)
        if options.command == "splits":
            blocks.append(split_block(options, race_class, course, outcomes))
            continue
        lines = ["Class " + race_class.name + ", course " + race_class.course + ", "
                 + str(len(outcomes)) + " runners"]
        for outcome in outcomes:
            lines.append(result_line(outcome))
            rows.append(csv_line(outcome))
        blocks.append(lines)
    if options.command == "results":
        unknown = sorted([card for card in records if card not in entries], key=card_key)
        if len(unknown) > 0:
            blocks.append(["Unknown cards: " + " ".join(unknown)])
        if options.csv is not None:
            write_file(options.csv, rows)
        print_blocks(blocks)
    elif options.folder is not None:
        write_splits(options.folder, printed_names, blocks)
    else:
        print_blocks(blocks)


def write_splits(folder, names, blocks):
    if len(names) == 0:
        return
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        usage_error("cannot create " + folder)
    paths = []
    for i in range(len(names)):
        path = os.path.join(folder, names[i] + ".txt")
        write_file(path, blocks[i])
        paths.append(path)
    for path in paths:
        print("wrote " + path)


class Finish:
    """What one line of a results file says about a runner."""

    def __init__(self, status, place, time):
        self.status = status
        self.place = place
        self.time = time


def read_race(path):
    """The runners of a results file, by class, name and club."""
    race = {}
    for row in table_rows(path, RESULT_HEADING):
        fields = row[1]
        if len(fields) != 8:
            bad_line(path, row[0])
        key = (fields[0], fields[3], fields[4])
        status = fields[5]
        if not is_name(fields[0]) or fields[3] == "" or fields[4] == "":
            bad_line(path, row[0])
        if status not in STATUSES or key in race:
            bad_line(path, row[0])
        place = 0
        time = 0
        if status == "OK":
            if not is_number(fields[1]):
                bad_line(path, row[0])
            place = number_value(fields[1])
            time = parse_duration(fields[6])
            if place < 1 or time < 0:
                bad_line(path, row[0])
        race[key] = Finish(status, place, time)
    return race


def race_points(options, race):
    best = {}
    for key in race:
        finish = race[key]
        if finish.status == "OK":
            if key[0] not in best or finish.time < best[key[0]]:
                best[key[0]] = finish.time
    points = {}
    for key in race:
        finish = race[key]
        value = 0
        if finish.status == "OK":
            if options.points == "time":
                value = 1000
                if finish.time > 0:
                    value = 1000 * best[key[0]] // finish.time
            elif finish.place <= len(options.table):
                value = options.table[finish.place - 1]
        points[key] = value
    return points


class Total:
    def __init__(self, name, club):
        self.name = name
        self.club = club
        self.total = 0
        self.cells = []


def series_total(options, key, races):
    row = Total(key[1], key[2])
    ran = []
    for i in range(len(races)):
        if key in races[i]:
            ran.append((-races[i][key], i))
    ran.sort()
    counting = set([pair[1] for pair in ran[:options.best]])
    for i in range(len(races)):
        if key not in races[i]:
            row.cells.append("-")
        elif i in counting:
            row.total += races[i][key]
            row.cells.append(str(races[i][key]))
        else:
            row.cells.append("(" + str(races[i][key]) + ")")
    return row


def series_command(options):
    races = []
    for path in options.files:
        races.append(race_points(options, read_race(path)))
    members = {}
    seen = set()
    for race in races:
        for key in race:
            if len(options.classes) > 0 and key[0] not in options.classes:
                continue
            if key not in seen:
                seen.add(key)
                if key[0] not in members:
                    members[key[0]] = []
                members[key[0]].append(key)
    blocks = []
    for class_name in sorted(members):
        totals = [series_total(options, key, races) for key in members[class_name]]
        ordered = sorted(totals, key=lambda t: (-t.total, t.name, t.club))
        lines = ["Class " + class_name + ", " + str(len(ordered)) + " runners"]
        place = 0
        for i in range(len(ordered)):
            row = ordered[i]
            if i == 0 or row.total != ordered[i - 1].total:
                place = i + 1
            lines.append(str(place) + ". " + row.name + " (" + row.club + ") "
                         + str(row.total) + ": " + " ".join(row.cells))
        blocks.append(lines)
    print_blocks(blocks)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    options = parse_command_line(sys.argv[1:])
    if options.command == "series":
        series_command(options)
    else:
        race_commands(options)


main()
