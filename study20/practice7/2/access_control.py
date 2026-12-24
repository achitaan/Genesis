"""Policy evaluator for role-based access with conditions.

Statements:
    role NAME [inherits A,B]
    allow ROLE ACTIONS RESOURCE [when COND [and COND]...]
    deny  ROLE ACTIONS RESOURCE [when COND [and COND]...]
    user NAME roles=A,B [key=value ...]
    grant USER ROLE [until=DAY]
    revoke USER ROLE
    check USER ACTION RESOURCE [key=value ...]
    who ACTION RESOURCE [key=value ...]
    audit USER

A RESOURCE is a /-separated pattern: '*' matches one segment, '**' the rest,
and '{user}' the name of the requester. A COND is attr OP value, with OP one of
== != < <= > >= in (comma list) within (IP network).
"""
from __future__ import annotations

import ipaddress
import operator
import shlex
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import lru_cache
from typing import ClassVar, Protocol


class PolicyError(Exception):
    """Any problem with a statement."""


class Condition(Protocol):
    def holds(self, attrs: Mapping[str, str]) -> bool: ...


@dataclass(frozen=True)
class Comparison:
    attr: str
    op: str
    value: str

    OPERATORS: ClassVar[dict[str, Callable[[object, object], bool]]] = {
        "==": operator.eq,
        "!=": operator.ne,
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
    }

    def holds(self, attrs: Mapping[str, str]) -> bool:
        actual = attrs.get(self.attr)
        if actual is None:
            return False  # an unknown attribute never satisfies a condition
        try:
            return self.OPERATORS[self.op](float(actual), float(self.value))
        except ValueError:
            return self.OPERATORS[self.op](actual, self.value)

    def __str__(self) -> str:
        return f"{self.attr} {self.op} {self.value}"


@dataclass(frozen=True)
class Membership:
    attr: str
    options: frozenset[str]

    def holds(self, attrs: Mapping[str, str]) -> bool:
        return attrs.get(self.attr) in self.options

    def __str__(self) -> str:
        return f"{self.attr} in {','.join(sorted(self.options))}"


@dataclass(frozen=True)
class Network:
    attr: str
    network: ipaddress.IPv4Network

    def holds(self, attrs: Mapping[str, str]) -> bool:
        try:
            return ipaddress.IPv4Address(attrs.get(self.attr, "")) in self.network
        except ipaddress.AddressValueError:
            return False

    def __str__(self) -> str:
        return f"{self.attr} within {self.network}"


def make_condition(attr: str, op: str, value: str) -> Condition:
    if op in Comparison.OPERATORS:
        return Comparison(attr, op, value)
    if op == "in":
        return Membership(attr, frozenset(value.split(",")))
    if op == "within":
        try:
            return Network(attr, ipaddress.IPv4Network(value))
        except ValueError as exc:
            raise PolicyError(f"bad network {value}: {exc}") from None
    raise PolicyError(f"unknown operator {op!r}")


@lru_cache(maxsize=1024)
def path_matches(pattern: tuple[str, ...], path: tuple[str, ...]) -> bool:
    match pattern:
        case ():
            return not path
        case ("**",):
            return True
        case (head, *tail):
            return bool(path) and fnmatchcase(path[0], head) and path_matches(tuple(tail), path[1:])
    return False


@dataclass(frozen=True)
class Rule:
    number: int
    effect: str
    actions: tuple[str, ...]
    resource: str
    conditions: tuple[Condition, ...]

    def applies(self, user: str, action: str, resource: str, attrs: Mapping[str, str]) -> bool:
        if not any(fnmatchcase(action, a) for a in self.actions):
            return False
        pattern = tuple(self.resource.replace("{user}", user).split("/"))
        if not path_matches(pattern, tuple(resource.split("/"))):
            return False
        return all(c.holds(attrs) for c in self.conditions)

    def __str__(self) -> str:
        text = f"{self.effect} {','.join(self.actions)} {self.resource}"
        if self.conditions:
            text += " when " + " and ".join(map(str, self.conditions))
        return f"#{self.number} {text}"


@dataclass
class Role:
    name: str
    parents: tuple[str, ...] = ()
    rules: list[Rule] = field(default_factory=list)


@dataclass
class User:
    name: str
    attributes: dict[str, str]
    roles: dict[str, int | None] = field(default_factory=dict)  # role -> expiry day


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


class Engine:
    def __init__(self) -> None:
        self.roles: dict[str, Role] = {}
        self.users: dict[str, User] = {}
        self.rule_count = 0
        self.tally = {"allow": 0, "deny": 0}

    def role(self, name: str) -> Role:
        try:
            return self.roles[name]
        except KeyError:
            raise PolicyError(f"unknown role {name!r}") from None

    def user(self, name: str) -> User:
        try:
            return self.users[name]
        except KeyError:
            raise PolicyError(f"unknown user {name!r}") from None

    def effective_roles(self, user: User, day: float) -> list[str]:
        """Held, unexpired roles followed by everything they inherit."""
        pending = [r for r, until in user.roles.items() if until is None or day <= until]
        seen: list[str] = []
        while pending:
            name = pending.pop(0)
            if name not in seen:
                seen.append(name)
                pending.extend(self.roles[name].parents)
        return seen

    def decide(self, user: User, action: str, resource: str, context: dict[str, str]) -> Decision:
        attrs = user.attributes | context
        try:
            day = float(attrs.get("day", 0))
        except ValueError:
            raise PolicyError("day must be a number") from None
        allows: list[tuple[str, Rule]] = []
        for role_name in self.effective_roles(user, day):
            for rule in self.roles[role_name].rules:
                if not rule.applies(user.name, action, resource, attrs):
                    continue
                if rule.effect == "deny":
                    return Decision(False, f"{role_name} {rule}")
                allows.append((role_name, rule))
        if allows:
            role_name, rule = min(allows, key=lambda pair: pair[1].number)
            return Decision(True, f"{role_name} {rule}")
        return Decision(False, "no rule allows it")


def key_values(words: list[str]) -> dict[str, str]:
    pairs = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep or not key:
            raise PolicyError(f"expected key=value, got {word!r}")
        pairs[key] = value
    return pairs


class Interpreter:
    def __init__(self) -> None:
        self.engine = Engine()

    def run(self, line: str) -> None:
        try:
            words = shlex.split(line, comments=True)
        except ValueError as exc:
            raise PolicyError(str(exc).lower()) from None
        if not words:
            return
        verb, *rest = words
        match verb, rest:
            case "role", [name]:
                self.add_role(name, ())
            case "role", [name, "inherits", parents]:
                self.add_role(name, tuple(parents.split(",")))
            case ("allow" | "deny"), [role, actions, resource, *tail]:
                self.add_rule(verb, role, actions, resource, tail)
            case "user", [name, *pairs]:
                self.add_user(name, key_values(pairs))
            case "grant", [name, role, *options]:
                expiry = key_values(options).get("until")
                if expiry is not None and not expiry.isdigit():
                    raise PolicyError("until must be a day number")
                self.engine.role(role)
                self.engine.user(name).roles[role] = None if expiry is None else int(expiry)
            case "revoke", [name, role]:
                if self.engine.user(name).roles.pop(role, False) is False:
                    raise PolicyError(f"{name} does not hold {role} directly")
            case "check", [name, action, resource, *pairs]:
                self.check(name, action, resource, key_values(pairs))
            case "who", [action, resource, *pairs]:
                self.who(action, resource, key_values(pairs))
            case "audit", [name]:
                self.audit(self.engine.user(name))
            case _:
                raise PolicyError(f"cannot parse {verb!r} statement")

    def add_role(self, name: str, parents: tuple[str, ...]) -> None:
        if name in self.engine.roles:
            raise PolicyError(f"role {name!r} already exists")
        for parent in parents:
            self.engine.role(parent)  # parents must exist, so no cycles can form
        self.engine.roles[name] = Role(name, parents)

    def add_rule(self, effect: str, role: str, actions: str, resource: str, tail: list[str]) -> None:
        conditions: list[Condition] = []
        if tail:
            if tail[0] != "when":
                raise PolicyError(f"expected 'when', got {tail[0]!r}")
            clause = tail[1:]
            while True:
                if len(clause) < 3:
                    raise PolicyError("incomplete condition")
                conditions.append(make_condition(*clause[:3]))
                clause = clause[3:]
                if not clause:
                    break
                if clause[0] != "and":
                    raise PolicyError(f"expected 'and', got {clause[0]!r}")
                clause = clause[1:]
        target = self.engine.role(role)
        self.engine.rule_count += 1
        target.rules.append(Rule(self.engine.rule_count, effect, tuple(actions.split(",")),
                                 resource, tuple(conditions)))

    def add_user(self, name: str, pairs: dict[str, str]) -> None:
        if name in self.engine.users:
            raise PolicyError(f"user {name!r} already exists")
        roles = [r for r in pairs.pop("roles", "").split(",") if r]
        for role in roles:
            self.engine.role(role)
        self.engine.users[name] = User(name, {"name": name} | pairs, dict.fromkeys(roles))

    def check(self, name: str, action: str, resource: str, context: dict[str, str]) -> None:
        decision = self.engine.decide(self.engine.user(name), action, resource, context)
        verdict = "allow" if decision.allowed else "deny"
        self.engine.tally[verdict] += 1
        print(f"{verdict.upper():<5} {name} {action} {resource}  [{decision.reason}]")

    def who(self, action: str, resource: str, context: dict[str, str]) -> None:
        names = sorted(
            u.name for u in self.engine.users.values()
            if self.engine.decide(u, action, resource, context).allowed
        )
        print(f"who can {action} {resource}: {', '.join(names) or 'nobody'}")

    def audit(self, user: User) -> None:
        print(f"audit {user.name}:")
        for role, until in user.roles.items():
            print(f"  holds {role}" + ("" if until is None else f" until day {until}"))
        for role in self.engine.effective_roles(user, 0):
            for rule in self.engine.roles[role].rules:
                print(f"    via {role}: {rule}")
        if not user.roles:
            print("  holds no roles")


def main() -> None:
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin, 1):
        try:
            interpreter.run(line)
        except PolicyError as error:
            print(f"error (line {number}): {error}")
    tally = interpreter.engine.tally
    print(f"checks: {tally['allow']} allowed, {tally['deny']} denied")


if __name__ == "__main__":
    main()
