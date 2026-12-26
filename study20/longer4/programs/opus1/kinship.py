"""Keep a family register with titles.

Parts, from the bottom up:
  Person, Title    the records
  kinship terms    pure functions from a family relationship to words
  Register         the register; one method per command, returning output lines
  COMMANDS         the command language: argument patterns and the method to call
"""

import re
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import NamedTuple, Optional

ADULT_AGE = 16
CLOSEST_MARRIAGE_DISTANCE = 4


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Records ---------------------------------------------------------------

@dataclass(eq=False)
class Person:
    name: str
    sex: str
    born: int
    mother: Optional["Person"] = None
    father: Optional["Person"] = None
    children: list = field(default_factory=list)  # in order of entry
    spouse: Optional["Person"] = None
    alive: bool = True

    @property
    def parents(self):
        """Mother and father, or nothing for a founder."""
        return (self.mother, self.father) if self.mother else ()


@dataclass(eq=False)
class Title:
    name: str
    rule: str
    first_holder: Person
    holder: Optional[Person]  # None once extinct
    barred: set = field(default_factory=set)

    def line(self):
        """The people entitled to succeed the holder, in order."""
        return [person for person in self._descent()
                if person.alive and person not in self.barred and person is not self.holder]

    def _descent(self):
        """Yield the first holder's family, parents before children, once each."""
        seen = set()
        waiting = [self.first_holder]
        while waiting:
            person = waiting.pop()
            if person not in seen:
                seen.add(person)
                yield person
                waiting.extend(reversed(self._heirs(person)))

    def _heirs(self, person):
        """The children through whom the title can pass, in order."""
        if self.rule == "elder":
            return person.children
        sons = [child for child in person.children if child.sex == "m"]
        if self.rule == "salic":
            return sons
        return sons + [child for child in person.children if child.sex == "f"]


# --- Kinship terms ---------------------------------------------------------

class Kinship(NamedTuple):
    """Generations from each of two people up to their nearest common ancestor."""
    up_from_a: int
    up_from_b: int

    @property
    def distance(self):
        return self.up_from_a + self.up_from_b


def ancestor_generations(person):
    """Map each ancestor, the person included, to the fewest generations up."""
    generations = {person: 0}
    waiting = deque([person])
    while waiting:
        current = waiting.popleft()
        for parent in current.parents:
            if parent not in generations:
                generations[parent] = generations[current] + 1
                waiting.append(parent)
    return generations


def find_kinship(a, b):
    """The closest blood relationship of two people, or None."""
    from_a = ancestor_generations(a)
    from_b = ancestor_generations(b)
    shared = [Kinship(from_a[person], from_b[person]) for person in from_a if person in from_b]
    return min(shared, key=lambda kin: (kin.distance, kin.up_from_a), default=None)


def direct_term(generations, word):
    """Name a direct ancestor or descendant, e.g. great-grandfather."""
    if generations == 1:
        return word
    return "great-" * (generations - 2) + "grand" + word


def kinship_term(a, b):
    """What B is to A by blood, or None. A and B are different people."""
    kin = find_kinship(a, b)
    if kin is None:
        return None

    def by_sex(male, female):
        return male if b.sex == "m" else female

    up_from_a, up_from_b = kin
    if up_from_b == 0:
        return direct_term(up_from_a, by_sex("father", "mother"))
    if up_from_a == 0:
        return direct_term(up_from_b, by_sex("son", "daughter"))
    if up_from_a == up_from_b == 1:
        half = "" if a.parents == b.parents else "half-"
        return half + by_sex("brother", "sister")
    if up_from_b == 1:
        return "great-" * (up_from_a - 2) + by_sex("uncle", "aunt")
    if up_from_a == 1:
        return "great-" * (up_from_b - 2) + by_sex("nephew", "niece")
    return f"cousin {min(kin) - 1} removed {abs(up_from_a - up_from_b)}"


def describe_relation(a, b):
    """What B is to A, by blood or marriage."""
    if a is b:
        return "self"
    if a.spouse is b:
        return "spouse"
    if term := kinship_term(a, b):
        return term
    if a.spouse and (term := kinship_term(a.spouse, b)):
        return f"{term} of spouse"
    if b.spouse and (term := kinship_term(a, b.spouse)):
        return f"spouse of {term}"
    return "unrelated"


# --- The register ----------------------------------------------------------

class Register:
    """All people and titles. Command methods check before changing anything."""

    def __init__(self):
        self._year = 0
        self._people = {}
        self._titles = {}

    # Lookups and checks

    def _person(self, name):
        if name not in self._people:
            raise CommandError("unknown person")
        return self._people[name]

    def _title(self, name):
        if name not in self._titles:
            raise CommandError("unknown title")
        return self._titles[name]

    def _living_title(self, name):
        title = self._title(name)
        if title.holder is None:
            raise CommandError("extinct")
        return title

    def _age(self, person):
        return self._year - person.born

    def _require_new_person(self, name):
        if name in self._people:
            raise CommandError("duplicate person")

    @staticmethod
    def _require_alive(*people):
        if not all(person.alive for person in people):
            raise CommandError("dead")

    def _require_adult(self, *people):
        if any(self._age(person) < ADULT_AGE for person in people):
            raise CommandError("too young")

    # Commands

    def set_year(self, year):
        if year < self._year:
            raise CommandError("year in past")
        self._year = year
        return []

    def founder(self, name, sex, born):
        self._require_new_person(name)
        if born > self._year:
            raise CommandError("not yet born")
        self._people[name] = Person(name, sex, born)
        return []

    def birth(self, name, sex, mother_name, father_name):
        mother = self._person(mother_name)
        father = self._person(father_name)
        self._require_new_person(name)
        if mother.sex != "f" or father.sex != "m":
            raise CommandError("wrong sex")
        self._require_alive(mother, father)
        self._require_adult(mother, father)
        child = Person(name, sex, self._year, mother, father)
        self._people[name] = child
        mother.children.append(child)
        father.children.append(child)
        return []

    def marry(self, a_name, b_name):
        a = self._person(a_name)
        b = self._person(b_name)
        if a is b:
            raise CommandError("same person")
        self._require_alive(a, b)
        self._require_adult(a, b)
        if a.spouse or b.spouse:
            raise CommandError("already married")
        kin = find_kinship(a, b)
        if kin and kin.distance < CLOSEST_MARRIAGE_DISTANCE:
            raise CommandError("too close")
        a.spouse = b
        b.spouse = a
        return []

    def create_title(self, name, holder_name, rule):
        holder = self._person(holder_name)
        if name in self._titles:
            raise CommandError("duplicate title")
        self._require_alive(holder)
        self._titles[name] = Title(name, rule, holder, holder)
        return []

    def death(self, name):
        person = self._person(name)
        self._require_alive(person)
        person.alive = False
        if person.spouse:
            person.spouse.spouse = None
            person.spouse = None
        held = sorted((title for title in self._titles.values() if title.holder is person),
                      key=lambda title: title.name)
        return [self._pass_on(title) for title in held]

    def abdicate(self, title_name):
        title = self._living_title(title_name)
        title.barred.add(title.holder)
        return [self._pass_on(title)]

    @staticmethod
    def _pass_on(title):
        """Give the title to the first in line and report the succession."""
        previous = title.holder
        title.holder = next(iter(title.line()), None)
        successor = title.holder.name if title.holder else "extinct"
        return f"{title.name}: {previous.name} -> {successor}"

    def line(self, title_name, count):
        heirs = self._living_title(title_name).line()[:count]
        return [f"{place}. {heir.name} age {self._age(heir)}"
                for place, heir in enumerate(heirs, start=1)] or ["none"]

    def relation(self, a_name, b_name):
        return [describe_relation(self._person(a_name), self._person(b_name))]


# --- Command language ------------------------------------------------------
# An argument parser turns a word into a value or raises ValueError.

def matching(pattern, convert=str):
    """Make a parser for words that match a regular expression entirely."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise ValueError(word)
        return convert(word)

    return parse


NAME = matching(r"[a-z]{1,10}")
SEX = matching(r"[mf]")
NUMBER = matching(r"[0-9]{1,4}", int)
RULE = matching(r"elder|male|salic")

COMMANDS = {
    "year": ((NUMBER,), Register.set_year),
    "founder": ((NAME, SEX, NUMBER), Register.founder),
    "birth": ((NAME, SEX, NAME, NAME), Register.birth),
    "marry": ((NAME, NAME), Register.marry),
    "title": ((NAME, NAME, RULE), Register.create_title),
    "death": ((NAME,), Register.death),
    "abdicate": ((NAME,), Register.abdicate),
    "line": ((NAME, NUMBER), Register.line),
    "relation": ((NAME, NAME), Register.relation),
}


def execute(register, words):
    """Carry out one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    parsers, method = COMMANDS[words[0]]
    try:
        arguments = [parse(word) for parse, word in zip(parsers, words[1:], strict=True)]
    except ValueError:
        raise CommandError("bad arguments") from None
    return method(register, *arguments)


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
