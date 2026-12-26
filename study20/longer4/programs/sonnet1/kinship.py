#!/usr/bin/env python3
"""A family register with hereditary titles.

Reads commands from stdin and writes results to stdout.  The file is split
into the data model, kinship terms, the line of succession, and the command
layer that validates input and formats output.
"""

import re
import sys

ADULT_AGE = 16
CLOSEST_ALLOWED_MARRIAGE = 4  # smallest a+b at which relatives may marry
RULES = ("elder", "male", "salic")


class CommandError(Exception):
    """A command that cannot be carried out; the message is shown to the user."""


# -- data model ------------------------------------------------------------

class Person:
    def __init__(self, name, sex, born, parents=()):
        self.name = name
        self.sex = sex
        self.born = born
        self.parents = parents  # () for founders, else (mother, father)
        self.children = []  # in order of entry
        self.spouse = None
        self.alive = True


class Title:
    def __init__(self, name, rule, first_holder):
        self.name = name
        self.rule = rule
        self.first_holder = first_holder
        self.holder = first_holder  # None once extinct
        self.barred = set()


# -- kinship ---------------------------------------------------------------

def ancestor_distances(person):
    """Map each ancestor (including `person`) to its fewest generations up."""
    distances = {person: 0}
    generation = [person]
    depth = 0
    while generation:
        depth += 1
        older = []
        for child in generation:
            for parent in child.parents:
                if parent not in distances:
                    distances[parent] = depth
                    older.append(parent)
        generation = older
    return distances


def closest_link(a_person, b_person):
    """(a, b) generations up to the nearest common ancestor, or None."""
    from_a = ancestor_distances(a_person)
    from_b = ancestor_distances(b_person)
    links = [(from_a[p], from_b[p]) for p in from_a.keys() & from_b.keys()]
    return min(links, key=lambda ab: (ab[0] + ab[1], ab[0]), default=None)


def blood_term(subject, relative):
    """What `relative` is to `subject` by blood, or None."""
    link = closest_link(subject, relative)
    if link is None:
        return None
    a, b = link
    male = relative.sex == "m"

    def pick(if_male, if_female):
        return if_male if male else if_female

    def lineal(generations, near, far):
        if generations == 1:
            return near
        return "great-" * (generations - 2) + far

    if a == b == 0:
        return "self"
    if b == 0:
        return lineal(a, pick("father", "mother"),
                      pick("grandfather", "grandmother"))
    if a == 0:
        return lineal(b, pick("son", "daughter"),
                      pick("grandson", "granddaughter"))
    if a == b == 1:
        full = set(subject.parents) == set(relative.parents)
        return ("" if full else "half-") + pick("brother", "sister")
    if b == 1:
        return "great-" * (a - 2) + pick("uncle", "aunt")
    if a == 1:
        return "great-" * (b - 2) + pick("nephew", "niece")
    return f"cousin {min(a, b) - 1} removed {abs(a - b)}"


def describe_relation(subject, relative):
    """The full answer to `relation`, including ties through marriage."""
    if subject is relative:
        return "self"
    if subject.spouse is relative:
        return "spouse"
    term = blood_term(subject, relative)
    if term:
        return term
    if subject.spouse:
        term = blood_term(subject.spouse, relative)
        if term:
            return f"{term} of spouse"
    if relative.spouse:
        term = blood_term(subject, relative.spouse)
        if term:
            return f"spouse of {term}"
    return "unrelated"


# -- succession ------------------------------------------------------------

def heirs_of(person, rule):
    """The children through whom a title may descend, in order of preference."""
    if rule == "elder":
        return person.children
    sons = [child for child in person.children if child.sex == "m"]
    if rule == "salic":
        return sons
    return sons + [child for child in person.children if child.sex == "f"]


def succession_line(title):
    """Everyone currently in line for `title`, first in line first."""
    order = []
    seen = set()
    stack = [title.first_holder]
    while stack:
        person = stack.pop()
        if person in seen:
            continue
        seen.add(person)
        order.append(person)
        stack.extend(reversed(heirs_of(person, title.rule)))
    return [person for person in order
            if person.alive
            and person not in title.barred
            and person is not title.holder]


# -- register --------------------------------------------------------------

class Register:
    def __init__(self):
        self.year = 0
        self.people = {}
        self.titles = {}

    def age(self, person):
        return self.year - person.born

    def require_new_person(self, name):
        if name in self.people:
            raise CommandError("duplicate person")

    def pass_on(self, title):
        """Give `title` to the next in line and report the change."""
        line = succession_line(title)
        previous, title.holder = title.holder, line[0] if line else None
        heir = title.holder.name if title.holder else "extinct"
        return f"{title.name}: {previous.name} -> {heir}"


def require_alive(*people):
    if not all(person.alive for person in people):
        raise CommandError("dead")


def require_adult(register, *people):
    if any(register.age(person) < ADULT_AGE for person in people):
        raise CommandError("too young")


def require_extant(title):
    if title.holder is None:
        raise CommandError("extinct")


# -- commands --------------------------------------------------------------

def cmd_year(register, year):
    if year < register.year:
        raise CommandError("year in past")
    register.year = year


def cmd_founder(register, name, sex, born):
    register.require_new_person(name)
    if born > register.year:
        raise CommandError("not yet born")
    register.people[name] = Person(name, sex, born)


def cmd_birth(register, name, sex, mother, father):
    register.require_new_person(name)
    if mother.sex != "f" or father.sex != "m":
        raise CommandError("wrong sex")
    require_alive(mother, father)
    require_adult(register, mother, father)
    child = Person(name, sex, register.year, (mother, father))
    register.people[name] = child
    mother.children.append(child)
    father.children.append(child)


def cmd_marry(register, first, second):
    if first is second:
        raise CommandError("same person")
    require_alive(first, second)
    require_adult(register, first, second)
    if first.spouse or second.spouse:
        raise CommandError("already married")
    link = closest_link(first, second)
    if link and sum(link) < CLOSEST_ALLOWED_MARRIAGE:
        raise CommandError("too close")
    first.spouse, second.spouse = second, first


def cmd_title(register, name, holder, rule):
    if name in register.titles:
        raise CommandError("duplicate title")
    require_alive(holder)
    register.titles[name] = Title(name, rule, holder)


def cmd_death(register, person):
    require_alive(person)
    person.alive = False
    if person.spouse:
        person.spouse.spouse = None
        person.spouse = None
    return [register.pass_on(register.titles[name])
            for name in sorted(register.titles)
            if register.titles[name].holder is person]


def cmd_abdicate(register, title):
    require_extant(title)
    title.barred.add(title.holder)
    return [register.pass_on(title)]


def cmd_line(register, title, count):
    require_extant(title)
    line = succession_line(title)[:count]
    if not line:
        return ["none"]
    return [f"{index}. {person.name} age {register.age(person)}"
            for index, person in enumerate(line, 1)]


def cmd_relation(register, subject, relative):
    return [describe_relation(subject, relative)]


# -- argument types --------------------------------------------------------

class Arg:
    """One argument: a pattern for its form and, optionally, a lookup."""

    def __init__(self, pattern, convert=str, table=None, kind=None):
        self.pattern = re.compile(pattern)
        self.convert = convert
        self.table = table  # Register attribute in which the name must exist
        self.kind = kind

    def parse(self, word):
        if not self.pattern.fullmatch(word):
            raise CommandError("bad arguments")
        return self.convert(word)

    def resolve(self, register, value):
        if self.table is None:
            return value
        entries = getattr(register, self.table)
        if value not in entries:
            raise CommandError(f"unknown {self.kind}")
        return entries[value]


NAME_PATTERN = r"[a-z]{1,10}"
NEW_NAME = Arg(NAME_PATTERN)
PERSON = Arg(NAME_PATTERN, table="people", kind="person")
TITLE = Arg(NAME_PATTERN, table="titles", kind="title")
SEX = Arg(r"[mf]")
NUMBER = Arg(r"[0-9]{1,4}", convert=int)
RULE = Arg("|".join(RULES))

COMMANDS = {
    "year": (cmd_year, (NUMBER,)),
    "founder": (cmd_founder, (NEW_NAME, SEX, NUMBER)),
    "birth": (cmd_birth, (NEW_NAME, SEX, PERSON, PERSON)),
    "marry": (cmd_marry, (PERSON, PERSON)),
    "title": (cmd_title, (NEW_NAME, PERSON, RULE)),
    "death": (cmd_death, (PERSON,)),
    "abdicate": (cmd_abdicate, (TITLE,)),
    "line": (cmd_line, (TITLE, NUMBER)),
    "relation": (cmd_relation, (PERSON, PERSON)),
}


def execute(register, words):
    """Run one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    handler, args = COMMANDS[words[0]]
    if len(words) - 1 != len(args):
        raise CommandError("bad arguments")
    values = [arg.parse(word) for arg, word in zip(args, words[1:])]
    values = [arg.resolve(register, value) for arg, value in zip(args, values)]
    return handler(register, *values) or []


def main():
    register = Register()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in execute(register, words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
