"""Bird watching log: reads species, sites and visits, then answers reports.

Input has records and reports, processed in order; '#' starts a comment.

    species CODE | NAME | FAMILY [| STATUS]    STATUS: common, scarce or rare
    site KEY | NAME [| HABITAT]
    visit YYYY-MM-DD HH:MM MINUTES SITE        followed by indented sightings:
      CODE COUNT [NOTE]                        COUNT is a number, 12+ or x
                                               (x means seen but not counted)

    report totals                 overall figures
    report life                   first sighting of each species, in order
    report species CODE           every record of one species
    report site KEY               best counts and visit statistics of a site
    report months                 species and birds per month
    report frequency [N]          share of visits on which species were seen
    report compare SITE SITE      species in common and similarity
    report effort                 time in the field and species per hour
    report gaps                   listed species never seen
    report find KEY=VALUE...      search by family, status, site, month, year,
                                  min (smallest count) or note (text)
"""

import calendar
import math
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import groupby
from operator import attrgetter
from textwrap import shorten

STATUSES = ("common", "scarce", "rare")


class LogError(Exception):
    pass


@dataclass(frozen=True, order=True)
class Species:
    name: str
    code: str
    family: str
    status: str


@dataclass(frozen=True)
class Site:
    key: str
    name: str
    habitat: str


@dataclass(frozen=True)
class Sighting:
    species: Species
    count: int | None
    at_least: bool
    note: str

    @property
    def birds(self) -> int:
        """Birds for adding up; an uncounted record stands for one."""
        return 1 if self.count is None else self.count

    @property
    def shown(self) -> str:
        if self.count is None:
            return "x"
        return f"{self.count}{'+' if self.at_least else ''}"


@dataclass
class Visit:
    start: datetime
    length: timedelta
    site: Site
    sightings: list[Sighting] = field(default_factory=list)

    @property
    def day(self) -> date:
        return self.start.date()

    @property
    def end(self) -> datetime:
        return self.start + self.length

    def species(self) -> set[Species]:
        return {sighting.species for sighting in self.sightings}


@dataclass
class Log:
    species: dict[str, Species] = field(default_factory=dict)
    sites: dict[str, Site] = field(default_factory=dict)
    visits: list[Visit] = field(default_factory=list)

    def find_species(self, code: str) -> Species:
        if code.upper() not in self.species:
            raise LogError(f"unknown species '{code}'")
        return self.species[code.upper()]

    def find_site(self, key: str) -> Site:
        if key not in self.sites:
            raise LogError(f"unknown site '{key}'")
        return self.sites[key]

    def ordered(self) -> list[Visit]:
        return sorted(self.visits, key=attrgetter("start"))

    def records(self) -> Iterator[tuple[Visit, Sighting]]:
        for visit in self.ordered():
            for sighting in visit.sightings:
                yield visit, sighting

    def at(self, site: Site) -> list[Visit]:
        return [visit for visit in self.ordered() if visit.site == site]


# --- reports -----------------------------------------------------------------

Report = Callable[..., Iterator[str]]
REPORTS: dict[str, tuple[Report, int, int]] = {}


def report(name: str, least: int = 0, most: int | None = None) -> Callable[[Report], Report]:
    """Register a report taking between least and most arguments."""

    def register(function: Report) -> Report:
        REPORTS[name] = (function, least, least if most is None else most)
        return function

    return register


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 or noun == "species" else f"{count} {noun}s"


def hours(length: timedelta) -> str:
    minutes = int(length.total_seconds()) // 60
    return f"{minutes // 60}h{minutes % 60:02}"


def shannon(birds: Iterable[int]) -> float:
    """Shannon diversity index of a list of abundances."""
    counts = [count for count in birds if count]
    total = sum(counts)
    return -math.fsum(n / total * math.log(n / total) for n in counts) + 0.0


def birds_by_species(visits: Iterable[Visit]) -> Counter[Species]:
    totals: Counter[Species] = Counter()
    for visit in visits:
        for sighting in visit.sightings:
            totals[sighting.species] += sighting.birds
    return totals


@report("totals")
def totals(log: Log) -> Iterator[str]:
    birds = birds_by_species(log.visits)
    yield f"{plural(len(log.visits), 'visit')} to {plural(len({v.site for v in log.visits}), 'site')}"
    yield f"{len(birds)} of {plural(len(log.species), 'species')}, {plural(birds.total(), 'bird')}"
    families = Counter(species.family for species in birds)
    for family, count in sorted(families.items(), key=lambda item: (-item[1], item[0])):
        yield f"  {family}: {count}"


@report("life")
def life_list(log: Log) -> Iterator[str]:
    seen: set[Species] = set()
    for visit, sighting in log.records():
        species = sighting.species
        if species not in seen:
            seen.add(species)
            star = " *" if species.status == "rare" else ""
            yield f"{len(seen):>3}. {species.name:<22} {visit.day} {visit.site.name}{star}"


@report("species", 1)
def one_species(log: Log, code: str) -> Iterator[str]:
    species = log.find_species(code)
    found = [(v, s) for v, s in log.records() if s.species == species]
    yield f"{species.name} ({species.family}, {species.status}): {plural(len(found), 'record')}"
    for visit, sighting in found:
        note = f" {shorten(sighting.note, 40, placeholder='...')}" if sighting.note else ""
        yield f"  {visit.start:%d %b %Y} {visit.site.key:<8} {sighting.shown:>5}{note}"
    counted = [s.count for _, s in found if s.count is not None]
    if counted:
        yield f"  highest {max(counted)}, median {statistics.median(counted):g}"
    if len(found) > 1:
        longest = max(b.day - a.day for (a, _), (b, _) in zip(found, found[1:]))
        yield f"  longest wait between records {plural(longest.days, 'day')}"


@report("site", 1)
def one_site(log: Log, key: str) -> Iterator[str]:
    site = log.find_site(key)
    visits = log.at(site)
    yield f"{site.name} ({site.habitat}): {plural(len(visits), 'visit')}"
    if not visits:
        return
    best: dict[Species, tuple[int, date]] = {}
    for visit in visits:
        for sighting in visit.sightings:
            known = best.get(sighting.species)
            if known is None or sighting.birds > known[0]:
                best[sighting.species] = (sighting.birds, visit.day)
    for species, (birds, day) in sorted(best.items()):
        yield f"  {species.name:<22} {birds:>5}  {day}"
    richness = [len(visit.species()) for visit in visits]
    yield f"  species per visit {statistics.fmean(richness):.1f} (best {max(richness)})"
    yield f"  diversity {shannon(birds_by_species(visits).values()):.3f}"


@report("months")
def months(log: Log) -> Iterator[str]:
    def month(visit: Visit) -> tuple[int, int]:
        return visit.day.year, visit.day.month

    so_far: set[Species] = set()
    for (year, number), group in groupby(log.ordered(), key=month):
        birds = birds_by_species(group)
        new = len(birds.keys() - so_far)
        so_far |= birds.keys()
        label = f"{calendar.month_abbr[number]} {year}"
        yield f"  {label} {len(birds):>3} species ({new} new) {birds.total():>6} birds"


@report("frequency", 0, 1)
def frequency(log: Log, limit: str = "10") -> Iterator[str]:
    if not limit.isdecimal() or int(limit) == 0:
        raise LogError(f"'{limit}' is not a number of species")
    visits_with = Counter(species for visit in log.visits for species in visit.species())
    ranking = sorted(visits_with.items(), key=lambda item: (-item[1], item[0]))
    for species, count in ranking[: int(limit)]:
        share = count / len(log.visits)
        yield f"  {species.name:<22} {share:>4.0%} {'*' * round(share * 20)}"


@report("compare", 2)
def compare(log: Log, first: str, second: str) -> Iterator[str]:
    sites = log.find_site(first), log.find_site(second)
    a, b = (set(birds_by_species(log.at(site))) for site in sites)
    if not a | b:
        raise LogError("neither site has any records")
    for title, group in (
        ("both", a & b),
        (f"only {sites[0].name}", a - b),
        (f"only {sites[1].name}", b - a),
    ):
        names = ", ".join(species.name for species in sorted(group))
        yield f"  {title} ({len(group)}): {names or '-'}"
    yield f"  similarity {len(a & b) / len(a | b):.0%}"


@report("effort")
def effort(log: Log) -> Iterator[str]:
    by_site: defaultdict[Site, list[Visit]] = defaultdict(list)
    for visit in log.ordered():
        by_site[visit.site].append(visit)
    for site, visits in sorted(by_site.items(), key=lambda item: item[0].name):
        spent = sum((visit.length for visit in visits), timedelta())
        rate = len(birds_by_species(visits)) / (spent / timedelta(hours=1))
        yield f"  {site.name:<18} {hours(spent):>6} {rate:>5.1f} species per hour"
    total = sum((visit.length for visit in log.visits), timedelta())
    yield f"  total {hours(total)}"
    if log.visits:
        early = min(log.visits, key=lambda visit: visit.start.time())
        yield f"  earliest start {early.start:%H:%M} on {early.day}"


@report("gaps")
def gaps(log: Log) -> Iterator[str]:
    seen = birds_by_species(log.visits)
    for status in STATUSES:
        missing = sorted(s for s in log.species.values() if s.status == status and s not in seen)
        if missing:
            yield f"  {status}: {', '.join(species.name for species in missing)}"


Test = Callable[[Visit, Sighting], bool]


def search_test(log: Log, key: str, value: str) -> Test:
    """Build the test for one KEY=VALUE term of a search."""
    if key in ("month", "year", "min") and not value.isdecimal():
        raise LogError(f"{key} needs a number, not '{value}'")
    match key:
        case "family":
            return lambda _, sighting: sighting.species.family.lower() == value.lower()
        case "status":
            if value not in STATUSES:
                raise LogError(f"status is one of {', '.join(STATUSES)}")
            return lambda _, sighting: sighting.species.status == value
        case "site":
            site = log.find_site(value)
            return lambda visit, _: visit.site == site
        case "month":
            return lambda visit, _: visit.day.month == int(value)
        case "year":
            return lambda visit, _: visit.day.year == int(value)
        case "min":
            return lambda _, sighting: (sighting.count or 0) >= int(value)
        case "note":
            return lambda _, sighting: value.lower() in sighting.note.lower()
    raise LogError(f"cannot search by '{key}'")


@report("find", 1, 8)
def find(log: Log, *terms: str) -> Iterator[str]:
    tests = []
    for term in terms:
        key, equals, value = term.partition("=")
        if not equals or not value:
            raise LogError(f"expected KEY=VALUE, not '{term}'")
        tests.append(search_test(log, key, value))
    found = [
        (visit, sighting)
        for visit, sighting in log.records()
        if all(test(visit, sighting) for test in tests)
    ]
    for visit, sighting in found:
        yield f"  {visit.day} {visit.site.key:<8} {sighting.shown:>5} {sighting.species.name}"
    yield "  1 match" if len(found) == 1 else f"  {len(found)} matches"


# --- reading -----------------------------------------------------------------


def fields(text: str, least: int, most: int) -> list[str]:
    parts = [part.strip() for part in text.split("|")]
    if not least <= len(parts) <= most or not all(parts):
        raise LogError(f"expected {least} to {most} fields separated by '|'")
    return parts


class Reader:
    """Builds up the log line by line; sightings belong to the open visit."""

    def __init__(self) -> None:
        self.log = Log()
        self.visit: Visit | None = None

    def read(self, line: str) -> None:
        if line[0].isspace():
            self.read_sighting(line.split(maxsplit=2))
            return
        self.visit = None
        keyword, _, rest = line.partition(" ")
        match keyword:
            case "species":
                self.read_species(rest)
            case "site":
                self.read_site(rest)
            case "visit":
                self.read_visit(rest.split())
            case "report":
                self.run_report(rest.split())
            case _:
                raise LogError(f"unknown record '{keyword}'")

    def read_species(self, text: str) -> None:
        code, name, family, *status = fields(text, 3, 4)
        code = code.upper()
        if code in self.log.species:
            raise LogError(f"species {code} is already listed")
        if status and status[0] not in STATUSES:
            raise LogError(f"status is one of {', '.join(STATUSES)}")
        self.log.species[code] = Species(name, code, family, status[0] if status else "common")

    def read_site(self, text: str) -> None:
        key, name, *habitat = fields(text, 2, 3)
        if key in self.log.sites or " " in key:
            raise LogError(f"site key '{key}' is taken or has a space in it")
        self.log.sites[key] = Site(key, name, habitat[0] if habitat else "unknown habitat")

    def read_visit(self, words: list[str]) -> None:
        if len(words) != 4:
            raise LogError("expected 'visit DATE TIME MINUTES SITE'")
        day, time, minutes, key = words
        try:
            start = datetime.strptime(f"{day} {time}", "%Y-%m-%d %H:%M")
        except ValueError:
            raise LogError(f"'{day} {time}' is not a date and time") from None
        if not minutes.isdecimal() or not 1 <= int(minutes) <= 1440:
            raise LogError("a visit lasts 1 to 1440 minutes")
        visit = Visit(start, timedelta(minutes=int(minutes)), self.log.find_site(key))
        for other in self.log.visits:
            if visit.start < other.end and other.start < visit.end:
                raise LogError(f"overlaps the visit of {other.start:%Y-%m-%d %H:%M}")
        self.log.visits.append(visit)
        self.visit = visit

    def read_sighting(self, words: list[str]) -> None:
        if self.visit is None:
            raise LogError("sighting without a valid visit")
        if len(words) < 2:
            raise LogError("expected 'CODE COUNT [NOTE]'")
        species = self.log.find_species(words[0])
        if species in self.visit.species():
            raise LogError(f"{species.name} is already noted for this visit")
        number = words[1].removesuffix("+")
        count = None
        if words[1] != "x":
            if not number.isdecimal() or int(number) == 0:
                raise LogError(f"'{words[1]}' is not a count")
            count = int(number)
        note = words[2] if len(words) == 3 else ""
        self.visit.sightings.append(Sighting(species, count, words[1].endswith("+"), note))

    def run_report(self, words: list[str]) -> None:
        if not words or words[0] not in REPORTS:
            raise LogError(f"reports are {', '.join(REPORTS)}")
        function, least, most = REPORTS[words[0]]
        if not least <= len(words) - 1 <= most:
            raise LogError(f"wrong number of arguments for report {words[0]}")
        lines = list(function(self.log, *words[1:]))
        print(f"== {' '.join(words)}")
        print("\n".join(lines or ["  nothing to report"]))


def main() -> None:
    reader = Reader()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].rstrip()
        if not line:
            continue
        try:
            reader.read(line)
        except LogError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
