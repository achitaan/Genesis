#!/usr/bin/env python3
"""vault: a miniature version control system driven by one command per line.

A snapshot is a dict mapping path -> one-line text. Repository implements the
commands; each returns its output lines or raises VaultError before changing
anything.
"""
import re
import sys
from dataclasses import dataclass

NAME_PATTERN = re.compile(r"[a-z0-9./_-]+")
COMMIT_ID_PATTERN = re.compile(r"c[0-9]+")


class VaultError(Exception):
    pass


@dataclass(frozen=True)
class Commit:
    number: int
    message: str
    parents: tuple  # parent commit numbers, first parent first
    snapshot: dict  # never mutated after creation

    @property
    def id(self):
        return f"c{self.number}"


@dataclass
class Merge:
    """State of a merge that stopped on conflicts."""
    name: str
    theirs: Commit
    unresolved: set


def changed_paths(old, new):
    """Return sorted (path, old_text, new_text); None means absent."""
    return [(path, old.get(path), new.get(path))
            for path in sorted(old.keys() | new.keys())
            if old.get(path) != new.get(path)]


def change_mark(old, new):
    if old is None:
        return "+"
    return "-" if new is None else "~"


def merge_snapshots(base, ours, theirs):
    """Three-way merge. Conflicting paths keep our value."""
    result, conflicts = {}, []
    for path in sorted(base.keys() | ours.keys() | theirs.keys()):
        old, mine, other = base.get(path), ours.get(path), theirs.get(path)
        value = mine
        if mine != other and other != old:
            if mine == old:
                value = other
            else:
                conflicts.append(path)
        if value is not None:
            result[path] = value
    return result, conflicts


class Repository:
    def __init__(self):
        self.commits = {}  # number -> Commit
        self.branches = {"main": None}  # name -> commit number or None
        self.current = "main"
        self.workspace = {}
        self.merging = None

    # -- helpers

    @property
    def head(self):
        return self.commits.get(self.branches[self.current])

    def head_snapshot(self):
        head = self.head
        return head.snapshot if head else {}

    def is_dirty(self):
        return self.workspace != self.head_snapshot()

    def ancestors(self, number):
        """All ancestors of a commit, including itself."""
        seen = set()
        pending = [] if number is None else [number]
        while pending:
            item = pending.pop()
            if item not in seen:
                seen.add(item)
                pending.extend(self.commits[item].parents)
        return seen

    def history_of_head(self):
        numbers = self.ancestors(self.branches[self.current])
        return [self.commits[n] for n in sorted(numbers, reverse=True)]

    def make_commit(self, message, extra_parent=None):
        parents = tuple(p for p in (self.branches[self.current], extra_parent)
                        if p is not None)
        number = len(self.commits) + 1
        commit = Commit(number, message, parents, dict(self.workspace))
        self.commits[number] = commit
        self.branches[self.current] = number
        return f"[{commit.id} {self.current}] {message}"

    def require_file(self, path):
        if path not in self.workspace:
            raise VaultError(f"no such file {path}")

    def require_branch(self, name):
        if name not in self.branches:
            raise VaultError(f"no such branch {name}")

    def require_clean(self):
        if self.is_dirty():
            raise VaultError("uncommitted changes")

    def resolve_revision(self, name):
        number = self.branches.get(name)
        if number is not None:
            return self.commits[number]
        for commit in self.commits.values():
            if commit.id == name:
                return commit
        raise VaultError(f"no such revision {name}")

    # -- commands

    def write(self, path, text):
        if not NAME_PATTERN.fullmatch(path):
            raise VaultError(f"bad name {path}")
        self.workspace[path] = text
        return ["ok"]

    def remove(self, path):
        self.require_file(path)
        del self.workspace[path]
        return ["ok"]

    def show(self, path):
        self.require_file(path)
        return [self.workspace[path]]

    def commit(self, message):
        if self.merging:
            if self.merging.unresolved:
                raise VaultError("unresolved conflicts")
            theirs = self.merging.theirs.number
            self.merging = None
            return [self.make_commit(message, theirs)]
        if not self.is_dirty():
            raise VaultError("nothing to commit")
        return [self.make_commit(message)]

    def branch(self, name):
        if not NAME_PATTERN.fullmatch(name) or COMMIT_ID_PATTERN.fullmatch(name):
            raise VaultError(f"bad name {name}")
        if name in self.branches:
            raise VaultError(f"branch exists {name}")
        if not self.head:
            raise VaultError("no commits")
        self.branches[name] = self.head.number
        return [f"branch {name} at {self.head.id}"]

    def switch(self, name):
        self.require_branch(name)
        if name == self.current:
            raise VaultError(f"already on {name}")
        self.require_clean()
        self.current = name
        self.workspace = dict(self.head_snapshot())
        return [f"on {name}"]

    def merge(self, name):
        self.require_branch(name)
        if name == self.current:
            raise VaultError("cannot merge into itself")
        self.require_clean()
        ours = self.branches[self.current]
        theirs = self.branches[name]
        our_history = self.ancestors(ours)
        their_history = self.ancestors(theirs)
        if theirs is None or theirs in our_history:
            return ["up to date"]
        target = self.commits[theirs]
        if ours is None or ours in their_history:
            self.branches[self.current] = theirs
            self.workspace = dict(target.snapshot)
            return [f"fast-forward to {target.id}"]
        common = our_history & their_history
        base = self.commits[max(common)].snapshot if common else {}
        self.workspace, conflicts = merge_snapshots(
            base, self.head_snapshot(), target.snapshot)
        if not conflicts:
            return [self.make_commit(f"merge {name}", theirs)]
        self.merging = Merge(name, target, set(conflicts))
        return [f"conflict {path}" for path in conflicts]

    def take(self, path, side):
        if not self.merging:
            raise VaultError("no merge in progress")
        if side not in ("ours", "theirs"):
            raise VaultError(f"bad side {side}")
        if path not in self.merging.unresolved:
            raise VaultError(f"not in conflict {path}")
        source = (self.head_snapshot() if side == "ours"
                  else self.merging.theirs.snapshot)
        if path in source:
            self.workspace[path] = source[path]
        else:
            self.workspace.pop(path, None)
        self.merging.unresolved.remove(path)
        return ["ok"]

    def abort(self):
        if not self.merging:
            raise VaultError("no merge in progress")
        self.workspace = dict(self.head_snapshot())
        self.merging = None
        return ["aborted"]

    def status(self):
        lines = [f"on {self.current}"]
        if self.merging:
            lines.append(f"merging {self.merging.name}")
            lines += [f"unresolved {p}" for p in sorted(self.merging.unresolved)]
        changes = changed_paths(self.head_snapshot(), self.workspace)
        lines += [f"{change_mark(old, new)} {path}"
                  for path, old, new in changes]
        if not self.merging and not changes:
            lines.append("clean")
        return lines

    def log(self):
        lines = []
        for commit in self.history_of_head():
            line = f"{commit.id} {commit.message}"
            if len(commit.parents) == 2:
                first, second = commit.parents
                line += f" (merge c{first} c{second})"
            lines.append(line)
        return lines or ["no commits"]

    def history(self, path):
        lines = []
        for commit in self.history_of_head():
            parent = (self.commits[commit.parents[0]].snapshot
                      if commit.parents else {})
            old, new = parent.get(path), commit.snapshot.get(path)
            if old == new:
                continue
            line = f"{commit.id} {change_mark(old, new)}"
            lines.append(line if new is None else f"{line} {new}")
        return lines or ["no history"]

    def diff(self, first, second):
        old_snapshot = self.resolve_revision(first).snapshot
        new_snapshot = self.resolve_revision(second).snapshot
        lines = []
        for path, old, new in changed_paths(old_snapshot, new_snapshot):
            if old is None:
                lines.append(f"+ {path}: {new}")
            elif new is None:
                lines.append(f"- {path}: {old}")
            else:
                lines.append(f"~ {path}: {old} -> {new}")
        return lines or ["no differences"]


@dataclass(frozen=True)
class CommandSpec:
    arity: int
    rest_of_line: bool = False  # last argument takes the remaining text
    blocked_by_merge: bool = False


COMMANDS = {
    "write": CommandSpec(2, rest_of_line=True, blocked_by_merge=True),
    "remove": CommandSpec(1, blocked_by_merge=True),
    "show": CommandSpec(1),
    "commit": CommandSpec(1, rest_of_line=True),
    "branch": CommandSpec(1, blocked_by_merge=True),
    "switch": CommandSpec(1, blocked_by_merge=True),
    "merge": CommandSpec(1, blocked_by_merge=True),
    "take": CommandSpec(2),
    "abort": CommandSpec(0),
    "status": CommandSpec(0),
    "log": CommandSpec(0),
    "history": CommandSpec(1),
    "diff": CommandSpec(2),
}


def split_arguments(text, spec):
    limit = spec.arity - 1 if spec.rest_of_line else 0
    if spec.rest_of_line and limit == 0:
        return [text] if text else []
    return re.split(" +", text, maxsplit=limit) if text else []


def execute(repository, line):
    command, _, rest = line.partition(" ")
    spec = COMMANDS.get(command)
    if spec is None:
        raise VaultError(f"unknown command {command}")
    args = split_arguments(rest.lstrip(" "), spec)
    if len(args) != spec.arity:
        raise VaultError("bad arguments")
    if spec.blocked_by_merge and repository.merging:
        raise VaultError("merge in progress")
    return getattr(repository, command)(*args)


def main():
    repository = Repository()
    for raw_line in sys.stdin.read().split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        try:
            output = execute(repository, line)
        except VaultError as error:
            output = [f"error: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
