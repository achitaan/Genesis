"""Score a sailing regatta (see regatta.txt)."""
import sys

CODES = ["DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"]


class Faulty(Exception):
    """The statement at hand breaks a rule."""


class Boat:
    def __init__(self, sail: str, class_name: str, rating: int, division: str, helm: str) -> None:
        self.sail = sail
        self.class_name = class_name
        self.rating = rating
        self.division = division
        self.helm = helm


class BoatClass:
    def __init__(self, division: str, rating: int) -> None:
        self.division = division
        self.rating = rating


class Entry:
    """What a race says about one boat; code is empty for a finisher."""

    def __init__(self, code: str, elapsed: int, laps: int) -> None:
        self.code = code
        self.elapsed = elapsed
        self.laps = laps
        self.penalty = 0
        self.corrected = 0
        self.place = 0
        self.points = 0  # in tenths


class Race:
    def __init__(self, name: str, division: str, start: int) -> None:
        self.name = name
        self.division = division
        self.start = start
        self.entries: dict[str, Entry] = {}
        self.counted = False
        self.last = 0  # in tenths
        self.starters = 0


class Row:
    """A boat's line in the series."""

    def __init__(self, boat: Boat) -> None:
        self.boat = boat
        self.dropped: list[bool] = []
        self.total = 0
        self.net = 0
        self.key: list[int] = []


def words_of(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def is_digits(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if ch < "0" or ch > "9":
            return False
    return True


def whole(word: str, low: int, high: int) -> int:
    if not is_digits(word):
        raise Faulty()
    short = word.lstrip("0")
    if len(short) > 9:
        raise Faulty()
    value = 0 if short == "" else int(short)
    if value < low or value > high:
        raise Faulty()
    return value


def time_of(word: str) -> int:
    if len(word) != 8 or word[2] != ":" or word[5] != ":":
        raise Faulty()
    hours = whole(word[0:2], 0, 23)
    minutes = whole(word[3:5], 0, 59)
    seconds = whole(word[6:8], 0, 59)
    return hours * 3600 + minutes * 60 + seconds


def is_sail(word: str) -> bool:
    for ch in word:
        if not ("a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9" or ch == "-"):
            return False
    return True


class Regatta:
    def __init__(self) -> None:
        self.started = False
        self.title = ""
        self.discards: list[str] = []
        self.divisions: list[str] = []
        self.classes: dict[str, BoatClass] = {}
        self.boats: dict[str, Boat] = {}
        self.races: list[Race] = []
        self.race_names: set[str] = set()

    def statement(self, words: list[str]) -> None:
        kind = words[0]
        count = len(words)
        if not self.started:
            if kind != "regatta" or count < 2:
                raise Faulty()
            self.title = " ".join(words[1:])
            self.started = True
        elif kind == "discards":
            self.add_discards(words)
        elif kind == "class" and count == 4:
            self.add_class(words[1], words[2], whole(words[3], 500, 2000))
        elif kind == "boat" and count >= 4:
            self.add_boat(words[1], words[2], " ".join(words[3:]))
        elif kind == "race" and count == 4:
            self.add_race(words[1], words[2], time_of(words[3]))
        elif kind == "finish" and (count == 3 or count == 4):
            laps = 1
            if count == 4:
                laps = whole(words[3], 1, 99)
            self.add_finish(words[1], time_of(words[2]), laps)
        elif kind == "code" and count == 3:
            if words[2] not in CODES:
                raise Faulty()
            self.add_entry(words[1], Entry(words[2], 0, 0))
        elif kind == "penalty" and count == 3:
            self.add_penalty(words[1], whole(words[2], 1, 100))
        else:
            raise Faulty()

    def add_discards(self, words: list[str]) -> None:
        if len(words) < 2 or len(self.discards) > 0:
            raise Faulty()
        # The numbers may be of any size, so they stay text without leading zeros.
        numbers: list[str] = []
        before = ""
        for word in words[1:]:
            if not is_digits(word):
                raise Faulty()
            number = word.lstrip("0")
            if len(number) < len(before) or (len(number) == len(before) and number <= before):
                raise Faulty()
            numbers.append(number)
            before = number
        self.discards = numbers

    def add_class(self, name: str, division: str, rating: int) -> None:
        if name in self.classes:
            raise Faulty()
        self.classes[name] = BoatClass(division, rating)
        if division not in self.divisions:
            self.divisions.append(division)

    def add_boat(self, sail: str, class_name: str, helm: str) -> None:
        if not is_sail(sail) or sail in self.boats or class_name not in self.classes:
            raise Faulty()
        found = self.classes[class_name]
        self.boats[sail] = Boat(sail, class_name, found.rating, found.division, helm)

    def add_race(self, name: str, division: str, start: int) -> None:
        if name in self.race_names or division not in self.divisions:
            raise Faulty()
        self.race_names.add(name)
        self.races.append(Race(name, division, start))

    def race_with(self, sail: str) -> Race:
        """The present race, in which the boat must be able to sail."""
        if len(self.races) == 0 or sail not in self.boats:
            raise Faulty()
        race = self.races[len(self.races) - 1]
        if self.boats[sail].division != race.division:
            raise Faulty()
        return race

    def add_entry(self, sail: str, entry: Entry) -> None:
        race = self.race_with(sail)
        if sail in race.entries:
            raise Faulty()
        race.entries[sail] = entry

    def add_finish(self, sail: str, time: int, laps: int) -> None:
        race = self.race_with(sail)
        if time <= race.start:
            raise Faulty()
        self.add_entry(sail, Entry("", time - race.start, laps))

    def add_penalty(self, sail: str, percent: int) -> None:
        race = self.race_with(sail)
        if sail not in race.entries:
            raise Faulty()
        entry = race.entries[sail]
        if entry.code != "" or entry.penalty != 0:
            raise Faulty()
        entry.penalty = percent


def score_race(race: Race, boats: list[Boat]) -> None:
    """Fill in everything but the points for RDG."""
    most = 0
    starters = 0
    for boat in boats:
        if boat.sail not in race.entries:
            race.entries[boat.sail] = Entry("DNC", 0, 0)
        entry = race.entries[boat.sail]
        if entry.code != "DNC":
            starters += 1
        if entry.code == "":
            most = max(most, entry.laps)
    if most == 0:
        return
    race.counted = True
    race.starters = starters
    race.last = (starters + 1) * 10

    times: list[int] = []
    for boat in boats:
        entry = race.entries[boat.sail]
        if entry.code == "":
            below = entry.laps * boat.rating
            entry.corrected = (2 * entry.elapsed * most * 1000 + below) // (2 * below)
            times.append(entry.corrected)
    times.sort()
    first: dict[int, int] = {}
    shared: dict[int, int] = {}
    for index, time in enumerate(times):
        if time not in first:
            first[time] = index + 1
            shared[time] = 0
        shared[time] += 1

    for boat in boats:
        entry = race.entries[boat.sail]
        if entry.code == "":
            entry.place = first[entry.corrected]
            entry.points = entry.place * 10 + (shared[entry.corrected] - 1) * 5
            if entry.penalty > 0:
                added = (2 * (starters + 1) * entry.penalty + 100) // 200
                entry.points = min(entry.points + added * 10, race.last)
        elif entry.code == "DNC":
            entry.points = (len(boats) + 1) * 10
        else:
            entry.points = race.last


def give_redress(sail: str, counted: list[Race]) -> None:
    total = 0
    number = 0
    for race in counted:
        entry = race.entries[sail]
        if entry.code != "RDG":
            total += entry.points
            number += 1
    if number == 0:
        return  # the LAST score stays
    average = (2 * total + number) // (2 * number)
    for race in counted:
        entry = race.entries[sail]
        if entry.code == "RDG":
            entry.points = average


def series_row(boat: Boat, counted: list[Race], discards: int) -> Row:
    row = Row(boat)
    scores: list[int] = []
    for race in counted:
        scores.append(race.entries[boat.sail].points)
        row.dropped.append(False)
    for _ in range(discards):
        worst = -1
        for index, race in enumerate(counted):
            if row.dropped[index] or race.entries[boat.sail].code == "DNE":
                continue
            if worst < 0 or scores[index] > scores[worst]:
                worst = index
        if worst >= 0:
            row.dropped[worst] = True
    kept: list[int] = []
    for index, score in enumerate(scores):
        row.total += score
        if not row.dropped[index]:
            row.net += score
            kept.append(score)
    kept.sort()
    # Kept lists of different length with the same sum differ before the shorter one ends.
    row.key.append(row.net)
    for score in kept:
        row.key.append(score)
    for index in range(len(scores) - 1, -1, -1):
        row.key.append(scores[index])
    return row


def points_text(tenths: int) -> str:
    return str(tenths // 10) + "." + str(tenths % 10)


def cell_text(entry: Entry) -> str:
    text = points_text(entry.points)
    if entry.code != "":
        text += " " + entry.code
    elif entry.penalty > 0:
        text += " PEN"
    return text


def two(number: int) -> str:
    return str(number).rjust(2, "0")


def clock(seconds: int) -> str:
    return str(seconds // 3600) + ":" + two(seconds // 60 % 60) + ":" + two(seconds % 60)


def add_table(out: list[str], rows: list[list[str]]) -> None:
    widths = [0 for _ in rows[0]]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    for row in rows:
        cells: list[str] = []
        for index, cell in enumerate(row):
            cells.append(cell.ljust(widths[index]))
        out.append("  ".join(cells).rstrip(" "))


def print_race(out: list[str], race: Race, boats: list[Boat]) -> None:
    """boats are in the order of their sail numbers."""
    out.append("")
    if not race.counted:
        out.append("Race " + race.name + " not counted")
        return
    start = clock(race.start).rjust(8, "0")
    out.append("Race " + race.name + " start " + start + " starters " + str(race.starters))
    finishers = [b for b in boats if race.entries[b.sail].code == ""]
    finishers.sort(key=lambda b: race.entries[b.sail].place)
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    for boat in finishers:
        entry = race.entries[boat.sail]
        rows.append([str(entry.place), boat.sail, str(entry.laps), clock(entry.elapsed),
                     clock(entry.corrected), cell_text(entry)])
    for boat in boats:
        entry = race.entries[boat.sail]
        if entry.code != "" and entry.code != "DNC":
            rows.append(["-", boat.sail, "-", "-", "-", cell_text(entry)])
    add_table(out, rows)


def print_series(out: list[str], rows: list[Row], races: list[Race]) -> None:
    heading = ["Rank", "Sail", "Class", "Helm"]
    for race in races:
        heading.append(race.name)
    heading.append("Total")
    heading.append("Net")
    table = [heading]
    rank = 0
    for number, row in enumerate(rows):
        if number == 0 or row.key != rows[number - 1].key:
            rank = number + 1
        boat = row.boat
        line = [str(rank), boat.sail, boat.class_name, boat.helm]
        position = 0
        for race in races:
            if not race.counted:
                line.append("-")
                continue
            text = cell_text(race.entries[boat.sail])
            if row.dropped[position]:
                text = "(" + text + ")"
            line.append(text)
            position += 1
        line.append(points_text(row.total))
        line.append(points_text(row.net))
        table.append(line)
    out.append("")
    add_table(out, table)


def print_division(out: list[str], regatta: Regatta, division: str, with_races: bool) -> None:
    boats = [b for b in regatta.boats.values() if b.division == division]
    if len(boats) == 0:
        return
    boats.sort(key=lambda b: b.sail)
    races = [r for r in regatta.races if r.division == division]
    for race in races:
        score_race(race, boats)
    counted = [r for r in races if r.counted]
    for boat in boats:
        give_redress(boat.sail, counted)

    limit = str(len(counted))
    discards = 0
    for number in regatta.discards:
        if len(number) < len(limit) or (len(number) == len(limit) and number <= limit):
            discards += 1
    rows = [series_row(b, counted, discards) for b in boats]
    rows.sort(key=lambda r: r.key)

    out.append("")
    out.append("Division " + division + ": boats " + str(len(boats)) + ", races "
               + str(len(counted)) + ", discards " + str(discards))
    if with_races:
        for race in races:
            print_race(out, race, boats)
    print_series(out, rows, races)


def main() -> int:
    with_races = False
    names: list[str] = []
    for arg in sys.argv[1:]:
        if arg == "--races":
            with_races = True
        elif arg.startswith("-"):
            sys.stderr.write("usage: regatta.py [--races] [FILE...]\n")
            return 2
        else:
            names.append(arg)
    texts: list[str] = []
    try:
        for name in names:
            with open(name, encoding="utf-8") as handle:
                texts.append(handle.read())
        if len(names) == 0:
            names.append("-")
            texts.append(sys.stdin.read())
    except (OSError, ValueError):
        sys.stderr.write("cannot read the input\n")
        return 2

    regatta = Regatta()
    for index, text in enumerate(texts):
        for number, line in enumerate(text.split("\n")):
            words = words_of(line)
            if len(words) == 0 or words[0].startswith("#"):
                continue
            try:
                regatta.statement(words)
            except Faulty:
                print("error: " + names[index] + " line " + str(number + 1))
                return 1
    if not regatta.started:
        print("error: no regatta")
        return 1

    out = [regatta.title]
    for division in regatta.divisions:
        print_division(out, regatta, division, with_races)
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
