"""Score a sailing regatta: python3 regatta.py [--races] [FILE...]"""
import re
import sys

CODES = {"DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"}


class Faulty(Exception):
    """A statement that breaks a rule."""


class Division:
    def __init__(self, name):
        self.name = name
        self.boats = []
        self.races = []


class SailClass:
    def __init__(self, name, division, rating):
        self.name = name
        self.division = division
        self.rating = rating


class Boat:
    def __init__(self, sail, sail_class, helm):
        self.sail = sail
        self.sail_class = sail_class
        self.helm = helm


class Finish:
    def __init__(self, elapsed, laps):
        self.elapsed = elapsed
        self.laps = laps
        self.penalty = 0
        self.corrected = 0
        self.place = 0


class Race:
    def __init__(self, name, division, start):
        self.name = name
        self.division = division
        self.start = start
        self.finishes = {}   # sail -> Finish
        self.codes = {}      # sail -> code
        self.points = {}     # sail -> tenths of a point, for every boat

    @property
    def counted(self):
        return bool(self.finishes)

    @property
    def starters(self):
        return len(self.finishes) + sum(c != "DNC" for c in self.codes.values())

    def code_of(self, sail):
        """The code of a boat, or None for a finisher."""
        return None if sail in self.finishes else self.codes.get(sail, "DNC")

    def points_text(self, sail):
        text = tenths(self.points[sail])
        if sail in self.finishes:
            return text + (" PEN" if self.finishes[sail].penalty else "")
        return text + " " + self.code_of(sail)


# ---------------------------------------------------------------- input

def require(condition):
    if not condition:
        raise Faulty


def whole(word, low, high=None):
    require(re.fullmatch("[0-9]+", word))
    number = int(word)
    require(number >= low and (high is None or number <= high))
    return number


def time_of_day(word):
    match = re.fullmatch("([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])", word)
    require(match)
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


class Regatta:
    def __init__(self):
        self.title = None
        self.discards = None
        self.divisions = {}
        self.classes = {}
        self.boats = {}
        self.races = {}
        self.race = None     # the last race statement

    def statement(self, words):
        keyword, args = words[0], words[1:]
        require((keyword == "regatta") == (self.title is None))
        handler = self.HANDLERS.get(keyword)
        require(handler)
        method, least, most = handler
        require(len(args) >= least and (most is None or len(args) <= most))
        method(self, *args)

    def add_title(self, *words):
        self.title = " ".join(words)

    def add_discards(self, *words):
        require(self.discards is None)
        numbers = [whole(word, 1) for word in words]
        require(all(a < b for a, b in zip(numbers, numbers[1:])))
        self.discards = numbers

    def add_class(self, name, division, rating):
        require(name not in self.classes)
        rating = whole(rating, 500, 2000)
        if division not in self.divisions:
            self.divisions[division] = Division(division)
        self.classes[name] = SailClass(name, self.divisions[division], rating)

    def add_boat(self, sail, class_name, *helm):
        require(re.fullmatch("[A-Za-z0-9-]+", sail) and sail not in self.boats)
        require(class_name in self.classes)
        boat = Boat(sail, self.classes[class_name], " ".join(helm))
        self.boats[sail] = boat
        boat.sail_class.division.boats.append(boat)

    def add_race(self, name, division, start):
        require(name not in self.races and division in self.divisions)
        self.race = Race(name, self.divisions[division], time_of_day(start))
        self.races[name] = self.race
        self.race.division.races.append(self.race)

    def racing(self, sail):
        """The current race, after checking that the boat may sail in it."""
        require(self.race and sail in self.boats)
        require(self.boats[sail].sail_class.division is self.race.division)
        return self.race

    def race_without_result(self, sail):
        race = self.racing(sail)
        require(sail not in race.finishes and sail not in race.codes)
        return race

    def add_finish(self, sail, time, laps="1"):
        race = self.race_without_result(sail)
        elapsed = time_of_day(time) - race.start
        require(elapsed > 0)
        race.finishes[sail] = Finish(elapsed, whole(laps, 1, 99))

    def add_code(self, sail, code):
        race = self.race_without_result(sail)
        require(code in CODES)
        race.codes[sail] = code

    def add_penalty(self, sail, percent):
        race = self.racing(sail)
        require(sail in race.finishes and not race.finishes[sail].penalty)
        race.finishes[sail].penalty = whole(percent, 1, 100)

    # keyword: (method, fewest and most words after it)
    HANDLERS = {
        "regatta": (add_title, 1, None),
        "discards": (add_discards, 1, None),
        "class": (add_class, 3, 3),
        "boat": (add_boat, 3, None),
        "race": (add_race, 3, 3),
        "finish": (add_finish, 2, 3),
        "code": (add_code, 2, 2),
        "penalty": (add_penalty, 2, 2),
    }


# ---------------------------------------------------------------- scoring

def divide(numerator, denominator):
    """Quotient rounded to the nearest whole number, halves up."""
    return (2 * numerator + denominator) // (2 * denominator)


def score_race(race):
    """Set the points of every boat, except those with RDG."""
    ratings = {b.sail: b.sail_class.rating for b in race.division.boats}
    finishes = race.finishes
    most_laps = max(f.laps for f in finishes.values())
    for sail, finish in finishes.items():
        finish.corrected = divide(finish.elapsed * most_laps * 1000,
                                  finish.laps * ratings[sail])
    times = [f.corrected for f in finishes.values()]
    last = race.starters + 1
    for sail, finish in finishes.items():
        finish.place = 1 + sum(t < finish.corrected for t in times)
        points = 10 * finish.place + 5 * (times.count(finish.corrected) - 1)
        if finish.penalty:
            points += 10 * divide(last * finish.penalty, 100)
            points = min(points, 10 * last)
        race.points[sail] = points
    for sail in ratings:
        code = race.code_of(sail)
        if code == "DNC":
            race.points[sail] = 10 * (len(ratings) + 1)
        elif code and code != "RDG":
            race.points[sail] = 10 * last


def score_redress(races):
    """Set the points of the boats with RDG, once all others are known."""
    for boat in races[0].division.boats if races else []:
        sail = boat.sail
        others = [r.points[sail] for r in races if r.code_of(sail) != "RDG"]
        for race in races:
            if race.code_of(sail) == "RDG":
                race.points[sail] = (divide(sum(others), len(others)) if others
                                     else 10 * (race.starters + 1))


class Standing:
    """The series result of one boat."""

    def __init__(self, boat, races, discards):
        self.boat = boat
        scores = [race.points[boat.sail] for race in races]
        droppable = [i for i, race in enumerate(races)
                     if race.code_of(boat.sail) != "DNE"]
        droppable.sort(key=lambda i: (-scores[i], i))
        dropped = set(droppable[:discards])
        kept = sorted(s for i, s in enumerate(scores) if i not in dropped)
        self.dropped = {races[i].name for i in dropped}
        self.total = sum(scores)
        self.net = sum(kept)
        self.key = (self.net, kept, scores[::-1])


# ---------------------------------------------------------------- output

def tenths(points):
    return f"{points // 10}.{points % 10}"


def clock(seconds, hour_digits=1):
    return (f"{seconds // 3600:0{hour_digits}}:{seconds // 60 % 60:02}"
            f":{seconds % 60:02}")


def table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip(" ")
            for row in rows]


def race_report(race):
    if not race.counted:
        return ["", f"Race {race.name} not counted"]
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    for sail, finish in sorted(race.finishes.items(),
                               key=lambda item: (item[1].place, item[0])):
        rows.append([str(finish.place), sail, str(finish.laps),
                     clock(finish.elapsed), clock(finish.corrected),
                     race.points_text(sail)])
    for sail, code in sorted(race.codes.items()):
        if code != "DNC":
            rows.append(["-", sail, "-", "-", "-", race.points_text(sail)])
    return ["", f"Race {race.name} start {clock(race.start, 2)}"
                f" starters {race.starters}"] + table(rows)


def series_table(division, standings):
    rows = [["Rank", "Sail", "Class", "Helm"]
            + [race.name for race in division.races] + ["Total", "Net"]]
    keys = [standing.key for standing in standings]
    for standing in standings:
        boat = standing.boat
        row = [str(keys.index(standing.key) + 1), boat.sail,
               boat.sail_class.name, boat.helm]
        for race in division.races:
            cell = race.points_text(boat.sail) if race.counted else "-"
            row.append(f"({cell})" if race.name in standing.dropped else cell)
        rows.append(row + [tenths(standing.total), tenths(standing.net)])
    return table(rows)


def division_report(division, discard_steps, with_races):
    races = [race for race in division.races if race.counted]
    for race in races:
        score_race(race)
    score_redress(races)
    discards = sum(n <= len(races) for n in discard_steps)
    standings = [Standing(b, races, discards) for b in division.boats]
    standings.sort(key=lambda s: (s.key, s.boat.sail))
    lines = ["", f"Division {division.name}: boats {len(division.boats)},"
                 f" races {len(races)}, discards {discards}"]
    if with_races:
        for race in division.races:
            lines += race_report(race)
    return lines + [""] + series_table(division, standings)


# ---------------------------------------------------------------- program

def read_sources(names):
    """List of (name, lines); an unreadable file raises OSError."""
    if not names:
        return [("-", sys.stdin.read().split("\n"))]
    sources = []
    for name in names:
        with open(name, encoding="utf-8", errors="surrogateescape") as file:
            sources.append((name, file.read().split("\n")))
    return sources


def main(args):
    names = [arg for arg in args if not arg.startswith("-")]
    options = [arg for arg in args if arg.startswith("-")]
    if any(option != "--races" for option in options):
        print("usage: regatta.py [--races] [FILE...]", file=sys.stderr)
        return 2
    try:
        sources = read_sources(names)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    regatta = Regatta()
    for name, lines in sources:
        for number, line in enumerate(lines, 1):
            words = re.findall("[^ \t]+", line)
            if not words or words[0].startswith("#"):
                continue
            try:
                regatta.statement(words)
            except Faulty:
                print(f"error: {name} line {number}")
                return 1
    if regatta.title is None:
        print("error: no regatta")
        return 1
    print(regatta.title)
    for division in regatta.divisions.values():
        if division.boats:
            print("\n".join(division_report(division, regatta.discards or [],
                                            bool(options))))
    return 0


if __name__ == "__main__":
    sys.set_int_max_str_digits(0)
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
