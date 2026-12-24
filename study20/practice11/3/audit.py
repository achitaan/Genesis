"""Permission and role audit.

Policy statements, one per line:

    resource NAME [sensitive]
    role NAME [inherits A,B]
    grant ROLE ACTIONS RESOURCE_PATTERN      e.g. grant dev read,write repo/*
    deny ROLE ACTIONS RESOURCE_PATTERN
    user NAME [mfa]
    assign USER ROLE
    exclusive ROLE ROLE                      separation of duties
    check USER ACTION RESOURCE
    audit

ACTIONS is a comma list of read, write, delete, admin, or '*'.
An explicit deny always beats a grant.
"""

import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import IntEnum, IntFlag, auto
from fnmatch import fnmatchcase
from functools import reduce
from graphlib import CycleError, TopologicalSorter
from operator import or_


class Action(IntFlag):
    READ = auto()
    WRITE = auto()
    DELETE = auto()
    ADMIN = auto()


NO_ACTION = Action(0)
ALL_ACTIONS = reduce(or_, Action)
RISKY = Action.DELETE | Action.ADMIN
NAME = re.compile(r"[A-Za-z][\w./-]*")


class Severity(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class PolicyError(Exception):
    pass


@dataclass(frozen=True)
class Rule:
    allow: bool
    actions: Action
    pattern: str
    line: int

    def covers(self, resource: str) -> bool:
        return fnmatchcase(resource, self.pattern)


@dataclass
class Role:
    name: str
    parents: tuple[str, ...] = ()
    rules: list[Rule] = field(default_factory=list)


@dataclass
class User:
    name: str
    mfa: bool = False
    roles: dict[str, int] = field(default_factory=dict)  # role -> line assigned


@dataclass(frozen=True, order=True)
class Finding:
    rank: int  # negated severity, so that sorting puts HIGH first
    check: str
    message: str

    @classmethod
    def of(cls, severity: Severity, check: str, message: str) -> "Finding":
        return cls(-severity, check, message)

    def __str__(self) -> str:
        return f"[{Severity(-self.rank).name:<6}] {self.check}: {self.message}"


def parse_actions(text: str) -> Action:
    if text == "*":
        return ALL_ACTIONS
    result = NO_ACTION
    for word in text.split(","):
        try:
            result |= Action[word.upper()]
        except KeyError:
            raise PolicyError(f"unknown action {word!r}") from None
    return result


def names(actions: Action) -> str:
    return ",".join(a.name.lower() for a in Action if a in actions) or "nothing"


def valid(name: str) -> str:
    if not NAME.fullmatch(name):
        raise PolicyError(f"invalid name {name!r}")
    return name


class Policy:
    def __init__(self) -> None:
        self.resources: dict[str, bool] = {}  # name -> sensitive
        self.roles: dict[str, Role] = {}
        self.users: dict[str, User] = {}
        self.exclusive: list[tuple[str, str]] = []
        self.used_rules: set[int] = set()

    def lookup[T](self, table: dict[str, T], name: str, kind: str) -> T:
        if name not in table:
            raise PolicyError(f"unknown {kind} {name!r}")
        return table[name]

    # -- statements ------------------------------------------------------

    def add_role(self, name: str, parents: tuple[str, ...]) -> None:
        if valid(name) in self.roles:
            raise PolicyError(f"role {name!r} already defined")
        # Parents may be defined later; dangling ones are reported by audit.
        self.roles[name] = Role(name, parents)

    def add_rule(self, verb: str, role: str, actions: str, pattern: str, line: int) -> None:
        rule = Rule(verb == "grant", parse_actions(actions), pattern, line)
        self.lookup(self.roles, role, "role").rules.append(rule)

    def assign(self, user: str, role: str, line: int) -> None:
        holder = self.lookup(self.users, user, "user")
        self.lookup(self.roles, role, "role")
        if role in holder.roles:
            raise PolicyError(f"{user} already has {role}")
        holder.roles[role] = line

    # -- evaluation ------------------------------------------------------

    def closure(self, start: list[str]) -> Iterator[tuple[Role, tuple[str, ...]]]:
        """Breadth-first walk of roles and ancestors, with the path to each."""
        frontier = [(name, (name,)) for name in start]
        seen = set(start)
        for name, path in frontier:  # the list grows while we walk it
            if (role := self.roles.get(name)) is None:
                continue
            yield role, path
            for parent in role.parents:
                if parent not in seen:
                    seen.add(parent)
                    frontier.append((parent, (*path, parent)))

    def matching(self, user: User, resource: str) -> Iterator[tuple[Rule, tuple[str, ...]]]:
        for role, path in self.closure(list(user.roles)):
            for rule in role.rules:
                if rule.covers(resource):
                    yield rule, path

    def effective(self, user: User, resource: str) -> Action:
        allowed = denied = NO_ACTION
        for rule, _ in self.matching(user, resource):
            self.used_rules.add(rule.line)
            if rule.allow:
                allowed |= rule.actions
            else:
                denied |= rule.actions
        return allowed & ~denied

    def explain(self, user_name: str, action: str, resource: str) -> str:
        user = self.lookup(self.users, user_name, "user")
        self.lookup(self.resources, resource, "resource")
        wanted = parse_actions(action)
        if wanted.bit_count() != 1:
            raise PolicyError("check takes exactly one action")
        hits = [(r, p) for r, p in self.matching(user, resource) if wanted & r.actions]
        blocked = next(((r, p) for r, p in hits if not r.allow), None)
        rule, path = blocked or next(iter(hits), (None, ()))
        verdict = "ALLOW" if rule and rule.allow else "DENY"
        why = (f"{'grant' if rule.allow else 'deny'} at line {rule.line} "
               f"via {' > '.join(path)}") if rule else "no matching grant"
        return f"{verdict:<5} {user_name} {action} {resource}  ({why})"

    # -- audit -----------------------------------------------------------

    def check_structure(self) -> Iterator[Finding]:
        for role in self.roles.values():
            for parent in role.parents:
                if parent not in self.roles:
                    yield Finding.of(Severity.MEDIUM, "dangling",
                                     f"{role.name} inherits undefined {parent}")
        sorter = TopologicalSorter({r.name: r.parents for r in self.roles.values()})
        try:
            sorter.prepare()
        except CycleError as err:
            loop = " -> ".join(reversed(err.args[1]))
            yield Finding.of(Severity.HIGH, "cycle", f"inheritance loop {loop}")

    def check_users(self) -> Iterator[Finding]:
        for user in self.users.values():
            held = [role.name for role, _ in self.closure(list(user.roles))]
            if not user.roles:
                yield Finding.of(Severity.LOW, "idle", f"{user.name} has no roles")
            for a, b in self.exclusive:
                if a in held and b in held:
                    yield Finding.of(Severity.HIGH, "duties",
                                     f"{user.name} holds both {a} and {b}")
            for resource, sensitive in self.resources.items():
                risky = self.effective(user, resource) & RISKY
                if sensitive and risky and not user.mfa:
                    yield Finding.of(Severity.HIGH, "mfa",
                                     f"{user.name} can {names(risky)} {resource} without MFA")
            yield from self.check_redundant(user)

    def check_redundant(self, user: User) -> Iterator[Finding]:
        for direct in user.roles:
            for other in user.roles:
                if other == direct:
                    continue
                if any(r.name == direct for r, _ in self.closure([other])):
                    yield Finding.of(Severity.LOW, "redundant",
                                     f"{user.name}: {direct} already comes with {other}")
                    break

    def check_rules(self) -> Iterator[Finding]:
        assigned = {r.name for u in self.users.values()
                    for r, _ in self.closure(list(u.roles))}
        for role in self.roles.values():
            if role.name not in assigned:
                yield Finding.of(Severity.LOW, "unused", f"role {role.name} reaches no user")
            for rule in role.rules:
                if not any(rule.covers(res) for res in self.resources):
                    yield Finding.of(Severity.MEDIUM, "pattern",
                                     f"line {rule.line}: {rule.pattern!r} matches no resource")
                elif role.name in assigned and rule.line not in self.used_rules:
                    yield Finding.of(Severity.LOW, "dead",
                                     f"line {rule.line}: rule never takes effect")
                if rule.allow and rule.pattern == "*" and rule.actions & Action.ADMIN:
                    yield Finding.of(Severity.HIGH, "wildcard",
                                     f"{role.name} has admin on everything")

    def audit(self) -> list[Finding]:
        # check_users must run first: it records which rules were consulted.
        return sorted([*self.check_structure(), *self.check_users(), *self.check_rules()])

    def matrix(self) -> Iterator[str]:
        if not (self.users and self.resources):
            return
        width = max(map(len, self.resources))
        yield f"  {'':<{width}}" + "".join(f"  {u:<8.8}" for u in self.users)
        for resource in sorted(self.resources):
            cells = []
            for user in self.users.values():
                actions = self.effective(user, resource)
                code = "".join(a.name[0] if a in actions else "-" for a in Action)
                cells.append(f"  {code:<8}")
            yield f"  {resource:<{width}}" + "".join(cells)


@contextmanager
def reporting(line: int, errors: list[str]):
    try:
        yield
    except PolicyError as err:
        errors.append(f"line {line}: {err}")


def statement(policy: Policy, words: list[str], line: int) -> None:
    match words:
        case ["resource", name, *flags] if flags in ([], ["sensitive"]):
            policy.resources[valid(name)] = bool(flags)
        case ["role", name]:
            policy.add_role(name, ())
        case ["role", name, "inherits", parents]:
            policy.add_role(name, tuple(parents.split(",")))
        case [("grant" | "deny") as verb, role, actions, pattern]:
            policy.add_rule(verb, role, actions, pattern, line)
        case ["user", name, *flags] if flags in ([], ["mfa"]):
            if valid(name) in policy.users:
                raise PolicyError(f"user {name!r} already defined")
            policy.users[name] = User(name, bool(flags))
        case ["assign", user, role]:
            policy.assign(user, role, line)
        case ["exclusive", first, second] if first != second:
            policy.exclusive.append((first, second))
        case ["check", user, action, resource]:
            print(policy.explain(user, action, resource))
        case ["audit"]:
            findings = policy.audit()
            print(f"\nAudit: {len(findings)} finding(s)")
            for finding in findings:
                print(f"  {finding}")
            print("\nEffective access (R W D A)")
            print(*policy.matrix(), sep="\n", end="\n\n")
        case _:
            raise PolicyError(f"malformed statement: {' '.join(words)}")


def main() -> None:
    policy, errors = Policy(), []
    for number, raw in enumerate(sys.stdin, 1):
        if words := raw.split("#", 1)[0].split():
            with reporting(number, errors):
                statement(policy, words, number)
    if errors:
        print("Rejected statements:")
        print(*(f"  {e}" for e in errors), sep="\n")


if __name__ == "__main__":
    main()
