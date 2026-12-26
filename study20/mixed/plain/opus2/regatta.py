"""Score a sailing regatta: read entries and finishes, print race and series results."""

import re
import sys

CODES = {"DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"}
TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])")


class Faulty(Exception):
    """A statement that breaks a rule."""


class Division:
    def __init__(self, name):
        self.name = name
        self.boats = []
        self.races = []


class Boat:
    def __init__(self, sail, class_name, rating, division, helm):
        self.sail = sail
        self.class_name = class_name
        self.rating = rating
        self.division = division
        self.helm = helm


class Race:
    def __init__(self, name, division, start):
        self.name = name
        self.division = division
        self.start = start
        self.finishes = {}   # sail -> (time, laps)
        self.codes = {}      # sail -> code
        self.penalties = {}  # sail -> percent
        self.scores = {}     # sail -> Score, filled in by score_race
        self.corrected = {}  # sail -> seconds
        self.places = {}     # sail -> place

    @property
    def counted(self):
        return bool(self.finishes)


class Score:
    """The points of a boat in a race, in tenths, and the mark printed after them."""

    def __init__(self, tenths, mark=""):
        self.tenths = tenths
        self.mark = mark
        self.dropped = False

    def text(self):
        text = points(self.tenths) + (" " + self.mark if self.mark else "")
        return "(" + text + ")" if self.dropped else text


def round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def points(tenths):
    return "%d.%d" % divmod(tenths, 10)


def clock(seconds, hour_format="%d"):
    return (hour_format + ":%02d:%02d") % (seconds // 3600, seconds // 60 % 60, seconds % 60)


# ---- reading ----

def require(condition):
    if not condition:
        raise Faulty


def whole(word, low, high=None):
    require(re.fullmatch("[0-9]+", word))
    number = int(word)
    require(number >= low and (high is None or number <= high))
    return number


def time_of_day(word):
    match = TIME.fullmatch(word)
    require(match)
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


class Regatta:
    def __init__(self):
        self.title = None
        self.discards = None
        self.classes = {}    # name -> (division, rating)
        self.divisions = {}
        self.boats = {}
        self.races = {}
        self.race = None

    def statement(self, words):
        handler = getattr(self, "do_" + words[0], None)
        require(handler)
        require((self.title is None) == (words[0] == "regatta"))
        handler(words[1:])

    def do_regatta(self, args):
        require(args)
        self.title = " ".join(args)

    def do_discards(self, args):
        require(args and self.discards is None)
        numbers = [whole(arg, 1) for arg in args]
        require(all(a < b for a, b in zip(numbers, numbers[1:])))
        self.discards = numbers

    def do_class(self, args):
        require(len(args) == 3)
        name, division, rating = args
        require(name not in self.classes)
        rating = whole(rating, 500, 2000)
        if division not in self.divisions:
            self.divisions[division] = Division(division)
        self.classes[name] = (self.divisions[division], rating)

    def do_boat(self, args):
        require(len(args) >= 3)
        sail, class_name = args[:2]
        require(re.fullmatch("[A-Za-z0-9-]+", sail))
        require(sail not in self.boats and class_name in self.classes)
        division, rating = self.classes[class_name]
        boat = Boat(sail, class_name, rating, division, " ".join(args[2:]))
        self.boats[sail] = boat
        division.boats.append(boat)

    def do_race(self, args):
        require(len(args) == 3)
        name, division, start = args
        require(name not in self.races and division in self.divisions)
        self.race = Race(name, self.divisions[division], time_of_day(start))
        self.races[name] = self.race
        self.race.division.races.append(self.race)

    def check_boat(self, sail):
        require(self.race is not None and sail in self.boats)
        require(self.boats[sail].division is self.race.division)

    def check_no_result(self, sail):
        self.check_boat(sail)
        require(sail not in self.race.finishes and sail not in self.race.codes)

    def do_finish(self, args):
        require(len(args) in (2, 3))
        self.check_no_result(args[0])
        time = time_of_day(args[1])
        require(time > self.race.start)
        laps = whole(args[2], 1, 99) if len(args) == 3 else 1
        self.race.finishes[args[0]] = (time, laps)

    def do_code(self, args):
        require(len(args) == 2 and args[1] in CODES)
        self.check_no_result(args[0])
        self.race.codes[args[0]] = args[1]

    def do_penalty(self, args):
        require(len(args) == 2)
        self.check_boat(args[0])
        require(args[0] in self.race.finishes and args[0] not in self.race.penalties)
        self.race.penalties[args[0]] = whole(args[1], 1, 100)


# ---- scoring ----

def score_race(race):
    """Score everything but RDG, which needs the other races."""
    boats = race.division.boats
    starters = [b for b in boats
                if b.sail in race.finishes or race.codes.get(b.sail, "DNC") != "DNC"]
    race.starters = len(starters)
    race.last = 10 * (len(starters) + 1)
    most_laps = max(laps for _, laps in race.finishes.values())
    for boat in boats:
        if boat.sail in race.finishes:
            time, laps = race.finishes[boat.sail]
            race.corrected[boat.sail] = round_half_up(
                (time - race.start) * most_laps * 1000, laps * boat.rating)
    times = sorted(race.corrected.values())
    for boat in boats:
        sail = boat.sail
        if sail in race.finishes:
            place = times.index(race.corrected[sail]) + 1
            race.places[sail] = place
            shared = times.count(race.corrected[sail])
            score = Score(10 * place + 5 * (shared - 1))
            if sail in race.penalties:
                extra = 10 * round_half_up(race.last // 10 * race.penalties[sail], 100)
                score = Score(min(score.tenths + extra, race.last), "PEN")
        else:
            code = race.codes.get(sail, "DNC")
            score = Score(10 * (len(boats) + 1) if code == "DNC" else race.last, code)
        race.scores[sail] = score


def score_redress(boat, races):
    scores = [race.scores[boat.sail] for race in races]
    others = [score.tenths for score in scores if score.mark != "RDG"]
    if others:
        for score in scores:
            if score.mark == "RDG":
                score.tenths = round_half_up(sum(others), len(others))


class Standing:
    """The series result of one boat."""

    def __init__(self, boat, races, discards):
        self.boat = boat
        scores = [race.scores[boat.sail] for race in races]
        droppable = [score for score in scores if score.mark != "DNE"]
        droppable.sort(key=lambda score: -score.tenths)  # stable: earlier race first
        for score in droppable[:discards]:
            score.dropped = True
        kept = sorted(score.tenths for score in scores if not score.dropped)
        self.total = sum(score.tenths for score in scores)
        self.net = sum(kept)
        self.key = (self.net, kept, [score.tenths for score in reversed(scores)])


# ---- output ----

def table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip(" ")
            for row in rows]


def race_report(race):
    if not race.counted:
        return ["", "Race %s not counted" % race.name]
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    for sail in sorted(race.places, key=lambda sail: (race.places[sail], sail)):
        time, laps = race.finishes[sail]
        rows.append([str(race.places[sail]), sail, str(laps), clock(time - race.start),
                     clock(race.corrected[sail]), race.scores[sail].text()])
    for sail in sorted(race.codes):
        if race.codes[sail] != "DNC":
            rows.append(["-", sail, "-", "-", "-", race.scores[sail].text()])
    return ["", "Race %s start %s starters %d"
            % (race.name, clock(race.start, "%02d"), race.starters)] + table(rows)


def division_report(division, discard_steps, with_races):
    counted = [race for race in division.races if race.counted]
    for race in counted:
        score_race(race)
    for boat in division.boats:
        score_redress(boat, counted)
    discards = sum(step <= len(counted) for step in discard_steps)
    lines = ["", "Division %s: boats %d, races %d, discards %d"
             % (division.name, len(division.boats), len(counted), discards)]
    if with_races:
        # Printed before the discards are marked: parentheses are for the series only.
        for race in division.races:
            lines += race_report(race)
    standings = [Standing(boat, counted, discards) for boat in division.boats]
    standings.sort(key=lambda standing: (standing.key, standing.boat.sail))
    keys = [standing.key for standing in standings]
    rows = [["Rank", "Sail", "Class", "Helm"] + [race.name for race in division.races]
            + ["Total", "Net"]]
    rank = 1
    for index, standing in enumerate(standings):
        if index and keys[index] != keys[index - 1]:
            rank = index + 1
        boat = standing.boat
        rows.append([str(rank), boat.sail, boat.class_name, boat.helm]
                    + [race.scores[boat.sail].text() if race.counted else "-"
                       for race in division.races]
                    + [points(standing.total), points(standing.net)])
    return lines + [""] + table(rows)


# ---- main ----

def write(lines):
    text = "".join(line + "\n" for line in lines)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    sys.stdout.flush()


def read(name):
    if name is None:
        data = sys.stdin.buffer.read()
    else:
        with open(name, "rb") as file:
            data = file.read()
    return data.decode("utf-8", "surrogateescape").replace("\r\n", "\n").split("\n")


def main(args):
    sys.set_int_max_str_digits(0)
    if any(arg.startswith("-") and arg != "--races" for arg in args):
        print("usage: regatta.py [--races] [FILE...]", file=sys.stderr)
        return 2
    names = [arg for arg in args if arg != "--races"]
    try:
        inputs = [(name, read(name)) for name in names or [None]]
    except (OSError, ValueError) as error:
        print("regatta.py: %s" % error, file=sys.stderr)
        return 2
    regatta = Regatta()
    for name, lines in inputs:
        for number, line in enumerate(lines, 1):
            words = re.findall(r"[^ \t]+", line)
            if not words or words[0].startswith("#"):
                continue
            try:
                regatta.statement(words)
            except Faulty:
                shown = "-" if name is None else os_text(name)
                write(["error: %s line %d" % (shown, number)])
                return 1
    if regatta.title is None:
        write(["error: no regatta"])
        return 1
    lines = [regatta.title]
    for division in regatta.divisions.values():
        if division.boats:
            lines += division_report(division, regatta.discards or [], len(names) < len(args))
    write(lines)
    return 0


def os_text(name):
    """A command line argument in the form in which file contents are decoded."""
    return name.encode(sys.getfilesystemencoding(), "surrogateescape").decode(
        "utf-8", "surrogateescape")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
