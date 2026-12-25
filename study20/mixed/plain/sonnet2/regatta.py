#!/usr/bin/env python3
"""regatta - score a sailing regatta (see regatta.txt).

All points are kept as integers in tenths of a point.
"""
import re
import sys

USAGE = "usage: python3 regatta.py [--races] [FILE...]"
CODES = ("DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG")


class Fault(Exception):
    """The statement being read breaks a rule."""


def require(condition):
    if not condition:
        raise Fault


def whole(word, low=0, high=None):
    require(re.fullmatch(r"[0-9]+", word))
    value = int(word)
    require(value >= low and (high is None or value <= high))
    return value


def clock(word):
    match = re.fullmatch(r"([0-9]{2}):([0-9]{2}):([0-9]{2})", word)
    require(match)
    hours, minutes, seconds = map(int, match.groups())
    require(hours < 24 and minutes < 60 and seconds < 60)
    return hours * 3600 + minutes * 60 + seconds


class Race:
    def __init__(self, name, division, start):
        self.name, self.division, self.start = name, division, start
        self.finishes = {}   # sail -> (time, laps)
        self.codes = {}      # sail -> code
        self.penalties = {}  # sail -> percent


class Regatta:
    def __init__(self):
        self.title = None
        self.discards = None
        self.classes = {}    # name -> (division, rating)
        self.divisions = {}  # name -> list of sail numbers, in creation order
        self.boats = {}      # sail -> (class name, helm)
        self.races = {}      # name -> Race, in input order
        self.current = None

    def add(self, words):
        keyword, args = words[0], words[1:]
        if keyword == "regatta":
            require(self.title is None and args)
            self.title = " ".join(args)
            return
        require(self.title is not None)
        handler = getattr(self, "st_" + keyword, None)
        require(handler)
        handler(args)

    def st_discards(self, args):
        require(self.discards is None and args)
        numbers = [whole(word, 1) for word in args]
        require(all(a < b for a, b in zip(numbers, numbers[1:])))
        self.discards = numbers

    def st_class(self, args):
        require(len(args) == 3)
        name, division, rating = args
        require(name not in self.classes)
        self.classes[name] = (division, whole(rating, 500, 2000))
        self.divisions.setdefault(division, [])

    def st_boat(self, args):
        require(len(args) >= 3)
        sail, cls = args[0], args[1]
        require(re.fullmatch(r"[A-Za-z0-9-]+", sail))
        require(sail not in self.boats and cls in self.classes)
        self.boats[sail] = (cls, " ".join(args[2:]))
        self.divisions[self.classes[cls][0]].append(sail)

    def st_race(self, args):
        require(len(args) == 3)
        name, division, start = args
        require(name not in self.races and division in self.divisions)
        self.current = self.races[name] = Race(name, division, clock(start))

    def entrant(self, sail):
        """The current race, checked to be one the boat can sail in."""
        race = self.current
        require(race and sail in self.boats)
        require(self.classes[self.boats[sail][0]][0] == race.division)
        return race

    def unrecorded(self, sail):
        race = self.entrant(sail)
        require(sail not in race.finishes and sail not in race.codes)
        return race

    def st_finish(self, args):
        require(len(args) in (2, 3))
        race = self.unrecorded(args[0])
        time = clock(args[1])
        require(time > race.start)
        laps = whole(args[2], 1, 99) if len(args) == 3 else 1
        race.finishes[args[0]] = (time, laps)

    def st_code(self, args):
        require(len(args) == 2)
        race = self.unrecorded(args[0])
        require(args[1] in CODES)
        race.codes[args[0]] = args[1]

    def st_penalty(self, args):
        require(len(args) == 2)
        race = self.entrant(args[0])
        require(args[0] in race.finishes and args[0] not in race.penalties)
        race.penalties[args[0]] = whole(args[1], 1, 100)

    # ----- scoring -----

    def score_race(self, race):
        """Result of a counted race; RDG points are left as None."""
        sails = self.divisions[race.division]
        codes = {s: race.codes.get(s, "DNC") for s in sails
                 if s not in race.finishes}
        starters = len(race.finishes) + sum(c != "DNC" for c in codes.values())
        last = (starters + 1) * 10
        most = max(laps for _, laps in race.finishes.values())
        rows = {}
        for sail, (time, laps) in race.finishes.items():
            elapsed = time - race.start
            divisor = laps * self.classes[self.boats[sail][0]][1]
            corrected = (2 * elapsed * most * 1000 + divisor) // (2 * divisor)
            rows[sail] = {"laps": laps, "elapsed": elapsed,
                          "corrected": corrected}
        times = sorted(row["corrected"] for row in rows.values())
        first, count = {}, {}
        for index, value in enumerate(times):
            first.setdefault(value, index + 1)
            count[value] = count.get(value, 0) + 1
        points, marks = {}, {}
        for sail, row in rows.items():
            value = row["corrected"]
            row["place"] = first[value]
            points[sail] = first[value] * 10 + (count[value] - 1) * 5
            if sail in race.penalties:
                added = (2 * (starters + 1) * race.penalties[sail] + 100) // 200
                points[sail] = min(points[sail] + added * 10, last)
                marks[sail] = "PEN"
        for sail, code in codes.items():
            marks[sail] = code
            if code == "DNC":
                points[sail] = (len(sails) + 1) * 10
            elif code == "RDG":
                points[sail] = None
            else:
                points[sail] = last
        return {"starters": starters, "last": last, "rows": rows,
                "points": points, "marks": marks}

    def score_division(self, division):
        races = [r for r in self.races.values() if r.division == division]
        results = {r.name: self.score_race(r) for r in races if r.finishes}
        for sail in self.divisions[division]:
            others = [res["points"][sail] for res in results.values()
                      if res["marks"].get(sail) != "RDG"]
            for res in results.values():
                if res["marks"].get(sail) == "RDG":
                    if others:
                        total, n = sum(others), len(others)
                        res["points"][sail] = (2 * total + n) // (2 * n)
                    else:
                        res["points"][sail] = res["last"]
        return races, results

    def series(self, division, results, discards):
        """Boats of a division as (rank, sail, dropped, total, net)."""
        boats = []
        counted = list(results.values())
        for sail in self.divisions[division]:
            scores = [res["points"][sail] for res in counted]
            droppable = [i for i, res in enumerate(counted)
                         if res["marks"].get(sail) != "DNE"]
            droppable.sort(key=lambda i: (-scores[i], i))
            dropped = set(droppable[:discards])
            kept = sorted(s for i, s in enumerate(scores) if i not in dropped)
            key = (sum(kept), kept, scores[::-1])
            boats.append((key, sail, dropped, sum(scores), sum(kept)))
        boats.sort(key=lambda b: (b[0], b[1]))
        ranked = []
        for index, (key, sail, dropped, total, net) in enumerate(boats):
            tied = index and key == boats[index - 1][0]
            rank = ranked[-1][0] if tied else index + 1
            ranked.append((rank, sail, dropped, total, net))
        return ranked

    # ----- output -----

    def report(self, with_races):
        lines = [self.title]
        for division, sails in self.divisions.items():
            if not sails:
                continue
            races, results = self.score_division(division)
            discards = sum(n <= len(results) for n in self.discards or [])
            lines += ["", "Division %s: boats %d, races %d, discards %d"
                      % (division, len(sails), len(results), discards)]
            if with_races:
                for race in races:
                    lines.append("")
                    lines += race_report(race, results.get(race.name))
            rows = [["Rank", "Sail", "Class", "Helm"]
                    + [r.name for r in races] + ["Total", "Net"]]
            for rank, sail, dropped, total, net in self.series(
                    division, results, discards):
                cells = []
                index = 0
                for race in races:
                    result = results.get(race.name)
                    if result is None:
                        cells.append("-")
                        continue
                    cell = score_cell(result, sail)
                    cells.append("(%s)" % cell if index in dropped else cell)
                    index += 1
                cls, helm = self.boats[sail]
                rows.append([str(rank), sail, cls, helm] + cells
                            + [tenths(total), tenths(net)])
            lines.append("")
            lines += table(rows)
        return "".join(line + "\n" for line in lines)


def tenths(value):
    return "%d.%d" % divmod(value, 10)


def duration(seconds):
    return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)


def score_cell(result, sail):
    text = tenths(result["points"][sail])
    mark = result["marks"].get(sail)
    return "%s %s" % (text, mark) if mark else text


def race_report(race, result):
    if result is None:
        return ["Race %s not counted" % race.name]
    start = "%02d:%02d:%02d" % (race.start // 3600, race.start // 60 % 60,
                                race.start % 60)
    rows = [["Place", "Sail", "Laps", "Elapsed", "Corrected", "Points"]]
    finishers = result["rows"]
    for sail in sorted(finishers, key=lambda s: (finishers[s]["place"], s)):
        row = finishers[sail]
        rows.append([str(row["place"]), sail, str(row["laps"]),
                     duration(row["elapsed"]), duration(row["corrected"]),
                     score_cell(result, sail)])
    for sail in sorted(result["marks"]):
        if sail not in finishers and result["marks"][sail] != "DNC":
            rows.append(["-", sail, "-", "-", "-", score_cell(result, sail)])
    head = "Race %s start %s starters %d" % (race.name, start,
                                             result["starters"])
    return [head] + table(rows)


def table(rows):
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip(" ")
            for row in rows]


def decode(data):
    return data.decode("utf-8", "surrogateescape")


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    with_races = False
    names = []
    for arg in argv:
        if arg == "--races":
            with_races = True
        elif arg.startswith("-"):
            print(USAGE, file=sys.stderr)
            return 2
        else:
            names.append(arg)
    inputs = []
    try:
        for name in names:
            with open(name, "rb") as handle:
                inputs.append((name, decode(handle.read())))
        if not names:
            inputs.append(("-", decode(sys.stdin.buffer.read())))
    except OSError as error:
        print("regatta: %s" % error, file=sys.stderr)
        return 2

    regatta = Regatta()
    for name, text in inputs:
        for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
            words = [w for w in re.split(r"[ \t]+", line) if w]
            if not words or words[0].startswith("#"):
                continue
            try:
                regatta.add(words)
            except Fault:
                emit("error: %s line %d\n" % (name, number))
                return 1
    if regatta.title is None:
        emit("error: no regatta\n")
        return 1
    emit(regatta.report(with_races))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
