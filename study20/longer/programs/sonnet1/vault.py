#!/usr/bin/env python3
"""vault: a miniature version control system driven by one command per line."""

import re
import sys
from dataclasses import dataclass
from typing import Callable

NAME_PATTERN = re.compile(r"[a-z0-9./_-]+")
COMMIT_ID_PATTERN = re.compile(r"c[0-9]+")


class VaultError(Exception):
    """A command failure; the repository is left unchanged."""


@dataclass(frozen=True, eq=False)  # compared and hashed by identity
class Commit:
    number: int
    message: str
    files: dict  # path -> text; never mutated after creation
    parents: tuple

    @property
    def id(self):
        return f"c{self.number}"

    @property
    def first_parent_files(self):
        return self.parents[0].files if self.parents else {}


@dataclass
class Merge:
    name: str
    other: Commit
    unresolved: set


def ancestors(commit):
    """All ancestors of a commit, including itself."""
    found = set()
    pending = [commit] if commit else []
    while pending:
        current = pending.pop()
        if current not in found:
            found.add(current)
            pending.extend(current.parents)
    return found


def differences(old, new):
    """Yield (marker, path) for each path that differs, sorted by path."""
    for path in sorted(old.keys() | new.keys()):
        if path not in old:
            yield "+", path
        elif path not in new:
            yield "-", path
        elif old[path] != new[path]:
            yield "~", path


def three_way_merge(base, ours, theirs):
    """Return (merged files, conflicting paths); conflicts keep our version."""
    merged, conflicts = {}, []
    for path in sorted(base.keys() | ours.keys() | theirs.keys()):
        original, mine, other = base.get(path), ours.get(path), theirs.get(path)
        if mine == other or other == original:
            result = mine
        elif mine == original:
            result = other
        else:
            result = mine
            conflicts.append(path)
        if result is not None:
            merged[path] = result
    return merged, conflicts


class Repository:
    def __init__(self):
        self.workspace = {}
        self.commits = []
        self.branches = {"main": None}
        self.current = "main"
        self.merging = None

    # -- helpers -------------------------------------------------------

    @property
    def head(self):
        return self.branches[self.current]

    @property
    def head_files(self):
        return self.head.files if self.head else {}

    def require_clean(self):
        if self.workspace != self.head_files:
            raise VaultError("uncommitted changes")

    def require_branch(self, name):
        if name not in self.branches:
            raise VaultError(f"no such branch {name}")

    def require_file(self, path):
        if path not in self.workspace:
            raise VaultError(f"no such file {path}")

    def require_merge(self):
        if self.merging is None:
            raise VaultError("no merge in progress")

    def create_commit(self, message, parents):
        commit = Commit(len(self.commits) + 1, message, dict(self.workspace), parents)
        self.commits.append(commit)
        self.branches[self.current] = commit
        return [f"[{commit.id} {self.current}] {message}"]

    def history_order(self):
        return sorted(ancestors(self.head), key=lambda c: c.number, reverse=True)

    def resolve_revision(self, revision):
        if self.branches.get(revision):
            return self.branches[revision]
        if COMMIT_ID_PATTERN.fullmatch(revision):
            for commit in self.commits:
                if commit.id == revision:
                    return commit
        raise VaultError(f"no such revision {revision}")

    # -- commands: each returns a list of output lines ------------------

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
            parents = (self.head, self.merging.other)
            self.merging = None
        else:
            if self.workspace == self.head_files:
                raise VaultError("nothing to commit")
            parents = (self.head,) if self.head else ()
        return self.create_commit(message, parents)

    def branch(self, name):
        if not NAME_PATTERN.fullmatch(name) or COMMIT_ID_PATTERN.fullmatch(name):
            raise VaultError(f"bad name {name}")
        if name in self.branches:
            raise VaultError(f"branch exists {name}")
        if self.head is None:
            raise VaultError("no commits")
        self.branches[name] = self.head
        return [f"branch {name} at {self.head.id}"]

    def switch(self, name):
        self.require_branch(name)
        if name == self.current:
            raise VaultError(f"already on {name}")
        self.require_clean()
        self.current = name
        self.workspace = dict(self.head_files)
        return [f"on {name}"]

    def merge(self, name):
        self.require_branch(name)
        if name == self.current:
            raise VaultError("cannot merge into itself")
        self.require_clean()
        ours, theirs = self.head, self.branches[name]
        our_history, their_history = ancestors(ours), ancestors(theirs)
        if theirs is None or theirs in our_history:
            return ["up to date"]
        if ours is None or ours in their_history:
            self.branches[self.current] = theirs
            self.workspace = dict(theirs.files)
            return [f"fast-forward to {theirs.id}"]

        common = our_history & their_history
        base = max(common, key=lambda c: c.number, default=None)
        self.workspace, conflicts = three_way_merge(
            base.files if base else {}, ours.files, theirs.files
        )
        if not conflicts:
            return self.create_commit(f"merge {name}", (ours, theirs))
        self.merging = Merge(name, theirs, set(conflicts))
        return [f"conflict {path}" for path in conflicts]

    def take(self, path, side):
        self.require_merge()
        if side not in ("ours", "theirs"):
            raise VaultError(f"bad side {side}")
        if path not in self.merging.unresolved:
            raise VaultError(f"not in conflict {path}")
        files = self.head_files if side == "ours" else self.merging.other.files
        if path in files:
            self.workspace[path] = files[path]
        else:
            self.workspace.pop(path, None)
        self.merging.unresolved.remove(path)
        return ["ok"]

    def abort(self):
        self.require_merge()
        self.workspace = dict(self.head_files)
        self.merging = None
        return ["aborted"]

    def status(self):
        lines = [f"on {self.current}"]
        if self.merging:
            lines.append(f"merging {self.merging.name}")
            lines += [f"unresolved {p}" for p in sorted(self.merging.unresolved)]
        changes = [
            f"{marker} {path}"
            for marker, path in differences(self.head_files, self.workspace)
        ]
        if not changes and not self.merging:
            return lines + ["clean"]
        return lines + changes

    def log(self):
        lines = []
        for commit in self.history_order():
            line = f"{commit.id} {commit.message}"
            if len(commit.parents) == 2:
                first, second = commit.parents
                line += f" (merge {first.id} {second.id})"
            lines.append(line)
        return lines or ["no commits"]

    def history(self, path):
        lines = []
        for commit in self.history_order():
            before = commit.first_parent_files.get(path)
            after = commit.files.get(path)
            if before == after:
                continue
            if after is None:
                lines.append(f"{commit.id} -")
            else:
                marker = "+" if before is None else "~"
                lines.append(f"{commit.id} {marker} {after}")
        return lines or ["no history"]

    def diff(self, old_revision, new_revision):
        old = self.resolve_revision(old_revision).files
        new = self.resolve_revision(new_revision).files
        lines = []
        for marker, path in differences(old, new):
            if marker == "~":
                lines.append(f"~ {path}: {old[path]} -> {new[path]}")
            else:
                text = new[path] if marker == "+" else old[path]
                lines.append(f"{marker} {path}: {text}")
        return lines or ["no differences"]


@dataclass(frozen=True)
class Command:
    handler: Callable
    arity: int
    takes_rest: bool = False  # the last argument is the rest of the line
    blocked_by_merge: bool = False

    def parse_arguments(self, text):
        """Split the argument text, or return None if the count is wrong."""
        arguments = []
        while text:
            if self.takes_rest and len(arguments) == self.arity - 1:
                arguments.append(text)
                break
            word, _, text = text.partition(" ")
            arguments.append(word)
            text = text.lstrip(" ")
        return arguments if len(arguments) == self.arity else None


COMMANDS = {
    "write": Command(Repository.write, 2, takes_rest=True, blocked_by_merge=True),
    "remove": Command(Repository.remove, 1, blocked_by_merge=True),
    "show": Command(Repository.show, 1),
    "commit": Command(Repository.commit, 1, takes_rest=True),
    "branch": Command(Repository.branch, 1, blocked_by_merge=True),
    "switch": Command(Repository.switch, 1, blocked_by_merge=True),
    "merge": Command(Repository.merge, 1, blocked_by_merge=True),
    "take": Command(Repository.take, 2),
    "abort": Command(Repository.abort, 0),
    "status": Command(Repository.status, 0),
    "log": Command(Repository.log, 0),
    "history": Command(Repository.history, 1),
    "diff": Command(Repository.diff, 2),
}


def execute(repository, line):
    name, _, rest = line.partition(" ")
    command = COMMANDS.get(name)
    if command is None:
        raise VaultError(f"unknown command {name}")
    arguments = command.parse_arguments(rest.lstrip(" "))
    if arguments is None:
        raise VaultError("bad arguments")
    if command.blocked_by_merge and repository.merging:
        raise VaultError("merge in progress")
    return command.handler(repository, *arguments)


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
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
