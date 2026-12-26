"""Role-based permission checker with inheritance, denies and an audit trail.

Permissions are dotted paths; a grant may end in '*' to cover everything below.

  role NAME [: PARENT ...]
  grant ROLE PERMISSION
  deny ROLE PERMISSION
  ungrant ROLE PERMISSION
  user NAME
  assign USER ROLE
  unassign USER ROLE
  conflict ROLE ROLE            no user may hold both (directly or inherited)
  check USER PERMISSION
  explain USER PERMISSION
  who PERMISSION
  list USER
  audit [N]
"""

import inspect
import re
import sys
from dataclasses import dataclass, field

NAME = re.compile(r"[a-z][a-z0-9_-]*")
PERMISSION = re.compile(r"[a-z]+(\.[a-z]+)*(\.\*)?|\*")


class AclError(Exception):
    pass


@dataclass(frozen=True)
class Rule:
    pattern: str
    allow: bool

    def covers(self, permission: str) -> bool:
        if self.pattern == "*":
            return True
        if self.pattern.endswith(".*"):
            return permission.startswith(self.pattern[:-1])
        return permission == self.pattern

    @property
    def specificity(self) -> tuple[int, bool]:
        """Longer patterns win; an exact name beats a wildcard of equal depth."""
        parts = self.pattern.split(".")
        exact = parts[-1] != "*"
        return len(parts) - (not exact), exact


@dataclass
class Role:
    name: str
    parents: tuple[str, ...] = ()
    rules: set[Rule] = field(default_factory=set)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    rule: Rule | None = None
    path: tuple[str, ...] = ()

    def reason(self) -> str:
        if self.rule is None:
            return "no matching rule"
        verb = "grant" if self.rule.allow else "deny"
        return f"{verb} {self.rule.pattern} via {' > '.join(self.path)}"


class Policy:
    def __init__(self):
        self.roles: dict[str, Role] = {}
        self.users: dict[str, set[str]] = {}
        self.conflicts: set[frozenset[str]] = set()
        self.log: list[str] = []

    def role(self, name):
        if name not in self.roles:
            raise AclError(f"no role '{name}'")
        return self.roles[name]

    def held_by(self, user):
        if user not in self.users:
            raise AclError(f"no user '{user}'")
        return self.users[user]

    def lineage(self, start):
        """Yield (role, path) for start and every ancestor, nearest first."""
        frontier = [(start, (start,))]
        seen = {start}
        while frontier:
            name, path = frontier.pop(0)
            yield self.roles[name], path
            for parent in self.roles[name].parents:
                if parent not in seen:
                    seen.add(parent)
                    frontier.append((parent, path + (parent,)))

    def effective_roles(self, direct):
        return {role.name for start in direct for role, _ in self.lineage(start)}

    def decide(self, user, permission):
        matches = [
            (rule.specificity, not rule.allow, -len(path), rule.pattern, rule, path)
            for start in sorted(self.held_by(user))
            for role, path in self.lineage(start)
            for rule in role.rules
            if rule.covers(permission)
        ]
        if not matches:
            return Decision(False)
        # Most specific first; at equal specificity a deny wins.
        *_, rule, path = max(matches, key=lambda m: m[:4])
        return Decision(rule.allow, rule, path)

    def violated(self, direct):
        roles = self.effective_roles(direct)
        for pair in sorted(self.conflicts, key=sorted):
            if pair <= roles:
                return sorted(pair)
        return None


COMMANDS = {}


def command(function):
    """Register a handler; its signature defines the accepted arguments."""
    COMMANDS[function.__name__.removeprefix("cmd_")] = (function, inspect.signature(function))
    return function


def valid_name(text):
    if not NAME.fullmatch(text):
        raise AclError(f"invalid name '{text}'")
    return text


def valid_permission(text, wildcard=True):
    if not PERMISSION.fullmatch(text) or (not wildcard and "*" in text):
        raise AclError(f"invalid permission '{text}'")
    return text


@command
def cmd_role(policy, name, *inherits):
    valid_name(name)
    if name in policy.roles:
        raise AclError(f"role '{name}' exists")
    parents = ()
    if inherits:
        if inherits[0] != ":" or len(inherits) < 2:
            raise AclError("parents are written as ': role role'")
        parents = tuple(dict.fromkeys(policy.role(p).name for p in inherits[1:]))
    policy.roles[name] = Role(name, parents)


def add_rule(policy, role_name, permission, allow):
    role = policy.role(role_name)
    rule = Rule(valid_permission(permission), allow)
    if rule in role.rules:
        raise AclError("that rule is already present")
    role.rules.add(rule)
    policy.log.append(f"{'grant' if allow else 'deny'} {role_name} {permission}")


@command
def cmd_grant(policy, role, permission):
    add_rule(policy, role, permission, True)


@command
def cmd_deny(policy, role, permission):
    add_rule(policy, role, permission, False)


@command
def cmd_ungrant(policy, role, permission):
    target = policy.role(role)
    rule = Rule(permission, True)
    if rule not in target.rules:
        raise AclError(f"{role} has no grant of {permission}")
    target.rules.remove(rule)
    policy.log.append(f"ungrant {role} {permission}")


@command
def cmd_user(policy, name):
    if valid_name(name) in policy.users:
        raise AclError(f"user '{name}' exists")
    policy.users[name] = set()


@command
def cmd_assign(policy, user, role):
    held = policy.held_by(user)
    policy.role(role)
    if role in held:
        raise AclError(f"{user} already has {role}")
    if pair := policy.violated(held | {role}):
        policy.log.append(f"refused {user} {role}")
        raise AclError(f"{user} cannot hold both {pair[0]} and {pair[1]}")
    held.add(role)
    policy.log.append(f"assign {user} {role}")


@command
def cmd_unassign(policy, user, role):
    held = policy.held_by(user)
    if role not in held:
        raise AclError(f"{user} is not directly assigned {role}")
    held.remove(role)
    policy.log.append(f"unassign {user} {role}")


@command
def cmd_conflict(policy, first, second):
    pair = frozenset((policy.role(first).name, policy.role(second).name))
    if len(pair) < 2:
        raise AclError("a role cannot conflict with itself")
    policy.conflicts.add(pair)
    for user, held in sorted(policy.users.items()):
        if pair <= policy.effective_roles(held):
            print(f"warning: {user} already holds both {first} and {second}")


@command
def cmd_check(policy, user, permission):
    decision = policy.decide(user, valid_permission(permission, wildcard=False))
    print(f"{'ALLOW' if decision.allowed else 'DENY '} {user} {permission}")


@command
def cmd_explain(policy, user, permission):
    decision = policy.decide(user, valid_permission(permission, wildcard=False))
    outcome = "allowed" if decision.allowed else "denied"
    print(f"{user} is {outcome} {permission}: {decision.reason()}")


@command
def cmd_who(policy, permission):
    valid_permission(permission, wildcard=False)
    names = [u for u in sorted(policy.users) if policy.decide(u, permission).allowed]
    print(f"who {permission}: {' '.join(names) or '(nobody)'}")


@command
def cmd_list(policy, user):
    direct = policy.held_by(user)
    inherited = policy.effective_roles(direct) - direct
    print(f"{user}")
    print(f"  direct:    {', '.join(sorted(direct)) or '-'}")
    print(f"  inherited: {', '.join(sorted(inherited)) or '-'}")
    rules = {rule for name in direct | inherited for rule in policy.roles[name].rules}
    for rule in sorted(rules, key=lambda r: (r.pattern, r.allow)):
        print(f"  {'+' if rule.allow else '-'} {rule.pattern}")


@command
def cmd_audit(policy, count="10"):
    if not count.isdecimal() or int(count) == 0:
        raise AclError(f"'{count}' is not a positive number")
    recent = policy.log[-int(count):]
    first = len(policy.log) - len(recent) + 1
    print(f"audit (last {len(recent)} of {len(policy.log)})")
    for number, entry in enumerate(recent, first):
        print(f"  {number:>3} {entry}")


def dispatch(policy, line):
    verb, *args = line.split()
    if verb not in COMMANDS:
        raise AclError(f"unknown command '{verb}'")
    function, signature = COMMANDS[verb]
    try:
        bound = signature.bind(policy, *args)
    except TypeError:
        usage = " ".join(str(p).upper() for p in list(signature.parameters)[1:])
        raise AclError(f"usage: {verb} {usage}") from None
    function(*bound.args)


def main():
    policy = Policy()
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            dispatch(policy, line)
        except AclError as error:
            print(f"error (line {number}): {error}")


if __name__ == "__main__":
    main()
