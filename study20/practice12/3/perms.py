#!/usr/bin/env python3
"""Role based permission system with inheritance.

    role NAME [extends A,B]          define a role
    inherit ROLE PARENT              add a parent later
    grant ROLE ACTION RESOURCE [when KEY=VALUE]
    deny ROLE ACTION RESOURCE [when KEY=VALUE]
    revoke ROLE ACTION RESOURCE      remove matching grants and denies
    user NAME [ROLE...]
    assign USER ROLE / unassign USER ROLE
    exclusive ROLE ROLE              no user may hold both
    check USER ACTION RESOURCE [KEY=VALUE...]
    explain USER ACTION RESOURCE [KEY=VALUE...]
    show role NAME | show user NAME
    who ACTION RESOURCE
    drop NAME                        delete a role

Resources are paths such as docs/reports/q1; '*' matches one segment and '**'
matches any number. Deny wins over grant at equal or nearer distance.
"""

from __future__ import annotations

import sys
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache


class PermissionSystemError(Exception):
    """An invalid request to the permission system."""


@lru_cache(maxsize=1024)
def match_path(pattern: tuple[str, ...], path: tuple[str, ...]) -> bool:
    if not pattern:
        return not path
    head, rest = pattern[0], pattern[1:]
    if head == "**":
        return any(match_path(rest, path[i:]) for i in range(len(path) + 1))
    return bool(path) and head in ("*", path[0]) and match_path(rest, path[1:])


def split_path(text: str) -> tuple[str, ...]:
    parts = tuple(text.split("/"))
    if not all(parts):
        raise PermissionSystemError(f"malformed resource {text!r}")
    return parts


@dataclass(frozen=True)
class Statement:
    allow: bool
    action: str
    resource: str
    condition: tuple[str, str] | None = None

    def applies(self, action: str, resource: str, context: Mapping[str, str]) -> bool:
        if self.action not in ("*", action):
            return False
        if not match_path(split_path(self.resource), split_path(resource)):
            return False
        if self.condition is None:
            return True
        key, expected = self.condition
        return context.get(key) == expected

    def __str__(self) -> str:
        verb = "grant" if self.allow else "deny"
        suffix = f" when {'='.join(self.condition)}" if self.condition else ""
        return f"{verb} {self.action} {self.resource}{suffix}"


@dataclass
class Role:
    name: str
    parents: list[str] = field(default_factory=list)
    statements: list[Statement] = field(default_factory=list)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    statement: Statement | None = None
    chain: tuple[str, ...] = ()

    @property
    def verdict(self) -> str:
        return "ALLOW" if self.allowed else "DENY"

    @property
    def reason(self) -> str:
        if self.statement is None:
            return "no matching statement"
        return f"{self.statement} via {' -> '.join(self.chain)}"


class Registry:
    def __init__(self) -> None:
        self.roles: dict[str, Role] = {}
        self.users: dict[str, set[str]] = {}
        self.exclusions: set[frozenset[str]] = set()

    def role(self, name: str) -> Role:
        if name not in self.roles:
            raise PermissionSystemError(f"no such role: {name}")
        return self.roles[name]

    def user(self, name: str) -> set[str]:
        if name not in self.users:
            raise PermissionSystemError(f"no such user: {name}")
        return self.users[name]

    def walk(self, starts: Iterable[str]) -> Iterable[tuple[int, tuple[str, ...]]]:
        """Breadth-first over the role graph, yielding (depth, chain)."""
        queue = deque((0, (name,)) for name in sorted(starts))
        visited: set[str] = set()
        while queue:
            depth, chain = queue.popleft()
            name = chain[-1]
            if name in visited:
                continue
            visited.add(name)
            yield depth, chain
            queue.extend((depth + 1, (*chain, p)) for p in self.roles[name].parents)

    def effective_roles(self, starts: Iterable[str]) -> set[str]:
        return {chain[-1] for _, chain in self.walk(starts)}

    def add_role(self, name: str, parents: list[str]) -> None:
        if name in self.roles:
            raise PermissionSystemError(f"role {name} already exists")
        for parent in parents:
            self.role(parent)
        self.roles[name] = Role(name, list(dict.fromkeys(parents)))

    def add_parent(self, name: str, parent: str) -> None:
        role = self.role(name)
        self.role(parent)
        if name in self.effective_roles([parent]):
            raise PermissionSystemError(f"{name} -> {parent} would create a cycle")
        if parent in role.parents:
            raise PermissionSystemError(f"{name} already inherits {parent}")
        role.parents.append(parent)
        try:
            for held in self.users.values():
                self.check_exclusions(held)
        except PermissionSystemError:
            role.parents.remove(parent)
            raise

    def check_exclusions(self, held: Iterable[str]) -> None:
        effective = self.effective_roles(held)
        for pair in self.exclusions:
            if pair <= effective:
                first, second = sorted(pair)
                raise PermissionSystemError(
                    f"{first} and {second} are mutually exclusive")

    def assign(self, user: str, role: str) -> None:
        held = self.user(user)
        self.role(role)
        if role in held:
            raise PermissionSystemError(f"{user} already has {role}")
        self.check_exclusions(held | {role})
        held.add(role)

    def exclude(self, first: str, second: str) -> None:
        self.role(first)
        self.role(second)
        if first == second:
            raise PermissionSystemError("a role cannot exclude itself")
        pair = frozenset((first, second))
        for user, held in self.users.items():
            if pair <= self.effective_roles(held):
                raise PermissionSystemError(f"{user} already holds both roles")
        self.exclusions.add(pair)

    def drop_role(self, name: str) -> None:
        self.role(name)
        children = [r.name for r in self.roles.values() if name in r.parents]
        if children:
            raise PermissionSystemError(f"{name} is inherited by {', '.join(children)}")
        del self.roles[name]
        for held in self.users.values():
            held.discard(name)
        self.exclusions = {pair for pair in self.exclusions if name not in pair}

    def decide(self, user: str, action: str, resource: str,
               context: Mapping[str, str]) -> Decision:
        """The nearest matching statement wins; deny breaks ties."""
        split_path(resource)
        best: tuple[tuple[int, bool], Decision] | None = None
        for depth, chain in self.walk(self.user(user)):
            for statement in self.roles[chain[-1]].statements:
                if not statement.applies(action, resource, context):
                    continue
                rank = (depth, statement.allow)
                if best is None or rank < best[0]:
                    best = rank, Decision(statement.allow, statement, chain)
        return best[1] if best else Decision(False)


def parse_context(words: list[str]) -> dict[str, str]:
    context = {}
    for word in words:
        key, separator, value = word.partition("=")
        if not (key and separator and value):
            raise PermissionSystemError(f"expected KEY=VALUE, got {word!r}")
        context[key] = value
    return context


class Shell:
    """Translate text commands into Registry operations."""

    def __init__(self) -> None:
        self.registry = Registry()

    def run(self, words: list[str]) -> None:
        registry = self.registry
        match words:
            case ["role", name]:
                registry.add_role(name, [])
                print(f"role {name}")
            case ["role", name, "extends", parents]:
                registry.add_role(name, parents.split(","))
                print(f"role {name} extends {parents}")
            case ["inherit", name, parent]:
                registry.add_parent(name, parent)
                print(f"{name} now inherits {parent}")
            case [("grant" | "deny") as verb, name, action, resource, *rest]:
                self.add_statement(verb == "grant", name, action, resource, rest)
            case ["revoke", name, action, resource]:
                self.revoke(name, action, resource)
            case ["user", name, *roles]:
                self.add_user(name, roles)
            case ["assign", user, role]:
                registry.assign(user, role)
                print(f"{user} assigned {role}")
            case ["unassign", user, role]:
                if role not in registry.user(user):
                    raise PermissionSystemError(f"{user} does not have {role}")
                registry.users[user].remove(role)
                print(f"{user} unassigned {role}")
            case ["exclusive", first, second]:
                registry.exclude(first, second)
                print(f"{first} and {second} are now exclusive")
            case [("check" | "explain") as verb, user, action, resource, *rest]:
                decision = registry.decide(user, action, resource,
                                           parse_context(rest))
                detail = f" ({decision.reason})" if verb == "explain" else ""
                print(f"{decision.verdict} {user} {action} {resource}{detail}")
            case ["show", "role", name]:
                self.show_role(name)
            case ["show", "user", name]:
                self.show_user(name)
            case ["who", action, resource]:
                names = [u for u in sorted(registry.users)
                         if registry.decide(u, action, resource, {}).allowed]
                print(f"who {action} {resource}: {', '.join(names) or 'nobody'}")
            case ["drop", name]:
                registry.drop_role(name)
                print(f"dropped {name}")
            case _:
                raise PermissionSystemError(f"cannot understand: {' '.join(words)}")

    def add_statement(self, allow: bool, name: str, action: str,
                      resource: str, rest: list[str]) -> None:
        role = self.registry.role(name)
        split_path(resource)
        condition = None
        match rest:
            case []:
                pass
            case ["when", clause]:
                condition = next(iter(parse_context([clause]).items()))
            case _:
                raise PermissionSystemError("expected 'when KEY=VALUE'")
        statement = Statement(allow, action, resource, condition)
        if statement in role.statements:
            raise PermissionSystemError("statement already present")
        role.statements.append(statement)
        print(f"{name}: {statement}")

    def revoke(self, name: str, action: str, resource: str) -> None:
        role = self.registry.role(name)
        kept = [s for s in role.statements
                if (s.action, s.resource) != (action, resource)]
        removed = len(role.statements) - len(kept)
        if not removed:
            raise PermissionSystemError(f"{name} has nothing on {action} {resource}")
        role.statements = kept
        print(f"revoked {removed} statement(s) from {name}")

    def add_user(self, name: str, roles: list[str]) -> None:
        if name in self.registry.users:
            raise PermissionSystemError(f"user {name} already exists")
        for role in roles:
            self.registry.role(role)
        self.registry.check_exclusions(roles)
        self.registry.users[name] = set(roles)
        print(f"user {name}: {', '.join(roles) or 'no roles'}")

    def show_role(self, name: str) -> None:
        role = self.registry.role(name)
        print(f"role {name} (parents: {', '.join(role.parents) or 'none'})")
        for _, chain in self.registry.walk([name]):
            source = chain[-1]
            for statement in self.registry.roles[source].statements:
                origin = "" if source == name else f"  [from {source}]"
                print(f"  {statement}{origin}")

    def show_user(self, name: str) -> None:
        held = self.registry.user(name)
        inherited = self.registry.effective_roles(held) - held
        print(f"user {name}")
        print(f"  direct: {', '.join(sorted(held)) or '-'}")
        print(f"  inherited: {', '.join(sorted(inherited)) or '-'}")


def main() -> None:
    shell = Shell()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            shell.run(words)
        except PermissionSystemError as error:
            print(f"! line {number}: {error}")


if __name__ == "__main__":
    main()
