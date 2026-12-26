"""Score a sailing regatta: handicap races for several divisions.

All points are kept as whole numbers of tenths.
"""
import sys

CODES = ["DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"]
SAIL_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-"


class Faulty(Exception):
    """A statement breaks a rule."""


class BoatClass:
    def __init__(self, name: str, division: str, rating: int) -> None:
        self.name = name
        self.division = division
        self.rating = rating


class Boat:
    def __init__(self, sail: str, boat_class: BoatClass, helm: str) -> None:
        self.sail = sail
        self.boat_class = boat_class
        self.helm = helm


class Entry:
    """What a race says about one boat."""

    def __init__(self, sail: str, code: str, finish: int, laps: int) -> None:
        self.sail = sail
        self.code = code  # empty for a finisher
        self.finish = finish
        self.laps = laps
        self.penalty = 0
        self.elapsed = 0
        self.corrected = 0
        self.place = 0
        self.points = 0


class Race:
    def __init__(self, name: str, division: str, start: int) -> None:
        self.name = name
        self.division = division
        self.start = start
        self.entries: dict[str, Entry] = {}
        self.counted = False
        self.starters = 0


class Standing:
    """The series result of one boat."""

    def __init__(self, boat: Boat) -> None:
        self.boat = boat
        self.scores: list[int] = []  # one per counted race
        self.codes: list[str] = []
        self.dropped: list[bool] = []
        self.total = 0
        self.net = 0
        self.kept: list[int] = []
        self.backwards: list[int] = []
        self.rank = 0


class Regatta:
    def __init__(self) -> None:
        self.started = False
        self.title = ""
        self.discards: list[int] = []
        self.classes: dict[str, BoatClass] = {}
        self.divisions: list[str] = []
        self.boats: dict[str, Boat] = {}
        self.races: list[Race] = []


def split_words(line: str) -> list[str]:
    return [word for word in line.replace("\t", " ").split(" ") if word != ""]


def is_digits(text: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char < "0" or char > "9":
            return False
    return True


def parse_number(text: str) -> int:
    if not is_digits(text):
        raise Faulty()
    return int(text)


def parse_limited(text: str, low: int, high: int) -> int:
    value = parse_number(text)
    if value < low or value > high:
        raise Faulty()
    return value


def parse_time(text: str) -> int:
    if len(text) != 8 or text[2] != ":" or text[5] != ":":
        raise Faulty()
    hours = parse_limited(text[0:2], 0, 23)
    minutes = parse_limited(text[3:5], 0, 59)
    seconds = parse_limited(text[6:8], 0, 59)
    return hours * 3600 + minutes * 60 + seconds


def require(condition: bool) -> None:
    if not condition:
        raise Faulty()


# ---------------------------------------------------------------- statements

def read_discards(regatta: Regatta, words: list[str]) -> None:
    require(len(words) >= 2 and len(regatta.discards) == 0)
    before = 0
    numbers: list[int] = []
    for word in words[1:]:
        number = parse_number(word)
        require(number > before)
        numbers.append(number)
        before = number
    regatta.discards = numbers


def read_class(regatta: Regatta, words: list[str]) -> None:
    require(len(words) == 4 and words[1] not in regatta.classes)
    rating = parse_limited(words[3], 500, 2000)
    regatta.classes[words[1]] = BoatClass(words[1], words[2], rating)
    if words[2] not in regatta.divisions:
        regatta.divisions.append(words[2])


def read_boat(regatta: Regatta, words: list[str]) -> None:
    require(len(words) >= 4)
    sail = words[1]
    for char in sail:
        require(char in SAIL_CHARS)
    require(sail not in regatta.boats and words[2] in regatta.classes)
    regatta.boats[sail] = Boat(sail, regatta.classes[words[2]], " ".join(words[3:]))


def read_race(regatta: Regatta, words: list[str]) -> None:
    require(len(words) == 4 and words[2] in regatta.divisions)
    for race in regatta.races:
        require(race.name != words[1])
    regatta.races.append(Race(words[1], words[2], parse_time(words[3])))


def current_race(regatta: Regatta, sail: str) -> Race:
    """The last race, in which the boat must be able to sail."""
    require(len(regatta.races) > 0 and sail in regatta.boats)
    race = regatta.races[-1]
    require(regatta.boats[sail].boat_class.division == race.division)
    return race


def read_finish(regatta: Regatta, words: list[str]) -> None:
    require(len(words) == 3 or len(words) == 4)
    race = current_race(regatta, words[1])
    require(words[1] not in race.entries)
    time = parse_time(words[2])
    require(time > race.start)
    laps = 1
    if len(words) == 4:
        laps = parse_limited(words[3], 1, 99)
    race.entries[words[1]] = Entry(words[1], "", time, laps)


def read_code(regatta: Regatta, words: list[str]) -> None:
    require(len(words) == 3)
    race = current_race(regatta, words[1])
    require(words[1] not in race.entries and words[2] in CODES)
    race.entries[words[1]] = Entry(words[1], words[2], 0, 0)


def read_penalty(regatta: Regatta, words: list[str]) -> None:
    require(len(words) == 3)
    race = current_race(regatta, words[1])
    require(words[1] in race.entries)
    entry = race.entries[words[1]]
    require(entry.code == "" and entry.penalty == 0)
    entry.penalty = parse_limited(words[2], 1, 100)


def read_statement(regatta: Regatta, words: list[str]) -> None:
    keyword = words[0]
    if not regatta.started:
        require(keyword == "regatta" and len(words) >= 2)
        regatta.started = True
        regatta.title = " ".join(words[1:])
    elif keyword == "discards":
        read_discards(regatta, words)
    elif keyword == "class":
        read_class(regatta, words)
    elif keyword == "boat":
        read_boat(regatta, words)
    elif keyword == "race":
        read_race(regatta, words)
    elif keyword == "finish":
        read_finish(regatta, words)
    elif keyword == "code":
        read_code(regatta, words)
    elif keyword == "penalty":
        read_penalty(regatta, words)
    else:
        raise Faulty()


# ------------------------------------------------------------------- scoring

def score_race(race: Race, boats: list[Boat]) -> None:
    """Set the points of all entries except those with RDG; add the DNC boats."""
    most_laps = 0
    for entry in race.entries.values():
        if entry.code == "":
            race.counted = True
            most_laps = max(most_laps, entry.laps)
        if entry.code != "DNC":
            race.starters += 1
    if not race.counted:
        return
    times: list[int] = []
    for boat in boats:
        if boat.sail not in race.entries:
            race.entries[boat.sail] = Entry(boat.sail, "DNC", 0, 0)
        entry = race.entries[boat.sail]
        if entry.code == "":
            entry.elapsed = entry.finish - race.start
            above = entry.elapsed * most_laps * 1000
            below = entry.laps * boat.boat_class.rating
            entry.corrected = (2 * above + below) // (2 * below)
            times.append(entry.corrected)
    last = race.starters + 1
    for entry in race.entries.values():
        if entry.code == "":
            shorter = 0
            equal = 0
            for time in times:
                if time < entry.corrected:
                    shorter += 1
                elif time == entry.corrected:
                    equal += 1
            entry.place = shorter + 1
            entry.points = entry.place * 10 + (equal - 1) * 5
            if entry.penalty > 0:
                added = (last * entry.penalty + 50) // 100
                entry.points = min(entry.points + added * 10, last * 10)
        elif entry.code == "DNC":
            entry.points = (len(boats) + 1) * 10
        else:
            entry.points = last * 10


def score_redress(races: list[Race], sail: str) -> None:
    """Give a boat its average points in the counted races with RDG."""
    points = 0
    count = 0
    for race in races:
        if race.entries[sail].code != "RDG":
            points += race.entries[sail].points
            count += 1
    if count == 0:
        return  # the LAST score stays
    for race in races:
        if race.entries[sail].code == "RDG":
            race.entries[sail].points = (2 * points + count) // (2 * count)


def make_standing(boat: Boat, races: list[Race], discards: int) -> Standing:
    standing = Standing(boat)
    for race in races:
        entry = race.entries[boat.sail]
        standing.scores.append(entry.points)
        standing.codes.append(entry.code)
        standing.dropped.append(False)
    for _ in range(discards):
        worst = -1
        for i in range(len(standing.scores)):
            if standing.dropped[i] or standing.codes[i] == "DNE":
                continue
            if worst < 0 or standing.scores[i] > standing.scores[worst]:
                worst = i
        if worst >= 0:
            standing.dropped[worst] = True
    for i in range(len(standing.scores)):
        score = standing.scores[i]
        standing.total += score
        if not standing.dropped[i]:
            standing.net += score
            standing.kept.append(score)
        standing.backwards.append(score)
    standing.kept.sort()
    standing.backwards.reverse()
    return standing


def compare_lists(first: list[int], second: list[int]) -> int:
    for i in range(min(len(first), len(second))):
        if first[i] != second[i]:
            return -1 if first[i] < second[i] else 1
    return 0


def compare(first: Standing, second: Standing) -> int:
    """Negative if the first boat is better, 0 if they share a rank."""
    if first.net != second.net:
        return -1 if first.net < second.net else 1
    result = compare_lists(first.kept, second.kept)
    if result == 0:
        result = compare_lists(first.backwards, second.backwards)
    return result


def rank_boats(standings: list[Standing]) -> list[Standing]:
    for standing in standings:
        standing.rank = 1
        for other in standings:
            if compare(other, standing) < 0:
                standing.rank += 1
    return sorted(standings, key=lambda s: (s.rank, s.boat.sail))


# -------------------------------------------------------------------- output

def format_points(points: int) -> str:
    return str(points // 10) + "." + str(points % 10)


def format_score(entry: Entry) -> str:
    text = format_points(entry.points)
    if entry.code != "":
        return text + " " + entry.code
    if entry.penalty > 0:
        return text + " PEN"
    return text


def format_time(seconds: int) -> str:
    return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def table_lines(rows: list[list[str]]) -> list[str]:
    widths = [0] * len(rows[0])
    for row in rows:
        for i in range(len(row)):
            widths[i] = max(widths[i], len(row[i]))
    lines: list[str] = []
    for row in rows:
        cells = [row[i].ljust(widths[i]) for i in range(len(row))]
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def race_lines(race: Race) -> list[str]:
    if not race.counted:
        return ["", "Race " + race.name + " not counted"]
    start = format_time(race.start)
    if len(start) < 8:
        start = "0" + start
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    finishers = [e for e in race.entries.values() if e.code == ""]
    finishers.sort(key=lambda e: (e.place, e.sail))
    for entry in finishers:
        rows.append([str(entry.place), entry.sail, str(entry.laps), format_time(entry.elapsed),
                     format_time(entry.corrected), format_score(entry)])
    others = [e for e in race.entries.values() if e.code != "" and e.code != "DNC"]
    others.sort(key=lambda e: e.sail)
    for entry in others:
        rows.append(["-", entry.sail, "-", "-", "-", format_score(entry)])
    heading = f"Race {race.name} start {start} starters {race.starters}"
    return ["", heading] + table_lines(rows)


def series_lines(races: list[Race], standings: list[Standing]) -> list[str]:
    heading = ["Rank", "Sail", "Class", "Helm"]
    for race in races:
        heading.append(race.name)
    heading.append("Total")
    heading.append("Net")
    rows = [heading]
    for standing in standings:
        boat = standing.boat
        row = [str(standing.rank), boat.sail, boat.boat_class.name, boat.helm]
        column = 0
        for race in races:
            if not race.counted:
                row.append("-")
                continue
            text = format_score(race.entries[boat.sail])
            if standing.dropped[column]:
                text = "(" + text + ")"
            row.append(text)
            column += 1
        row.append(format_points(standing.total))
        row.append(format_points(standing.net))
        rows.append(row)
    return [""] + table_lines(rows)


def division_lines(regatta: Regatta, division: str, show_races: bool) -> list[str]:
    boats = [b for b in regatta.boats.values() if b.boat_class.division == division]
    if len(boats) == 0:
        return []
    races = [r for r in regatta.races if r.division == division]
    for race in races:
        score_race(race, boats)
    counted = [r for r in races if r.counted]
    discards = 0
    for number in regatta.discards:
        if number <= len(counted):
            discards += 1
    standings: list[Standing] = []
    for boat in boats:
        score_redress(counted, boat.sail)
        standings.append(make_standing(boat, counted, discards))
    lines = ["", f"Division {division}: boats {len(boats)}, races {len(counted)}, "
             f"discards {discards}"]
    if show_races:
        for race in races:
            lines += race_lines(race)
    return lines + series_lines(races, rank_boats(standings))


# ------------------------------------------------------------------- program

def main() -> int:
    show_races = False
    names: list[str] = []
    for arg in sys.argv[1:]:
        if arg == "--races":
            show_races = True
        elif arg.startswith("-"):
            print("usage: regatta.py [--races] [FILE...]", file=sys.stderr)
            return 2
        else:
            names.append(arg)
    texts: list[str] = []
    if len(names) == 0:
        names.append("-")
        texts.append(sys.stdin.read())
    else:
        for name in names:
            try:
                with open(name, encoding="utf-8") as file:
                    texts.append(file.read())
            except (OSError, ValueError):
                print("cannot read " + name, file=sys.stderr)
                return 2
    regatta = Regatta()
    for i in range(len(names)):
        number = 0
        for line in texts[i].split("\n"):
            number += 1
            words = split_words(line)
            if len(words) == 0 or words[0].startswith("#"):
                continue
            try:
                read_statement(regatta, words)
            except Faulty:
                print(f"error: {names[i]} line {number}")
                return 1
    if not regatta.started:
        print("error: no regatta")
        return 1
    lines = [regatta.title]
    for division in regatta.divisions:
        lines += division_lines(regatta, division, show_races)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
