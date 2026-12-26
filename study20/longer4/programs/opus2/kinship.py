"""Keep a family register: births, marriages, deaths, kinship terms and titles.

Commands are read from stdin. `Person` and `Title` hold the records, the
functions after them answer questions about descent, and `Register` carries out
the commands.
"""

import re
import sys
from dataclasses import dataclass, field

ADULT_AGE = 16
CLOSEST_MARRIAGE_DISTANCE = 4  # least a+b at which relatives may marry
RULES = ("elder", "male", "salic")


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Records ---------------------------------------------------------------


@dataclass(eq=False)
class Person:
    name: str
    sex: str
    born: int
    mother: "Person | None" = None
    father: "Person | None" = None
    children: list = field(default_factory=list)  # in order of entry
    spouse: "Person | None" = None
    alive: bool = True

    @property
    def parents(self):
        return [p for p in (self.mother, self.father) if p is not None]


@dataclass(eq=False)
class Title:
    name: str
    rule: str
    first_holder: Person
    holder: "Person | None"  # None once extinct
    barred: set = field(default_factory=set)

    def line(self):
        """The people who may inherit, in order."""
        return [
            person
            for person in self._descent()
            if person.alive and person not in self.barred and person is not self.holder
        ]

    def _descent(self):
        """The first holder and descendants in order of precedence, each once.

        A person met again needs no second walk: their whole branch has
        already been listed.
        """
        seen = set()
        pending = [self.first_holder]
        while pending:
            person = pending.pop()
            if person in seen:
                continue
            seen.add(person)
            yield person
            pending.extend(reversed(self._heirs_of(person)))

    def _heirs_of(self, person):
        if self.rule == "elder":
            return person.children
        sons = [child for child in person.children if child.sex == "m"]
        if self.rule == "salic":
            return sons
        return sons + [child for child in person.children if child.sex == "f"]


# --- Kinship ---------------------------------------------------------------


def ancestor_distances(person):
    """Map each ancestor, the person included, to the fewest generations up."""
    distances = {person: 0}
    generation = [person]
    while generation:
        above = []
        for member in generation:
            for parent in member.parents:
                if parent not in distances:
                    distances[parent] = distances[member] + 1
                    above.append(parent)
        generation = above
    return distances


def blood_distance(a, b):
    """Generations (up from a, up from b) to the closest common ancestor, or None."""
    from_a = ancestor_distances(a)
    from_b = ancestor_distances(b)
    common = [(from_a[person], from_b[person]) for person in from_a if person in from_b]
    return min(common, key=lambda pair: (sum(pair), pair[0]), default=None)


def blood_term(a, b):
    """What b is to a by blood, or None if they share no ancestor."""
    distance = blood_distance(a, b)
    if distance is None:
        return None
    up, down = distance
    male = b.sex == "m"
    if down == 0:
        return lineal_term("father" if male else "mother", up)
    if up == 0:
        return lineal_term("son" if male else "daughter", down)
    if up == down == 1:
        full = a.mother is b.mother and a.father is b.father
        return ("" if full else "half-") + ("brother" if male else "sister")
    if down == 1:
        return "great-" * (up - 2) + ("uncle" if male else "aunt")
    if up == 1:
        return "great-" * (down - 2) + ("nephew" if male else "niece")
    return f"cousin {min(up, down) - 1} removed {abs(up - down)}"


def lineal_term(base, generations):
    if generations == 1:
        return base
    return "great-" * (generations - 2) + "grand" + base


def describe_relation(a, b):
    """What b is to a, by blood or marriage."""
    if a is b:
        return "self"
    if a.spouse is b:
        return "spouse"
    if term := blood_term(a, b):
        return term
    if a.spouse and (term := blood_term(a.spouse, b)):
        return f"{term} of spouse"
    if b.spouse and (term := blood_term(a, b.spouse)):
        return f"spouse of {term}"
    return "unrelated"


# --- Commands --------------------------------------------------------------


class Register:
    """Carries out commands. Each method returns the list of lines to print."""

    def __init__(self):
        self.year = 0
        self.people = {}
        self.titles = {}

    def _age(self, person):
        return self.year - person.born

    def _require_person(self, name):
        if name not in self.people:
            raise CommandError("unknown person")
        return self.people[name]

    def _require_title(self, name):
        if name not in self.titles:
            raise CommandError("unknown title")
        return self.titles[name]

    def _require_new_person(self, name):
        if name in self.people:
            raise CommandError("duplicate person")

    @staticmethod
    def _require_alive(*people):
        if not all(person.alive for person in people):
            raise CommandError("dead")

    def _require_adult(self, *people):
        if any(self._age(person) < ADULT_AGE for person in people):
            raise CommandError("too young")

    @staticmethod
    def _require_held(title):
        if title.holder is None:
            raise CommandError("extinct")

    @staticmethod
    def _pass_on(title):
        """Give a title to the first in its line and report the succession."""
        previous = title.holder
        title.holder = next(iter(title.line()), None)
        heir = title.holder.name if title.holder else "extinct"
        return f"{title.name}: {previous.name} -> {heir}"

    def set_year(self, year):
        if year < self.year:
            raise CommandError("year in past")
        self.year = year
        return []

    def founder(self, name, sex, born):
        self._require_new_person(name)
        if born > self.year:
            raise CommandError("not yet born")
        self.people[name] = Person(name, sex, born)
        return []

    def birth(self, name, sex, mother_name, father_name):
        mother = self._require_person(mother_name)
        father = self._require_person(father_name)
        self._require_new_person(name)
        if mother.sex != "f" or father.sex != "m":
            raise CommandError("wrong sex")
        self._require_alive(mother, father)
        self._require_adult(mother, father)
        child = Person(name, sex, self.year, mother, father)
        self.people[name] = child
        mother.children.append(child)
        father.children.append(child)
        return []

    def marry(self, name_a, name_b):
        a = self._require_person(name_a)
        b = self._require_person(name_b)
        if a is b:
            raise CommandError("same person")
        self._require_alive(a, b)
        self._require_adult(a, b)
        if a.spouse or b.spouse:
            raise CommandError("already married")
        distance = blood_distance(a, b)
        if distance is not None and sum(distance) < CLOSEST_MARRIAGE_DISTANCE:
            raise CommandError("too close")
        a.spouse, b.spouse = b, a
        return []

    def create_title(self, name, holder_name, rule):
        holder = self._require_person(holder_name)
        if name in self.titles:
            raise CommandError("duplicate title")
        self._require_alive(holder)
        self.titles[name] = Title(name, rule, holder, holder)
        return []

    def death(self, name):
        person = self._require_person(name)
        self._require_alive(person)
        person.alive = False
        if person.spouse:
            person.spouse.spouse = None
            person.spouse = None
        held = [title for title in self.titles.values() if title.holder is person]
        return [self._pass_on(t) for t in sorted(held, key=lambda title: title.name)]

    def abdicate(self, title_name):
        title = self._require_title(title_name)
        self._require_held(title)
        title.barred.add(title.holder)
        return [self._pass_on(title)]

    def line(self, title_name, count):
        title = self._require_title(title_name)
        self._require_held(title)
        lines = [
            f"{index}. {person.name} age {self._age(person)}"
            for index, person in enumerate(title.line()[:count], start=1)
        ]
        return lines or ["none"]

    def relation(self, name_a, name_b):
        a = self._require_person(name_a)
        b = self._require_person(name_b)
        return [describe_relation(a, b)]


# --- Command language ------------------------------------------------------


def word_parser(pattern, convert=str):
    """Make a parser for argument words that match a regular expression."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise CommandError("bad arguments")
        return convert(word)

    return parse


parse_name = word_parser(r"[a-z]{1,10}")
parse_sex = word_parser(r"[mf]")
parse_number = word_parser(r"[0-9]{1,4}", int)
parse_rule = word_parser("|".join(RULES))

# Command word -> (method, parser of each argument).
COMMANDS = {
    "year": (Register.set_year, (parse_number,)),
    "founder": (Register.founder, (parse_name, parse_sex, parse_number)),
    "birth": (Register.birth, (parse_name, parse_sex, parse_name, parse_name)),
    "marry": (Register.marry, (parse_name, parse_name)),
    "title": (Register.create_title, (parse_name, parse_name, parse_rule)),
    "death": (Register.death, (parse_name,)),
    "abdicate": (Register.abdicate, (parse_name,)),
    "line": (Register.line, (parse_name, parse_number)),
    "relation": (Register.relation, (parse_name, parse_name)),
}


def execute(register, words):
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    method, parsers = COMMANDS[command]
    if len(arguments) != len(parsers):
        raise CommandError("bad arguments")
    return method(register, *(parse(word) for parse, word in zip(parsers, arguments)))


def run(text):
    """Yield the output lines for a whole input."""
    register = Register()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(register, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
