"""Score a sailing regatta. Usage: python3 regatta.py [--races] [FILE...]"""

import re
import sys

CODES = {"DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"}
NUMBER = re.compile(r"[0-9]+")
SAIL = re.compile(r"[A-Za-z0-9-]+")
TIME = re.compile(r"([0-9]{2}):([0-9]{2}):([0-9]{2})")


class Faulty(Exception):
    pass


def require(condition):
    if not condition:
        raise Faulty


def number(word, low, high=None):
    require(NUMBER.fullmatch(word))
    value = int(word)
    require(value >= low and (high is None or value <= high))
    return value


def clock(word):
    match = TIME.fullmatch(word)
    require(match)
    hours, minutes, seconds = map(int, match.groups())
    require(hours < 24 and minutes < 60 and seconds < 60)
    return hours * 3600 + minutes * 60 + seconds


class Race:
    def __init__(self, name, division, start):
        self.name = name
        self.division = division
        self.start = start
        self.finishes = {}   # sail -> (time, laps)
        self.codes = {}      # sail -> code
        self.penalties = {}  # sail -> percent

    @property
    def counted(self):
        return bool(self.finishes)


class Regatta:
    def __init__(self):
        self.title = None
        self.discards = None
        self.classes = {}    # name -> (division, rating)
        self.divisions = []  # in creation order
        self.boats = {}      # sail -> (class name, helm)
        self.races = []
        self.race_names = set()

    def read(self, words):
        keyword, args = words[0], words[1:]
        if self.title is None:
            require(keyword == "regatta" and args)
            self.title = " ".join(args)
            return
        handler = {
            "discards": self.read_discards,
            "class": self.read_class,
            "boat": self.read_boat,
            "race": self.read_race,
            "finish": self.read_finish,
            "code": self.read_code,
            "penalty": self.read_penalty,
        }.get(keyword)
        require(handler)
        handler(args)

    def read_discards(self, args):
        require(self.discards is None and args)
        values = [number(word, 1) for word in args]
        require(all(a < b for a, b in zip(values, values[1:])))
        self.discards = values

    def read_class(self, args):
        require(len(args) == 3)
        name, division, rating = args
        require(name not in self.classes)
        self.classes[name] = (division, number(rating, 500, 2000))
        if division not in self.divisions:
            self.divisions.append(division)

    def read_boat(self, args):
        require(len(args) >= 3)
        sail, class_name = args[0], args[1]
        require(SAIL.fullmatch(sail) and sail not in self.boats)
        require(class_name in self.classes)
        self.boats[sail] = (class_name, " ".join(args[2:]))

    def read_race(self, args):
        require(len(args) == 3)
        name, division, start = args
        require(name not in self.race_names and division in self.divisions)
        self.races.append(Race(name, division, clock(start)))
        self.race_names.add(name)

    def division_of(self, sail):
        return self.classes[self.boats[sail][0]][0]

    def current_race(self, sail):
        require(self.races and sail in self.boats)
        race = self.races[-1]
        require(self.division_of(sail) == race.division)
        return race

    def read_finish(self, args):
        require(len(args) in (2, 3))
        sail = args[0]
        race = self.current_race(sail)
        time = clock(args[1])
        laps = number(args[2], 1, 99) if len(args) == 3 else 1
        require(time > race.start)
        require(sail not in race.finishes and sail not in race.codes)
        race.finishes[sail] = (time, laps)

    def read_code(self, args):
        require(len(args) == 2)
        sail, code = args
        race = self.current_race(sail)
        require(code in CODES)
        require(sail not in race.finishes and sail not in race.codes)
        race.codes[sail] = code

    def read_penalty(self, args):
        require(len(args) == 2)
        sail = args[0]
        race = self.current_race(sail)
        percent = number(args[1], 1, 100)
        require(sail in race.finishes and sail not in race.penalties)
        race.penalties[sail] = percent


# Scoring. All points are kept as integers in tenths.

class Result:
    def __init__(self):
        self.points = None
        self.mark = None  # a code, "PEN" or None
        self.place = None
        self.laps = None
        self.elapsed = None
        self.corrected = None

    def text(self):
        value = "%d.%d" % divmod(self.points, 10)
        return value + " " + self.mark if self.mark else value


def round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def score_race(regatta, race, sails):
    """Return (number of starters, {sail: Result}); RDG points stay None."""
    codes = {s: race.codes.get(s, "DNC") for s in sails if s not in race.finishes}
    starters = len(race.finishes) + sum(c != "DNC" for c in codes.values())
    last = starters + 1
    results = {}
    for sail, code in codes.items():
        result = results[sail] = Result()
        result.mark = code
        if code == "DNC":
            result.points = (len(sails) + 1) * 10
        elif code != "RDG":
            result.points = last * 10

    most_laps = max(laps for _, laps in race.finishes.values())
    for sail, (time, laps) in race.finishes.items():
        result = results[sail] = Result()
        rating = regatta.classes[regatta.boats[sail][0]][1]
        result.laps = laps
        result.elapsed = time - race.start
        result.corrected = round_half_up(
            result.elapsed * most_laps * 1000, laps * rating)

    ordered = sorted(race.finishes, key=lambda s: results[s].corrected)
    first = 0
    while first < len(ordered):
        end = first + 1
        while (end < len(ordered)
               and results[ordered[end]].corrected == results[ordered[first]].corrected):
            end += 1
        for sail in ordered[first:end]:
            results[sail].place = first + 1
            # Average of places first+1 .. end, in tenths.
            results[sail].points = (first + 1 + end) * 5
        first = end

    for sail, percent in race.penalties.items():
        result = results[sail]
        extra = round_half_up(last * percent, 100) * 10
        result.points = min(result.points + extra, last * 10)
        result.mark = "PEN"
    return starters, results


def give_redress(sails, scored):
    """Fill in RDG points. scored is a list of (starters, results)."""
    for sail in sails:
        others = [results[sail].points for _, results in scored
                  if results[sail].mark != "RDG"]
        for starters, results in scored:
            if results[sail].mark == "RDG":
                results[sail].points = (
                    round_half_up(sum(others), len(others)) if others
                    else (starters + 1) * 10)


class Standing:
    def __init__(self, sail, results, discards):
        self.sail = sail
        droppable = [i for i, r in enumerate(results) if r.mark != "DNE"]
        droppable.sort(key=lambda i: (-results[i].points, i))
        self.dropped = set(droppable[:discards])
        points = [r.points for r in results]
        self.total = sum(points)
        kept = sorted(p for i, p in enumerate(points) if i not in self.dropped)
        self.net = sum(kept)
        self.key = (self.net, kept, points[::-1])


# Output.

def table(rows):
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip(" ")
            for row in rows]


def clock_text(seconds):
    return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


def race_report(race, starters, results):
    if not race.counted:
        return ["", "Race %s not counted" % race.name]
    finishers = sorted(race.finishes, key=lambda s: (results[s].place, s))
    others = sorted(s for s, r in results.items()
                    if s not in race.finishes and r.mark != "DNC")
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    for sail in finishers:
        r = results[sail]
        rows.append([str(r.place), sail, str(r.laps), clock_text(r.elapsed),
                     clock_text(r.corrected), r.text()])
    for sail in others:
        rows.append(["-", sail, "-", "-", "-", results[sail].text()])
    head = "Race %s start %02d:%02d:%02d starters %d" % (
        race.name, race.start // 3600, race.start // 60 % 60,
        race.start % 60, starters)
    return ["", head] + table(rows)


def division_report(regatta, division, show_races):
    sails = [s for s in regatta.boats if regatta.division_of(s) == division]
    races = [r for r in regatta.races if r.division == division]
    by_race = {r.name: score_race(regatta, r, sails) for r in races if r.counted}
    scored = [by_race[r.name] for r in races if r.counted]
    give_redress(sails, scored)
    discards = sum(n <= len(scored) for n in regatta.discards or [])

    lines = ["", "Division %s: boats %d, races %d, discards %d"
             % (division, len(sails), len(scored), discards)]
    if show_races:
        for race in races:
            starters, results = by_race.get(race.name, (0, {}))
            lines += race_report(race, starters, results)

    standings = [Standing(s, [results[s] for _, results in scored], discards)
                 for s in sails]
    standings.sort(key=lambda s: (s.key, s.sail))
    rows = [["Rank", "Sail", "Class", "Helm"]
            + [r.name for r in races] + ["Total", "Net"]]
    rank = 0
    for position, standing in enumerate(standings):
        if position == 0 or standing.key != standings[position - 1].key:
            rank = position + 1
        cells = []
        counted_index = 0
        for race in races:
            if not race.counted:
                cells.append("-")
                continue
            text = by_race[race.name][1][standing.sail].text()
            if counted_index in standing.dropped:
                text = "(%s)" % text
            cells.append(text)
            counted_index += 1
        class_name, helm = regatta.boats[standing.sail]
        rows.append([str(rank), standing.sail, class_name, helm] + cells
                    + ["%d.%d" % divmod(standing.total, 10),
                       "%d.%d" % divmod(standing.net, 10)])
    return lines + [""] + table(rows)


def report(regatta, show_races):
    lines = [regatta.title]
    used = {regatta.division_of(s) for s in regatta.boats}
    for division in regatta.divisions:
        if division in used:
            lines += division_report(regatta, division, show_races)
    return "\n".join(lines) + "\n"


# Input.

def read_source(name):
    if name is None:
        data = sys.stdin.buffer.read()
    else:
        with open(name, "rb") as handle:
            data = handle.read()
    text = data.decode("utf-8", "surrogateescape")
    return text.replace("\r\n", "\n").split("\n")


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    show_races = False
    names = []
    for arg in argv:
        if arg == "--races":
            show_races = True
        elif arg.startswith("-"):
            print("usage: regatta.py [--races] [FILE...]", file=sys.stderr)
            return 2
        else:
            names.append(arg)
    try:
        sources = [(n, read_source(n)) for n in names] or [(None, read_source(None))]
    except (OSError, ValueError) as error:
        print("regatta: %s" % error, file=sys.stderr)
        return 2

    regatta = Regatta()
    for name, lines in sources:
        for line_number, line in enumerate(lines, 1):
            words = [w for w in re.split(r"[ \t]+", line) if w]
            if not words or words[0].startswith("#"):
                continue
            try:
                regatta.read(words)
            except Faulty:
                emit("error: %s line %d\n" % (name or "-", line_number))
                return 1
    if regatta.title is None:
        emit("error: no regatta\n")
        return 1
    emit(report(regatta, show_races))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
