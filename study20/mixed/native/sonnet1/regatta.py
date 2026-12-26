import sys

CODES = ["DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG"]
DIGITS = "0123456789"
SAIL_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-"
BIG = 1000000000


class Fault(Exception):
    pass


class BoatClass:
    def __init__(self, name: str, division: str, rating: int):
        self.name = name
        self.division = division
        self.rating = rating


class Boat:
    def __init__(self, sail: str, cls: BoatClass, helm: str):
        self.sail = sail
        self.cls = cls
        self.helm = helm


class Result:
    def __init__(self, seconds: int, laps: int, code: str):
        self.seconds = seconds
        self.laps = laps
        self.code = code
        self.penalty = 0
        self.corrected = 0
        self.place = 0
        self.points = 0


class Race:
    def __init__(self, name: str, division: str, start: int, start_text: str):
        self.name = name
        self.division = division
        self.start = start
        self.start_text = start_text
        self.results: dict[str, Result] = {}
        self.counted = False
        self.starters = 0


class Regatta:
    def __init__(self):
        self.title = ""
        self.discards: list[int] = []
        self.has_discards = False
        self.classes: dict[str, BoatClass] = {}
        self.divisions: list[str] = []
        self.boats: dict[str, Boat] = {}
        self.races: list[Race] = []
        self.race_names: set[str] = set()
        self.started = False


def require(condition: bool) -> None:
    if not condition:
        raise Fault()


def all_in(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for ch in text:
        if ch not in allowed:
            return False
    return True


def strip_zeros(word: str) -> str:
    require(all_in(word, DIGITS))
    return word.lstrip("0")


def number(word: str, low: int, high: int) -> int:
    digits = strip_zeros(word)
    require(len(digits) <= 9)
    value = 0
    if digits != "":
        value = int(digits)
    require(low <= value <= high)
    return value


def parse_time(word: str) -> int:
    require(len(word) == 8)
    require(word[2] == ":" and word[5] == ":")
    require(all_in(word[0:2] + word[3:5] + word[6:8], DIGITS))
    hours = int(word[0:2])
    minutes = int(word[3:5])
    seconds = int(word[6:8])
    require(hours <= 23 and minutes <= 59 and seconds <= 59)
    return hours * 3600 + minutes * 60 + seconds


def add_discards(regatta: Regatta, words: list[str]) -> None:
    require(not regatta.has_discards and len(words) >= 2)
    previous = ""
    for word in words[1:]:
        digits = strip_zeros(word)
        require(digits != "")
        require(previous == "" or len(digits) > len(previous)
                or (len(digits) == len(previous) and digits > previous))
        previous = digits
        if len(digits) > 9:
            regatta.discards.append(BIG)
        else:
            regatta.discards.append(int(digits))
    regatta.has_discards = True


def add_result(regatta: Regatta, words: list[str]) -> None:
    keyword = words[0]
    if keyword == "finish":
        require(len(words) == 3 or len(words) == 4)
    else:
        require(len(words) == 3)
    require(len(regatta.races) > 0)
    race = regatta.races[-1]
    sail = words[1]
    require(sail in regatta.boats)
    require(regatta.boats[sail].cls.division == race.division)
    if keyword == "finish":
        require(sail not in race.results)
        time = parse_time(words[2])
        require(time > race.start)
        laps = 1
        if len(words) == 4:
            laps = number(words[3], 1, 99)
        race.results[sail] = Result(time - race.start, laps, "")
    elif keyword == "code":
        require(sail not in race.results)
        require(words[2] in CODES)
        race.results[sail] = Result(0, 0, words[2])
    else:
        percent = number(words[2], 1, 100)
        require(sail in race.results)
        result = race.results[sail]
        require(result.code == "" and result.penalty == 0)
        result.penalty = percent


def statement(regatta: Regatta, words: list[str]) -> None:
    keyword = words[0]
    if not regatta.started:
        require(keyword == "regatta" and len(words) >= 2)
        regatta.title = " ".join(words[1:])
        regatta.started = True
    elif keyword == "discards":
        add_discards(regatta, words)
    elif keyword == "class":
        require(len(words) == 4)
        name = words[1]
        require(name not in regatta.classes)
        rating = number(words[3], 500, 2000)
        division = words[2]
        regatta.classes[name] = BoatClass(name, division, rating)
        if division not in regatta.divisions:
            regatta.divisions.append(division)
    elif keyword == "boat":
        require(len(words) >= 4)
        sail = words[1]
        require(all_in(sail, SAIL_CHARS) and sail not in regatta.boats)
        require(words[2] in regatta.classes)
        regatta.boats[sail] = Boat(sail, regatta.classes[words[2]], " ".join(words[3:]))
    elif keyword == "race":
        require(len(words) == 4)
        name = words[1]
        require(name not in regatta.race_names)
        require(words[2] in regatta.divisions)
        start = parse_time(words[3])
        regatta.races.append(Race(name, words[2], start, words[3]))
        regatta.race_names.add(name)
    elif keyword == "finish" or keyword == "code" or keyword == "penalty":
        add_result(regatta, words)
    else:
        raise Fault()


def read_statements(regatta: Regatta, name: str, text: str) -> bool:
    lines = text.split("\n")
    for index in range(len(lines)):
        words = [w for w in lines[index].replace("\t", " ").split(" ") if w != ""]
        if len(words) == 0 or words[0].startswith("#"):
            continue
        try:
            statement(regatta, words)
        except Fault:
            print("error: " + name + " line " + str(index + 1))
            return False
    return True


def score_race(race: Race, boats: list[Boat]) -> None:
    finishers: list[str] = []
    for boat in boats:
        if boat.sail in race.results:
            result = race.results[boat.sail]
            if result.code == "":
                finishers.append(boat.sail)
            if result.code != "DNC":
                race.starters += 1
        else:
            race.results[boat.sail] = Result(0, 0, "DNC")
    race.counted = len(finishers) > 0
    if not race.counted:
        return
    most_laps = max([race.results[s].laps for s in finishers])
    ratings: dict[str, int] = {}
    for boat in boats:
        ratings[boat.sail] = boat.cls.rating
    for sail in finishers:
        result = race.results[sail]
        num = result.seconds * most_laps * 1000
        den = result.laps * ratings[sail]
        result.corrected = (2 * num + den) // (2 * den)
    order = sorted([(race.results[s].corrected, s) for s in finishers])
    last = race.starters + 1
    first = 0
    while first < len(order):
        end = first
        while end < len(order) and order[end][0] == order[first][0]:
            end += 1
        # average of places first+1 .. end, in tenths
        shared = (first + 1 + end) * 5
        for i in range(first, end):
            result = race.results[order[i][1]]
            result.place = first + 1
            result.points = shared
            if result.penalty > 0:
                extra = (last * result.penalty * 2 + 100) // 200
                result.points = min(shared + extra * 10, last * 10)
        first = end
    for boat in boats:
        result = race.results[boat.sail]
        if result.code == "DNC":
            result.points = (len(boats) + 1) * 10
        elif result.code != "":
            result.points = last * 10


def give_redress(races: list[Race], boats: list[Boat]) -> None:
    for boat in boats:
        total = 0
        count = 0
        for race in races:
            if race.counted and race.results[boat.sail].code != "RDG":
                total += race.results[boat.sail].points
                count += 1
        if count == 0:
            continue
        average = (2 * total + count) // (2 * count)
        for race in races:
            if race.counted and race.results[boat.sail].code == "RDG":
                race.results[boat.sail].points = average


class Standing:
    def __init__(self, boat: Boat):
        self.boat = boat
        self.dropped: list[str] = []
        self.total = 0
        self.net = 0
        self.kept: list[int] = []
        self.backwards: list[int] = []
        self.rank = 0


def standing(boat: Boat, races: list[Race], discards: int) -> Standing:
    row = Standing(boat)
    candidates: list[tuple[int, int, str]] = []
    scores: list[int] = []
    for index in range(len(races)):
        race = races[index]
        if race.counted:
            result = race.results[boat.sail]
            scores.append(result.points)
            row.total += result.points
            if result.code != "DNE":
                candidates.append((-result.points, index, race.name))
    candidates.sort()
    for item in candidates[:discards]:
        row.dropped.append(item[2])
    for race in races:
        if race.counted and race.name not in row.dropped:
            points = race.results[boat.sail].points
            row.kept.append(points)
            row.net += points
    row.kept.sort()
    scores.reverse()
    row.backwards = scores
    return row


def tenths(value: int) -> str:
    return str(value // 10) + "." + str(value % 10)


def two(value: int) -> str:
    return str(value).zfill(2)


def duration(seconds: int) -> str:
    return str(seconds // 3600) + ":" + two(seconds // 60 % 60) + ":" + two(seconds % 60)


def score_text(result: Result) -> str:
    text = tenths(result.points)
    if result.code != "":
        text += " " + result.code
    elif result.penalty > 0:
        text += " PEN"
    return text


def print_table(rows: list[list[str]]) -> None:
    widths = [0] * len(rows[0])
    for row in rows:
        for i in range(len(row)):
            widths[i] = max(widths[i], len(row[i]))
    for row in rows:
        cells = [row[i] + " " * (widths[i] - len(row[i])) for i in range(len(row))]
        print("  ".join(cells).rstrip(" "))


def print_race(race: Race) -> None:
    print("")
    if not race.counted:
        print("Race " + race.name + " not counted")
        return
    print("Race " + race.name + " start " + race.start_text + " starters " + str(race.starters))
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    finished: list[tuple[int, str]] = []
    others: list[str] = []
    for sail in race.results:
        result = race.results[sail]
        if result.code == "":
            finished.append((result.place, sail))
        elif result.code != "DNC":
            others.append(sail)
    for pair in sorted(finished):
        result = race.results[pair[1]]
        rows.append([str(result.place), pair[1], str(result.laps), duration(result.seconds),
                     duration(result.corrected), score_text(result)])
    for sail in sorted(others):
        rows.append(["-", sail, "-", "-", "-", score_text(race.results[sail])])
    print_table(rows)


def print_division(regatta: Regatta, division: str, show_races: bool) -> None:
    boats = [b for b in regatta.boats.values() if b.cls.division == division]
    if len(boats) == 0:
        return
    races = [r for r in regatta.races if r.division == division]
    counted = 0
    for race in races:
        score_race(race, boats)
        if race.counted:
            counted += 1
    give_redress(races, boats)
    discards = 0
    for n in regatta.discards:
        if n <= counted:
            discards += 1
    print("")
    print("Division " + division + ": boats " + str(len(boats)) + ", races " + str(counted)
          + ", discards " + str(discards))
    if show_races:
        for race in races:
            print_race(race)
    entries: list[tuple[int, list[int], list[int], str]] = []
    standings: dict[str, Standing] = {}
    for boat in boats:
        row = standing(boat, races, discards)
        standings[boat.sail] = row
        entries.append((row.net, row.kept, row.backwards, boat.sail))
    entries.sort()
    header = ["Rank", "Sail", "Class", "Helm"]
    for race in races:
        header.append(race.name)
    header.append("Total")
    header.append("Net")
    rows = [header]
    rank = 0
    for position in range(len(entries)):
        entry = entries[position]
        if position == 0:
            rank = 1
        else:
            before = entries[position - 1]
            if entry[0] != before[0] or entry[1] != before[1] or entry[2] != before[2]:
                rank = position + 1
        row = standings[entry[3]]
        boat = row.boat
        cells = [str(rank), boat.sail, boat.cls.name, boat.helm]
        for race in races:
            if not race.counted:
                cells.append("-")
            elif race.name in row.dropped:
                cells.append("(" + score_text(race.results[boat.sail]) + ")")
            else:
                cells.append(score_text(race.results[boat.sail]))
        cells.append(tenths(row.total))
        cells.append(tenths(row.net))
        rows.append(cells)
    print("")
    print_table(rows)


def main() -> int:
    show_races = False
    names: list[str] = []
    for arg in sys.argv[1:]:
        if arg == "--races":
            show_races = True
        elif arg.startswith("-"):
            sys.stderr.write("usage: regatta.py [--races] [FILE...]\n")
            return 2
        else:
            names.append(arg)
    texts: list[str] = []
    for name in names:
        try:
            with open(name, encoding="utf-8", errors="replace") as handle:
                texts.append(handle.read())
        except OSError:
            sys.stderr.write("cannot read " + name + "\n")
            return 2
    if len(names) == 0:
        names.append("-")
        texts.append(sys.stdin.read())
    regatta = Regatta()
    for i in range(len(names)):
        if not read_statements(regatta, names[i], texts[i]):
            return 1
    if not regatta.started:
        print("error: no regatta")
        return 1
    print(regatta.title)
    for division in regatta.divisions:
        print_division(regatta, division, show_races)
    return 0


sys.exit(main())
