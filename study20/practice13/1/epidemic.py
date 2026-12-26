"""Simulate an outbreak in a small town, person by person.

Input lines:

    seed N                              random seed
    disease risk=P latent=D sick=D deadly=P
    place NAME KIND [contact=X]         KIND is home, school, work or shop
    person NAME AGE HOME [PLACE ...]    where somebody spends the day
    people PREFIX COUNT AGE HOME [PLACE ...]
    infect NAME
    on DAY close PLACE | open PLACE | vaccinate NAME | isolate on|off
    run DAYS

Everybody meets the others at each of their places once a day.  The chance
of catching the disease grows with the number of contagious people there.
"""

import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from enum import Enum

MAX_DAYS = 365
MAX_GROUP = 500
VACCINE_PROTECTION = 0.8
ELDERLY_AGE = 65
ELDERLY_FACTOR = 4.0
CHART_WIDTH = 40

DEFAULT_CONTACT = {"home": 1.0, "school": 0.6, "work": 0.4, "shop": 0.2}


class ScenarioError(Exception):
    """An input line that makes no sense."""


class Health(Enum):
    SUSCEPTIBLE = "susceptible"
    LATENT = "latent"
    SICK = "sick"
    RECOVERED = "recovered"
    DEAD = "dead"


@dataclass(frozen=True)
class Disease:
    risk: float = 0.1
    latent: int = 2
    sick: int = 5
    deadly: float = 0.01


@dataclass
class Place:
    name: str
    kind: str
    contact: float
    is_open: bool = True
    infections: int = 0


@dataclass
class Person:
    name: str
    age: int
    home: Place
    daytime: list[Place]
    health: Health = Health.SUSCEPTIBLE
    days_left: int = 0
    vaccinated: bool = False
    infected_by: str | None = None

    @property
    def susceptibility(self) -> float:
        return 1 - VACCINE_PROTECTION if self.vaccinated else 1.0


@dataclass(frozen=True)
class DayRecord:
    day: int
    new_cases: int
    counts: Counter[Health]


@dataclass
class Town:
    disease: Disease = Disease()
    places: dict[str, Place] = field(default_factory=dict)
    people: dict[str, Person] = field(default_factory=dict)
    schedule: dict[int, list[list[str]]] = field(
        default_factory=lambda: defaultdict(list)
    )
    isolating: bool = False
    day: int = 0
    rng: random.Random = field(default_factory=lambda: random.Random(1))
    history: list[DayRecord] = field(default_factory=list)

    def place(self, name: str) -> Place:
        if name not in self.places:
            raise ScenarioError(f"unknown place '{name}'")
        return self.places[name]

    def person(self, name: str) -> Person:
        if name not in self.people:
            raise ScenarioError(f"unknown person '{name}'")
        return self.people[name]

    def add_person(self, name: str, age: int, place_names: list[str]) -> None:
        if name in self.people:
            raise ScenarioError(f"{name} already lives here")
        home, *daytime = map(self.place, place_names)
        if home.kind != "home":
            raise ScenarioError(f"{home.name} is not a home")
        self.people[name] = Person(name, age, home, daytime)

    def infect(self, person: Person, source: str) -> None:
        person.health = Health.LATENT
        person.days_left = self.disease.latent
        person.infected_by = source

    # --- One day -----------------------------------------------------------

    def visited_places(self, person: Person) -> list[Place]:
        if person.health is Health.DEAD:
            return []
        stays_home = self.isolating and person.health is Health.SICK
        if stays_home:
            return [person.home]
        return [person.home] + [p for p in person.daytime if p.is_open]

    def spread(self) -> int:
        """Let everybody meet; return the number of new infections."""
        visitors: dict[str, list[Person]] = defaultdict(list)
        for person in self.people.values():
            for place in self.visited_places(person):
                visitors[place.name].append(person)

        new_cases = 0
        for place_name, present in visitors.items():
            place = self.places[place_name]
            contagious = [p for p in present if p.health is Health.SICK]
            if not contagious:
                continue
            escape = (1 - self.disease.risk * place.contact) ** len(contagious)
            for person in present:
                if person.health is not Health.SUSCEPTIBLE:
                    continue
                chance = (1 - escape) * person.susceptibility
                if self.rng.random() < chance:
                    source = self.rng.choice(contagious)
                    self.infect(person, source.name)
                    place.infections += 1
                    new_cases += 1
        return new_cases

    def progress(self) -> None:
        """Advance the illness of everybody who was infected before today."""
        for person in self.people.values():
            if person.health not in (Health.LATENT, Health.SICK):
                continue
            person.days_left -= 1
            if person.days_left > 0:
                continue
            if person.health is Health.LATENT:
                person.health = Health.SICK
                person.days_left = self.disease.sick
            else:
                person.health = self.outcome(person)

    def outcome(self, person: Person) -> Health:
        danger = self.disease.deadly
        if person.age >= ELDERLY_AGE:
            danger = min(1.0, danger * ELDERLY_FACTOR)
        dies = self.rng.random() < danger
        return Health.DEAD if dies else Health.RECOVERED

    def run_day(self) -> None:
        self.day += 1
        for action in self.schedule.pop(self.day, []):
            print(f"day {self.day}: {self.perform(action)}")
        self.progress()
        new_cases = self.spread()
        counts = Counter(person.health for person in self.people.values())
        self.history.append(DayRecord(self.day, new_cases, counts))

    def perform(self, action: list[str]) -> str:
        """Carry out a scheduled measure and describe it."""
        match action:
            case ["close", name]:
                self.place(name).is_open = False
                return f"{name} closes"
            case ["open", name]:
                self.place(name).is_open = True
                return f"{name} opens"
            case ["vaccinate", name]:
                self.person(name).vaccinated = True
                return f"{name} is vaccinated"
            case ["isolate", "on" | "off" as switch]:
                self.isolating = switch == "on"
                verb = "stay home" if self.isolating else "may go out"
                return f"sick people {verb}"
        raise ScenarioError(f"unknown measure '{' '.join(action)}'")


# --- Reading the scenario --------------------------------------------------


def parse_int(text: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        raise ScenarioError(f"'{text}' is not a number from {low} to {high}")
    return int(text)


def parse_probability(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ScenarioError(f"'{text}' is not a probability") from None
    if not 0 <= value <= 1:
        raise ScenarioError(f"'{text}' is not between 0 and 1")
    return value


def parse_options(words: list[str], allowed: set[str]) -> dict[str, str]:
    options = {}
    for word in words:
        key, equals, value = word.partition("=")
        if not equals or key not in allowed:
            raise ScenarioError(f"unexpected '{word}'")
        options[key] = value
    return options


def parse_disease(words: list[str]) -> Disease:
    parsers = {
        "risk": parse_probability,
        "deadly": parse_probability,
        "latent": lambda text: parse_int(text, 1, 60),
        "sick": lambda text: parse_int(text, 1, 60),
    }
    options = parse_options(words, set(parsers))
    return Disease(**{key: parsers[key](v) for key, v in options.items()})


def add_place(town: Town, name: str, kind: str, words: list[str]) -> None:
    if name in town.places:
        raise ScenarioError(f"place {name} already exists")
    if kind not in DEFAULT_CONTACT:
        raise ScenarioError(f"unknown kind of place '{kind}'")
    options = parse_options(words, {"contact"})
    contact = DEFAULT_CONTACT[kind]
    if "contact" in options:
        contact = parse_probability(options["contact"])
    town.places[name] = Place(name, kind, contact)


def schedule_action(town: Town, day_text: str, action: list[str]) -> None:
    day = parse_int(day_text, 1, MAX_DAYS)
    if day <= town.day:
        raise ScenarioError(f"day {day} has already passed")
    match action:
        case ["close" | "open", name]:
            if town.place(name).kind == "home":
                raise ScenarioError("homes cannot be closed or opened")
        case ["vaccinate", name]:
            town.person(name)
        case ["isolate", "on" | "off"]:
            pass
        case _:
            raise ScenarioError(f"unknown measure '{' '.join(action)}'")
    town.schedule[day].append(action)


def run_days(town: Town, days: int) -> None:
    if not town.people:
        raise ScenarioError("nobody lives here")
    first = len(town.history)
    for _ in range(days):
        town.run_day()
    print_history(town.history[first:])


def execute(town: Town, words: list[str]) -> None:
    match words:
        case ["seed", number]:
            town.rng.seed(parse_int(number, 0, 10**9))
        case ["disease", *options]:
            town.disease = parse_disease(options)
        case ["place", name, kind, *options]:
            add_place(town, name, kind, options)
        case ["person", name, age, home, *daytime]:
            town.add_person(name, parse_int(age, 0, 120), [home, *daytime])
        case ["people", prefix, count, age, home, *daytime]:
            years = parse_int(age, 0, 120)
            for number in range(1, parse_int(count, 1, MAX_GROUP) + 1):
                town.add_person(f"{prefix}{number}", years, [home, *daytime])
        case ["infect", name]:
            person = town.person(name)
            if person.health is not Health.SUSCEPTIBLE:
                raise ScenarioError(f"{name} is already {person.health.value}")
            town.infect(person, "outside")
        case ["on", day, *action]:
            schedule_action(town, day, action)
        case ["run", days]:
            run_days(town, parse_int(days, 1, MAX_DAYS))
        case _:
            raise ScenarioError(f"cannot understand '{' '.join(words)}'")


# --- Reports ---------------------------------------------------------------


def print_history(records: list[DayRecord]) -> None:
    print(" day  new  latent  sick  recovered  dead")
    peak = max(1, max(record.counts[Health.SICK] for record in records))
    for record in records:
        counts = record.counts
        bar = "#" * round(counts[Health.SICK] * CHART_WIDTH / peak)
        row = (
            f"{record.day:4} {record.new_cases:4} {counts[Health.LATENT]:7} "
            f"{counts[Health.SICK]:5} {counts[Health.RECOVERED]:10} "
            f"{counts[Health.DEAD]:5}  {bar}"
        )
        print(row.rstrip())


def print_final_report(town: Town) -> None:
    people = town.people.values()
    infected = [p for p in people if p.infected_by is not None]
    print()
    print(f"population {len(people)}, ever infected {len(infected)}")
    if not infected:
        return

    print("infections by place:")
    places = sorted(town.places.values(), key=lambda p: (-p.infections, p.name))
    for place in places:
        if place.infections:
            print(f"  {place.name:12} {place.infections:4}")

    spreaders = Counter(p.infected_by for p in infected)
    del spreaders["outside"]
    print("top spreaders:")
    for name, count in sorted(
        spreaders.items(), key=lambda item: (-item[1], item[0])
    )[:3]:
        print(f"  {name:12} {count:4}")

    dead = [f"{p.name} ({p.age})" for p in people if p.health is Health.DEAD]
    print("deaths:", ", ".join(dead) or "none")


def main() -> None:
    town = Town()
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            execute(town, words)
        except ScenarioError as error:
            print(f"line {line_number}: {error}")
    print_final_report(town)


if __name__ == "__main__":
    main()
