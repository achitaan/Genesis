import sys

CODES = ("DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG")
DIGITS = "0123456789"
SAIL_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"


class BoatClass:
    def __init__(self, name, division, rating):
        self.name = name
        self.division = division
        self.rating = rating


class Boat:
    def __init__(self, sail, cls, helm):
        self.sail = sail
        self.cls = cls
        self.helm = helm


class Entry:
    def __init__(self, time, laps, code):
        self.time = time
        self.laps = laps
        self.code = code
        self.penalty = 0


class Race:
    def __init__(self, name, division, start):
        self.name = name
        self.division = division
        self.start = start
        self.entries = {}


class Data:
    def __init__(self):
        self.title = ""
        self.discards = []
        self.classes = {}
        self.divisions = []
        self.boats = {}
        self.races = []
        self.race_names = set()


class Fault(Exception):
    pass


def check(condition):
    if not condition:
        raise Fault()


def number(word):
    check(len(word) > 0)
    for c in word:
        check(c in DIGITS)
    stripped = word.lstrip("0")
    check(len(stripped) < 100)
    if stripped == "":
        return 0
    return int(stripped)


def clock(word):
    check(len(word) == 8 and word[2] == ":" and word[5] == ":")
    for i in (0, 1, 3, 4, 6, 7):
        check(word[i] in DIGITS)
    hours = int(word[0:2])
    minutes = int(word[3:5])
    seconds = int(word[6:8])
    check(hours <= 23 and minutes <= 59 and seconds <= 59)
    return hours * 3600 + minutes * 60 + seconds


def statement(data, words):
    key = words[0]
    args = words[1:]
    count = len(args)
    if data.title == "":
        check(key == "regatta" and count >= 1)
        data.title = " ".join(args)
        return
    if key == "discards":
        check(count >= 1 and len(data.discards) == 0)
        values = []
        previous = 0
        for word in args:
            value = number(word)
            check(value >= 1 and value > previous)
            values.append(value)
            previous = value
        data.discards = values
    elif key == "class":
        check(count == 3)
        rating = number(args[2])
        check(args[0] not in data.classes and 500 <= rating <= 2000)
        data.classes[args[0]] = BoatClass(args[0], args[1], rating)
        if args[1] not in data.divisions:
            data.divisions.append(args[1])
    elif key == "boat":
        check(count >= 3)
        sail = args[0]
        for c in sail:
            check(c in SAIL_CHARS)
        check(sail not in data.boats and args[1] in data.classes)
        data.boats[sail] = Boat(sail, data.classes[args[1]], " ".join(args[2:]))
    elif key == "race":
        check(count == 3)
        check(args[0] not in data.race_names and args[1] in data.divisions)
        start = clock(args[2])
        data.race_names.add(args[0])
        data.races.append(Race(args[0], args[1], start))
    elif key == "finish" or key == "code" or key == "penalty":
        check(len(data.races) > 0 and count >= 2)
        race = data.races[-1]
        sail = args[0]
        check(sail in data.boats)
        check(data.boats[sail].cls.division == race.division)
        if key == "finish":
            check(count <= 3 and sail not in race.entries)
            time = clock(args[1])
            check(time > race.start)
            laps = 1
            if count == 3:
                laps = number(args[2])
                check(1 <= laps <= 99)
            race.entries[sail] = Entry(time, laps, "")
        elif key == "code":
            check(count == 2 and sail not in race.entries and args[1] in CODES)
            race.entries[sail] = Entry(0, 0, args[1])
        else:
            check(count == 2 and sail in race.entries)
            entry = race.entries[sail]
            check(entry.code == "" and entry.penalty == 0)
            percent = number(args[1])
            check(1 <= percent <= 100)
            entry.penalty = percent
    else:
        check(False)


def split_words(line):
    words = []
    for word in line.replace("\t", " ").split(" "):
        if word != "":
            words.append(word)
    return words


def parse(data, name, text):
    number_of_line = 0
    for line in text.split("\n"):
        number_of_line += 1
        words = split_words(line)
        if len(words) == 0 or words[0].startswith("#"):
            continue
        try:
            statement(data, words)
        except Fault:
            print("error: " + name + " line " + str(number_of_line))
            sys.exit(1)


class Score:
    def __init__(self, sail):
        self.sail = sail
        self.points = 0
        self.code = ""
        self.pen = False
        self.place = 0
        self.laps = 0
        self.elapsed = 0
        self.corrected = 0
        self.dropped = False


class Result:
    def __init__(self, race):
        self.race = race
        self.counted = False
        self.starters = 0
        self.scores = {}


def score_race(data, race, sails):
    result = Result(race)
    most_laps = 0
    for sail in race.entries:
        entry = race.entries[sail]
        if entry.code == "" and entry.laps > most_laps:
            most_laps = entry.laps
    if most_laps == 0:
        return result
    result.counted = True
    finishers = []
    for sail in sails:
        score = Score(sail)
        result.scores[sail] = score
        if sail in race.entries:
            entry = race.entries[sail]
            score.code = entry.code
        else:
            score.code = "DNC"
        if score.code != "DNC":
            result.starters += 1
        if score.code == "":
            entry = race.entries[sail]
            score.laps = entry.laps
            score.elapsed = entry.time - race.start
            top = score.elapsed * most_laps * 1000
            bottom = entry.laps * data.boats[sail].cls.rating
            score.corrected = (2 * top + bottom) // (2 * bottom)
            finishers.append((score.corrected, sail))
    finishers.sort()
    last = result.starters + 1
    i = 0
    while i < len(finishers):
        j = i
        while j < len(finishers) and finishers[j][0] == finishers[i][0]:
            j += 1
        for k in range(i, j):
            score = result.scores[finishers[k][1]]
            score.place = i + 1
            score.points = 10 * (i + 1) + 5 * (j - i - 1)
        i = j
    for sail in sails:
        score = result.scores[sail]
        if score.code == "":
            percent = race.entries[sail].penalty
            if percent > 0:
                extra = (2 * last * percent + 100) // 200
                score.points = min(score.points + 10 * extra, 10 * last)
                score.pen = True
        elif score.code == "DNC":
            score.points = 10 * (len(sails) + 1)
        else:
            score.points = 10 * last
    return result


def redress(results, sails):
    for sail in sails:
        total = 0
        n = 0
        for result in results:
            if result.counted and result.scores[sail].code != "RDG":
                total += result.scores[sail].points
                n += 1
        if n == 0:
            continue
        average = (2 * total + n) // (2 * n)
        for result in results:
            if result.counted and result.scores[sail].code == "RDG":
                result.scores[sail].points = average


def tenths(value):
    return str(value // 10) + "." + str(value % 10)


def cell(score):
    text = tenths(score.points)
    if score.code != "":
        text += " " + score.code
    elif score.pen:
        text += " PEN"
    return text


def duration(seconds):
    return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


def print_table(rows):
    widths = [0] * len(rows[0])
    for row in rows:
        for i in range(len(row)):
            widths[i] = max(widths[i], len(row[i]))
    for row in rows:
        parts = []
        for i in range(len(row)):
            parts.append(row[i] + " " * (widths[i] - len(row[i])))
        print("  ".join(parts).rstrip(" "))


def print_race(result):
    race = result.race
    print("")
    if not result.counted:
        print("Race " + race.name + " not counted")
        return
    start = race.start
    text = "%02d:%02d:%02d" % (start // 3600, start // 60 % 60, start % 60)
    print("Race " + race.name + " start " + text + " starters " + str(result.starters))
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    placed = []
    others = []
    for sail in result.scores:
        score = result.scores[sail]
        if score.code == "":
            placed.append((score.place, sail))
        elif score.code != "DNC":
            others.append(sail)
    placed.sort()
    others.sort()
    for pair in placed:
        score = result.scores[pair[1]]
        rows.append([str(score.place), score.sail, str(score.laps), duration(score.elapsed), duration(score.corrected), cell(score)])
    for sail in others:
        rows.append(["-", sail, "-", "-", "-", cell(result.scores[sail])])
    print_table(rows)


class Standing:
    def __init__(self, sail):
        self.sail = sail
        self.total = 0
        self.net = 0
        self.kept = []
        self.backwards = []

    def key(self):
        return (self.net, self.kept, self.backwards)


def standing(sail, results, discards):
    row = Standing(sail)
    order = []
    index = 0
    for result in results:
        if result.counted:
            score = result.scores[sail]
            row.total += score.points
            if score.code != "DNE":
                order.append((-score.points, index))
        index += 1
    order.sort()
    for pair in order[:discards]:
        results[pair[1]].scores[sail].dropped = True
    for result in results:
        if result.counted:
            score = result.scores[sail]
            if not score.dropped:
                row.net += score.points
                row.kept.append(score.points)
            row.backwards.append(score.points)
    row.kept.sort()
    row.backwards.reverse()
    return row


def print_division(data, division, show_races):
    sails = []
    for sail in data.boats:
        if data.boats[sail].cls.division == division:
            sails.append(sail)
    if len(sails) == 0:
        return
    sails.sort()
    results = []
    counted = 0
    for race in data.races:
        if race.division == division:
            result = score_race(data, race, sails)
            results.append(result)
            if result.counted:
                counted += 1
    redress(results, sails)
    discards = 0
    for value in data.discards:
        if value <= counted:
            discards += 1
    print("")
    print("Division %s: boats %d, races %d, discards %d" % (division, len(sails), counted, discards))
    if show_races:
        for result in results:
            print_race(result)
    standings = []
    for sail in sails:
        standings.append(standing(sail, results, discards))
    ordered = sorted(standings, key=lambda s: s.key())
    header = ["Rank", "Sail", "Class", "Helm"]
    for result in results:
        header.append(result.race.name)
    header.append("Total")
    header.append("Net")
    rows = [header]
    rank = 0
    for i in range(len(ordered)):
        row = ordered[i]
        if i == 0 or row.key() != ordered[i - 1].key():
            rank = i + 1
        boat = data.boats[row.sail]
        cells = [str(rank), row.sail, boat.cls.name, boat.helm]
        for result in results:
            if not result.counted:
                cells.append("-")
                continue
            score = result.scores[row.sail]
            if score.dropped:
                cells.append("(" + cell(score) + ")")
            else:
                cells.append(cell(score))
        cells.append(tenths(row.total))
        cells.append(tenths(row.net))
        rows.append(cells)
    print("")
    print_table(rows)


def read_inputs(names):
    texts = []
    try:
        if len(names) == 0:
            raw = sys.stdin.buffer.read()
            texts.append(("-", raw.decode("utf-8", "surrogateescape")))
        for name in names:
            with open(name, "rb") as handle:
                raw = handle.read()
            texts.append((name, raw.decode("utf-8", "surrogateescape")))
    except OSError:
        sys.stderr.write("cannot read input\n")
        sys.exit(2)
    return texts


def main():
    show_races = False
    names = []
    for arg in sys.argv[1:]:
        if arg == "--races":
            show_races = True
        elif arg.startswith("-"):
            sys.stderr.write("usage: regatta.py [--races] [FILE...]\n")
            sys.exit(2)
        else:
            names.append(arg)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    data = Data()
    for pair in read_inputs(names):
        parse(data, pair[0], pair[1])
    if data.title == "":
        print("error: no regatta")
        sys.exit(1)
    print(data.title)
    for division in data.divisions:
        print_division(data, division, show_races)


main()
