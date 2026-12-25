"""Score a sailing regatta: handicap races, discards and ties."""
import re
import sys
from collections import defaultdict

STARTED_CODES = {"DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"}
CODES = STARTED_CODES | {"DNC"}
SAIL = re.compile(r"[A-Za-z0-9-]+")
TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9]):([0-5][0-9])")


class Fault(Exception):
    """A statement breaks a rule."""


def round_div(a, b):
    """a / b rounded to the nearest whole number, halves up."""
    return (2 * a + b) // (2 * b)


def whole(text, low, high=None):
    if not re.fullmatch("[0-9]+", text):
        raise Fault
    value = int(text)
    if value < low or (high is not None and value > high):
        raise Fault
    return value


def clock(text):
    match = TIME.fullmatch(text)
    if not match:
        raise Fault
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def show_time(seconds):
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def show_points(tenths):
    return f"{tenths // 10}.{tenths % 10}"


class Boat:
    def __init__(self, sail, class_name, rating, helm):
        self.sail = sail
        self.class_name = class_name
        self.rating = rating
        self.helm = helm


class Result:
    """What the input says about one boat in one race, and its points."""

    def __init__(self, code="", elapsed=None, laps=None):
        self.code = code
        self.elapsed = elapsed
        self.laps = laps
        self.penalty = 0
        self.corrected = None
        self.place = None
        self.points = 0

    def cell(self):
        label = self.code or ("PEN" if self.penalty else "")
        return show_points(self.points) + (" " + label if label else "")


class Race:
    def __init__(self, name, division, start):
        self.name = name
        self.division = division
        self.start = start
        self.results = {}
        self.starters = 0

    def finishers(self):
        return [sail for sail, r in self.results.items() if r.elapsed is not None]


class Division:
    def __init__(self, name):
        self.name = name
        self.boats = []
        self.races = []


class Regatta:
    """The statements read so far."""

    def __init__(self):
        self.title = None
        self.discards = None
        self.classes = {}
        self.divisions = {}
        self.boats = {}
        self.races = {}
        self.race = None

    def statement(self, words):
        keyword, args = words[0], words[1:]
        handler = self.HANDLERS.get(keyword)
        if handler is None or (self.title is None and keyword != "regatta"):
            raise Fault
        try:
            handler(self, *args)
        except TypeError:
            raise Fault from None

    def set_title(self, first, *rest):
        if self.title is not None:
            raise Fault
        self.title = " ".join((first,) + rest)

    def set_discards(self, first, *rest):
        if self.discards is not None:
            raise Fault
        limits = [whole(word, 1) for word in (first,) + rest]
        if any(a >= b for a, b in zip(limits, limits[1:])):
            raise Fault
        self.discards = limits

    def add_class(self, name, division, rating):
        if name in self.classes:
            raise Fault
        number = whole(rating, 500, 2000)
        if division not in self.divisions:
            self.divisions[division] = Division(division)
        self.classes[name] = (self.divisions[division], number)

    def add_boat(self, sail, class_name, first, *rest):
        if not SAIL.fullmatch(sail) or sail in self.boats or class_name not in self.classes:
            raise Fault
        division, rating = self.classes[class_name]
        boat = Boat(sail, class_name, rating, " ".join((first,) + rest))
        self.boats[sail] = (boat, division)
        division.boats.append(boat)

    def add_race(self, name, division, start):
        if name in self.races or division not in self.divisions:
            raise Fault
        self.race = Race(name, self.divisions[division], clock(start))
        self.races[name] = self.race
        self.race.division.races.append(self.race)

    def new_entry(self, sail):
        """Check that the boat may get a finish or a code in the present race."""
        if self.race is None or sail not in self.boats:
            raise Fault
        if self.boats[sail][1] is not self.race.division or sail in self.race.results:
            raise Fault

    def add_finish(self, sail, time, laps="1"):
        self.new_entry(sail)
        elapsed = clock(time) - self.race.start
        if elapsed <= 0:
            raise Fault
        self.race.results[sail] = Result(elapsed=elapsed, laps=whole(laps, 1, 99))

    def add_code(self, sail, code):
        self.new_entry(sail)
        if code not in CODES:
            raise Fault
        self.race.results[sail] = Result(code=code)

    def add_penalty(self, sail, percent):
        result = self.race.results.get(sail) if self.race else None
        if result is None or result.elapsed is None or result.penalty:
            raise Fault
        result.penalty = whole(percent, 1, 100)

    HANDLERS = {
        "regatta": set_title, "discards": set_discards, "class": add_class,
        "boat": add_boat, "race": add_race, "finish": add_finish,
        "code": add_code, "penalty": add_penalty,
    }


def score_race(race, boats):
    """Give corrected times, places and points; RDG stays open."""
    ratings = {boat.sail: boat.rating for boat in boats}
    finishers = race.finishers()
    most_laps = max(race.results[sail].laps for sail in finishers)
    groups = defaultdict(list)
    for sail in finishers:
        result = race.results[sail]
        result.corrected = round_div(result.elapsed * most_laps * 1000,
                                     result.laps * ratings[sail])
        groups[result.corrected].append(result)
    race.starters = sum(r.code != "DNC" for r in race.results.values())
    worst = race.starters + 1
    place = 1
    for corrected in sorted(groups):
        group = groups[corrected]
        shared = 10 * place + 5 * (len(group) - 1)
        for result in group:
            result.place = place
            result.points = shared
            if result.penalty:
                extra = 10 * round_div(worst * result.penalty, 100)
                result.points = min(shared + extra, 10 * worst)
        place += len(group)
    for boat in boats:
        result = race.results.setdefault(boat.sail, Result(code="DNC"))
        if result.code == "DNC":
            result.points = 10 * (len(boats) + 1)
        elif result.code:
            result.points = 10 * worst


def give_redress(boat, races):
    results = [race.results[boat.sail] for race in races]
    others = [r.points for r in results if r.code != "RDG"]
    if others:
        for result in results:
            if result.code == "RDG":
                result.points = round_div(sum(others), len(others))


class Standing:
    """The series score of one boat."""

    def __init__(self, boat, races, discards):
        self.boat = boat
        results = [race.results[boat.sail] for race in races]
        allowed = [i for i, r in enumerate(results) if r.code != "DNE"]
        allowed.sort(key=lambda i: (-results[i].points, i))
        dropped = set(allowed[:discards])
        self.dropped = {races[i].name for i in dropped}
        kept = [r.points for i, r in enumerate(results) if i not in dropped]
        self.total = sum(r.points for r in results)
        self.net = sum(kept)
        self.key = (self.net, sorted(kept), [r.points for r in reversed(results)])
        self.rank = 0


def rank_division(division, races, discards):
    standings = [Standing(boat, races, discards) for boat in division.boats]
    standings.sort(key=lambda s: (s.key, s.boat.sail))
    for index, standing in enumerate(standings):
        before = standings[index - 1] if index else None
        tied = before is not None and before.key == standing.key
        standing.rank = before.rank if tied else index + 1
    return standings


def table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip()
            for row in rows]


def race_lines(race, counted):
    if not counted:
        return ["", f"Race {race.name} not counted"]
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    shown = [(r.place or 10 ** 9, sail, r) for sail, r in race.results.items()
             if r.code != "DNC"]
    for place, sail, result in sorted(shown, key=lambda item: item[:2]):
        if result.code:
            rows.append(["-", sail, "-", "-", "-", result.cell()])
        else:
            rows.append([str(place), sail, str(result.laps), show_time(result.elapsed),
                         show_time(result.corrected), result.cell()])
    return ["", f"Race {race.name} start {race.start // 3600:02d}:{race.start // 60 % 60:02d}:"
            f"{race.start % 60:02d} starters {race.starters}"] + table(rows)


def division_lines(division, limits, with_races):
    counted = [race for race in division.races if race.finishers()]
    for race in counted:
        score_race(race, division.boats)
    for boat in division.boats:
        give_redress(boat, counted)
    discards = sum(limit <= len(counted) for limit in limits)
    lines = ["", f"Division {division.name}: boats {len(division.boats)}, "
             f"races {len(counted)}, discards {discards}"]
    counted_names = {race.name for race in counted}
    if with_races:
        for race in division.races:
            lines += race_lines(race, race.name in counted_names)
    rows = [["Rank", "Sail", "Class", "Helm"] + [race.name for race in division.races]
            + ["Total", "Net"]]
    for standing in rank_division(division, counted, discards):
        boat = standing.boat
        row = [str(standing.rank), boat.sail, boat.class_name, boat.helm]
        for race in division.races:
            if race.name not in counted_names:
                row.append("-")
                continue
            cell = race.results[boat.sail].cell()
            row.append(f"({cell})" if race.name in standing.dropped else cell)
        rows.append(row + [show_points(standing.total), show_points(standing.net)])
    return lines + [""] + table(rows)


def main(argv):
    options = [arg for arg in argv if arg.startswith("-")]
    names = [arg for arg in argv if not arg.startswith("-")]
    if any(option != "--races" for option in options):
        return 2
    texts = []
    try:
        for name in names:
            with open(name, encoding="ascii") as handle:
                texts.append((name, handle.read()))
    except (OSError, UnicodeDecodeError) as error:
        print(error, file=sys.stderr)
        return 2
    if not names:
        texts.append(("-", sys.stdin.read()))
    regatta = Regatta()
    for name, text in texts:
        for number, line in enumerate(text.split("\n"), 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                regatta.statement(words)
            except Fault:
                print(f"error: {name} line {number}")
                return 1
    if regatta.title is None:
        print("error: no regatta")
        return 1
    lines = [regatta.title]
    for division in regatta.divisions.values():
        if division.boats:
            lines += division_lines(division, regatta.discards or [], bool(options))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
