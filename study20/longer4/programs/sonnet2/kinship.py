#!/usr/bin/env python3
"""Keep a family register with hereditary titles.

Layout: the data model (Person, Title), succession rules, kinship terms, and
the Register command layer that validates and applies input lines.
"""

import re
import sys

ADULT_AGE = 16
CLOSEST_FORBIDDEN_DEGREE = 3


class CommandError(Exception):
    """A command failed; the message is printed and nothing changes."""


# --- Data model --------------------------------------------------------------

class Person:
    def __init__(self, name, sex, born, mother=None, father=None):
        self.name = name
        self.sex = sex
        self.born = born
        self.mother = mother
        self.father = father
        self.children = []       # in order of entry
        self.spouse = None
        self.dead = False

    def parents(self):
        return [p for p in (self.mother, self.father) if p is not None]


class Title:
    def __init__(self, name, holder, rule):
        self.name = name
        self.first_holder = holder
        self.holder = holder     # None once extinct
        self.rule = rule
        self.barred = set()


# --- Succession --------------------------------------------------------------

def sons_first(children):
    return sorted(children, key=lambda child: child.sex != "m")  # stable


# rule name -> ordering and filtering of one person's children
SUCCESSION_RULES = {
    "elder": lambda children: children,
    "male": sons_first,
    "salic": lambda children: [c for c in children if c.sex == "m"],
}


def line_of_succession(title):
    """Everyone eligible to follow the current holder, in order."""
    order_children = SUCCESSION_RULES[title.rule]
    visited = set()
    line = []
    stack = [title.first_holder]     # depth-first, pre-order
    while stack:
        person = stack.pop()
        if person in visited:
            continue
        visited.add(person)
        if (not person.dead and person not in title.barred
                and person is not title.holder):
            line.append(person)
        stack.extend(reversed(order_children(person.children)))
    return line


def pass_on(title):
    """Give the title to the first in line and describe the change."""
    old = title.holder
    line = line_of_succession(title)
    title.holder = line[0] if line else None
    new = title.holder.name if title.holder else "extinct"
    return f"{title.name}: {old.name} -> {new}"


# --- Kinship -----------------------------------------------------------------

def ancestor_depths(person):
    """Map each ancestor (and the person) to the fewest generations up."""
    depths = {person: 0}
    generation = [person]
    depth = 0
    while generation:
        depth += 1
        older = []
        for member in generation:
            for parent in member.parents():
                if parent not in depths:
                    depths[parent] = depth
                    older.append(parent)
        generation = older
    return depths


def closest_link(a_person, b_person):
    """(a, b) generations to the nearest common ancestor, or None."""
    from_a = ancestor_depths(a_person)
    from_b = ancestor_depths(b_person)
    links = [(from_a[p], from_b[p]) for p in from_a.keys() & from_b.keys()]
    return min(links, key=lambda ab: (ab[0] + ab[1], ab[0]), default=None)


def greats(count, word):
    return "great-" * count + word


def blood_term(a_person, b_person):
    """What B is to A by blood ('self' included), or None if unrelated."""
    link = closest_link(a_person, b_person)
    if link is None:
        return None
    a, b = link

    def by_sex(male, female):
        return male if b_person.sex == "m" else female

    if a == 0 and b == 0:
        return "self"
    if b == 0:
        if a == 1:
            return by_sex("father", "mother")
        return greats(a - 2, by_sex("grandfather", "grandmother"))
    if a == 0:
        if b == 1:
            return by_sex("son", "daughter")
        return greats(b - 2, by_sex("grandson", "granddaughter"))
    if a == 1 and b == 1:
        full = (a_person.mother is b_person.mother
                and a_person.father is b_person.father)
        return ("" if full else "half-") + by_sex("brother", "sister")
    if b == 1:
        return greats(a - 2, by_sex("uncle", "aunt"))
    if a == 1:
        return greats(b - 2, by_sex("nephew", "niece"))
    return f"cousin {min(a, b) - 1} removed {abs(a - b)}"


def relation(a_person, b_person):
    """The first description of B relative to A that applies."""
    if a_person is b_person:
        return "self"
    if a_person.spouse is b_person:
        return "spouse"
    term = blood_term(a_person, b_person)
    if term:
        return term
    if a_person.spouse:
        term = blood_term(a_person.spouse, b_person)
        if term:
            return f"{term} of spouse"
    if b_person.spouse:
        # The term describes B's spouse, so it follows the spouse's sex.
        term = blood_term(a_person, b_person.spouse)
        if term:
            return f"spouse of {term}"
    return "unrelated"


# --- Argument types ----------------------------------------------------------

def pattern_arg(pattern, convert=str):
    def parse(word):
        if not re.fullmatch(pattern, word):
            raise CommandError("bad arguments")
        return convert(word)
    return parse


NAME = pattern_arg(r"[a-z]{1,10}")
SEX = pattern_arg(r"[mf]")
NUMBER = pattern_arg(r"[0-9]{1,4}", int)
RULE = pattern_arg("|".join(SUCCESSION_RULES))


# --- Commands ----------------------------------------------------------------

class Register:
    def __init__(self):
        self.year = 0
        self.people = {}
        self.titles = {}

    # Lookups and checks

    def person(self, name):
        if name not in self.people:
            raise CommandError("unknown person")
        return self.people[name]

    def title(self, name):
        if name not in self.titles:
            raise CommandError("unknown title")
        return self.titles[name]

    def age(self, person):
        return self.year - person.born

    def require_new_person(self, name):
        if name in self.people:
            raise CommandError("duplicate person")

    def require_alive(self, *people):
        if any(p.dead for p in people):
            raise CommandError("dead")

    def require_adult(self, *people):
        if any(self.age(p) < ADULT_AGE for p in people):
            raise CommandError("too young")

    # Commands, each returning its output lines

    def cmd_year(self, year):
        if year < self.year:
            raise CommandError("year in past")
        self.year = year
        return []

    def cmd_founder(self, name, sex, born):
        self.require_new_person(name)
        if born > self.year:
            raise CommandError("not yet born")
        self.people[name] = Person(name, sex, born)
        return []

    def cmd_birth(self, name, sex, mother_name, father_name):
        mother = self.person(mother_name)
        father = self.person(father_name)
        self.require_new_person(name)
        if mother.sex != "f" or father.sex != "m":
            raise CommandError("wrong sex")
        self.require_alive(mother, father)
        self.require_adult(mother, father)
        child = Person(name, sex, self.year, mother, father)
        self.people[name] = child
        mother.children.append(child)
        father.children.append(child)
        return []

    def cmd_marry(self, a_name, b_name):
        a = self.person(a_name)
        b = self.person(b_name)
        if a is b:
            raise CommandError("same person")
        self.require_alive(a, b)
        self.require_adult(a, b)
        if a.spouse or b.spouse:
            raise CommandError("already married")
        link = closest_link(a, b)
        if link and sum(link) <= CLOSEST_FORBIDDEN_DEGREE:
            raise CommandError("too close")
        a.spouse, b.spouse = b, a
        return []

    def cmd_title(self, title_name, holder_name, rule):
        holder = self.person(holder_name)
        if title_name in self.titles:
            raise CommandError("duplicate title")
        self.require_alive(holder)
        self.titles[title_name] = Title(title_name, holder, rule)
        return []

    def cmd_death(self, name):
        person = self.person(name)
        self.require_alive(person)
        person.dead = True
        if person.spouse:
            person.spouse.spouse = None
            person.spouse = None
        return [pass_on(title) for _, title in sorted(self.titles.items())
                if title.holder is person]

    def cmd_abdicate(self, title_name):
        title = self.held_title(title_name)
        title.barred.add(title.holder)
        return [pass_on(title)]

    def cmd_line(self, title_name, count):
        title = self.held_title(title_name)
        line = line_of_succession(title)[:count]
        return [f"{i}. {p.name} age {self.age(p)}"
                for i, p in enumerate(line, 1)] or ["none"]

    def cmd_relation(self, a_name, b_name):
        return [relation(self.person(a_name), self.person(b_name))]

    def held_title(self, name):
        title = self.title(name)
        if title.holder is None:
            raise CommandError("extinct")
        return title

    COMMANDS = {
        "year": (cmd_year, (NUMBER,)),
        "founder": (cmd_founder, (NAME, SEX, NUMBER)),
        "birth": (cmd_birth, (NAME, SEX, NAME, NAME)),
        "marry": (cmd_marry, (NAME, NAME)),
        "title": (cmd_title, (NAME, NAME, RULE)),
        "death": (cmd_death, (NAME,)),
        "abdicate": (cmd_abdicate, (NAME,)),
        "line": (cmd_line, (NAME, NUMBER)),
        "relation": (cmd_relation, (NAME, NAME)),
    }

    def execute(self, words):
        if not words or words[0] not in self.COMMANDS:
            raise CommandError("unknown command")
        handler, types = self.COMMANDS[words[0]]
        if len(words) - 1 != len(types):
            raise CommandError("bad arguments")
        args = [parse(word) for parse, word in zip(types, words[1:])]
        return handler(self, *args)


def main():
    register = Register()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in register.execute(words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
