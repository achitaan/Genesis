"""vault: a miniature version control system driven by commands on stdin.

Repository holds the state and the version control rules; CommandLine parses
each input line, calls the repository and formats the reply.
"""

import re
import sys
from dataclasses import dataclass, field

NAME_PATTERN = re.compile(r"[a-z0-9./_-]+")
COMMIT_ID_PATTERN = re.compile(r"c[0-9]+")

ADDED, REMOVED, ALTERED = "+", "-", "~"


class VaultError(Exception):
    """A command failure; its text follows "error: " in the output."""


@dataclass(frozen=True)
class Commit:
    number: int
    message: str
    parents: tuple  # of Commit; the first is the branch committed to
    files: dict

    @property
    def id(self):
        return f"c{self.number}"


@dataclass(frozen=True)
class Change:
    kind: str  # ADDED, REMOVED or ALTERED
    path: str
    old: str | None
    new: str | None


@dataclass
class Merge:
    """A merge that stopped on conflicts."""

    branch: str
    other: Commit
    ours: dict
    unresolved: set = field(default_factory=set)


def compare(old_files, new_files):
    """List the changes from one snapshot to another, sorted by path."""
    changes = []
    for path in sorted(old_files.keys() | new_files.keys()):
        old, new = old_files.get(path), new_files.get(path)
        if old == new:
            continue
        kind = ADDED if old is None else REMOVED if new is None else ALTERED
        changes.append(Change(kind, path, old, new))
    return changes


def put(files, path, text):
    """Set a file's text, where None means the file is absent."""
    if text is None:
        files.pop(path, None)
    else:
        files[path] = text


def ancestors(commit):
    """All ancestors of a commit, itself included, highest number first."""
    found = {}
    pending = [commit] if commit else []
    while pending:
        current = pending.pop()
        if current.number not in found:
            found[current.number] = current
            pending.extend(current.parents)
    return [found[number] for number in sorted(found, reverse=True)]


def three_way_merge(base, ours, theirs):
    """Return (merged files, conflicting paths); conflicts keep ours."""
    merged = dict(ours)
    conflicts = set()
    for path in base.keys() | ours.keys() | theirs.keys():
        base_text, our_text, their_text = (
            files.get(path) for files in (base, ours, theirs)
        )
        if our_text == their_text or their_text == base_text:
            continue
        if our_text == base_text:
            put(merged, path, their_text)
        else:
            conflicts.add(path)
    return merged, conflicts


def check_name(name, valid):
    if not valid:
        raise VaultError(f"bad name {name}")


class Repository:
    def __init__(self):
        self.commits = {}  # by id
        self.branches = {"main": None}  # name -> Commit, None before the first
        self.current = "main"
        self.workspace = {}
        self.merge = None

    # State queries

    @property
    def head(self):
        return self.branches[self.current]

    def changes(self):
        return compare(self.head.files if self.head else {}, self.workspace)

    def text_of(self, path):
        if path not in self.workspace:
            raise VaultError(f"no such file {path}")
        return self.workspace[path]

    def revision(self, name):
        commit = self.commits.get(name) or self.branches.get(name)
        if commit is None:
            raise VaultError(f"no such revision {name}")
        return commit

    # Checks

    def require_no_merge(self):
        if self.merge:
            raise VaultError("merge in progress")

    def require_merge(self):
        if not self.merge:
            raise VaultError("no merge in progress")

    def require_branch(self, name):
        if name not in self.branches:
            raise VaultError(f"no such branch {name}")

    def require_clean(self):
        if self.changes():
            raise VaultError("uncommitted changes")

    # Workspace operations

    def write(self, path, text):
        self.require_no_merge()
        check_name(path, NAME_PATTERN.fullmatch(path))
        self.workspace[path] = text

    def remove(self, path):
        self.require_no_merge()
        self.text_of(path)
        del self.workspace[path]

    # History operations

    def commit(self, message):
        """Commit the workspace, completing a merge if one is in progress."""
        if self.merge:
            if self.merge.unresolved:
                raise VaultError("unresolved conflicts")
            parents = (self.head, self.merge.other)
        else:
            if not self.changes():
                raise VaultError("nothing to commit")
            parents = (self.head,) if self.head else ()
        return self.add_commit(message, parents)

    def add_commit(self, message, parents):
        number = len(self.commits) + 1
        commit = Commit(number, message, parents, dict(self.workspace))
        self.commits[commit.id] = commit
        self.branches[self.current] = commit
        self.merge = None
        return commit

    def create_branch(self, name):
        self.require_no_merge()
        valid = NAME_PATTERN.fullmatch(name) and not COMMIT_ID_PATTERN.fullmatch(name)
        check_name(name, valid)
        if name in self.branches:
            raise VaultError(f"branch exists {name}")
        if self.head is None:
            raise VaultError("no commits")
        self.branches[name] = self.head
        return self.head

    def switch(self, name):
        self.require_no_merge()
        self.require_branch(name)
        if name == self.current:
            raise VaultError(f"already on {name}")
        self.require_clean()
        self.current = name
        self.workspace = dict(self.head.files)

    # Merging

    def start_merge(self, name):
        """Merge a branch into the current one.

        Returns "up to date", "fast-forward", "merged" or "conflict".
        """
        self.require_no_merge()
        self.require_branch(name)
        if name == self.current:
            raise VaultError("cannot merge into itself")
        self.require_clean()

        ours, theirs = self.head, self.branches[name]
        our_history = {commit.number for commit in ancestors(ours)}
        if theirs.number in our_history:
            return "up to date"
        # The first commit both share has the highest number, so it is the base.
        base = next(c for c in ancestors(theirs) if c.number in our_history)
        if base is ours:
            self.branches[self.current] = theirs
            self.workspace = dict(theirs.files)
            return "fast-forward"

        self.workspace, conflicts = three_way_merge(
            base.files, ours.files, theirs.files
        )
        if conflicts:
            self.merge = Merge(name, theirs, ours.files, conflicts)
            return "conflict"
        self.add_commit(f"merge {name}", (ours, theirs))
        return "merged"

    def take(self, path, side):
        self.require_merge()
        if side not in ("ours", "theirs"):
            raise VaultError(f"bad side {side}")
        if path not in self.merge.unresolved:
            raise VaultError(f"not in conflict {path}")
        source = self.merge.ours if side == "ours" else self.merge.other.files
        put(self.workspace, path, source.get(path))
        self.merge.unresolved.remove(path)

    def abort(self):
        self.require_merge()
        self.workspace = dict(self.head.files)
        self.merge = None


def split_arguments(text, limit=None):
    """Split at runs of spaces; the argument that reaches the limit keeps the rest."""
    arguments = []
    text = text.strip(" ")
    while text:
        if len(arguments) + 1 == limit:
            arguments.append(text)
            break
        argument, _, text = text.partition(" ")
        arguments.append(argument)
        text = text.lstrip(" ")
    return arguments


class CommandLine:
    """Executes command lines; each handler returns its output lines."""

    def __init__(self):
        self.repository = Repository()
        # name -> (handler, argument count, last argument is rest of line)
        self.commands = {
            "write": (self.write, 2, True),
            "remove": (self.remove, 1, False),
            "show": (self.show, 1, False),
            "commit": (self.commit, 1, True),
            "branch": (self.branch, 1, False),
            "switch": (self.switch, 1, False),
            "merge": (self.merge, 1, False),
            "take": (self.take, 2, False),
            "abort": (self.abort, 0, False),
            "status": (self.status, 0, False),
            "log": (self.log, 0, False),
            "history": (self.history, 1, False),
            "diff": (self.diff, 2, False),
        }

    def execute(self, line):
        """Run one trimmed, non-empty line and return its output lines."""
        try:
            name, _, rest = line.partition(" ")
            if name not in self.commands:
                raise VaultError(f"unknown command {name}")
            handler, count, takes_rest = self.commands[name]
            arguments = split_arguments(rest, count if takes_rest else None)
            if len(arguments) != count:
                raise VaultError("bad arguments")
            return handler(*arguments)
        except VaultError as error:
            return [f"error: {error}"]

    def write(self, path, text):
        self.repository.write(path, text)
        return ["ok"]

    def remove(self, path):
        self.repository.remove(path)
        return ["ok"]

    def show(self, path):
        return [self.repository.text_of(path)]

    def commit(self, message):
        self.repository.commit(message)
        return [self.commit_line()]

    def commit_line(self):
        commit = self.repository.head
        return f"[{commit.id} {self.repository.current}] {commit.message}"

    def branch(self, name):
        commit = self.repository.create_branch(name)
        return [f"branch {name} at {commit.id}"]

    def switch(self, name):
        self.repository.switch(name)
        return [f"on {name}"]

    def merge(self, name):
        outcome = self.repository.start_merge(name)
        if outcome == "conflict":
            paths = sorted(self.repository.merge.unresolved)
            return [f"conflict {path}" for path in paths]
        if outcome == "merged":
            return [self.commit_line()]
        if outcome == "fast-forward":
            return [f"fast-forward to {self.repository.head.id}"]
        return [outcome]

    def take(self, path, side):
        self.repository.take(path, side)
        return ["ok"]

    def abort(self):
        self.repository.abort()
        return ["aborted"]

    def status(self):
        merge = self.repository.merge
        details = []
        if merge:
            details.append(f"merging {merge.branch}")
            details += [f"unresolved {path}" for path in sorted(merge.unresolved)]
        details += [f"{c.kind} {c.path}" for c in self.repository.changes()]
        return [f"on {self.repository.current}"] + (details or ["clean"])

    def log(self):
        lines = []
        for commit in ancestors(self.repository.head):
            line = f"{commit.id} {commit.message}"
            if len(commit.parents) == 2:
                first, second = commit.parents
                line += f" (merge {first.id} {second.id})"
            lines.append(line)
        return lines or ["no commits"]

    def history(self, path):
        lines = []
        for commit in ancestors(self.repository.head):
            old = commit.parents[0].files.get(path) if commit.parents else None
            new = commit.files.get(path)
            if old == new:
                continue
            if new is None:
                lines.append(f"{commit.id} {REMOVED}")
            else:
                kind = ADDED if old is None else ALTERED
                lines.append(f"{commit.id} {kind} {new}")
        return lines or ["no history"]

    def diff(self, old_name, new_name):
        old = self.repository.revision(old_name)
        new = self.repository.revision(new_name)
        lines = []
        for change in compare(old.files, new.files):
            if change.kind == ALTERED:
                text = f"{change.old} -> {change.new}"
            else:
                text = change.new if change.kind == ADDED else change.old
            lines.append(f"{change.kind} {change.path}: {text}")
        return lines or ["no differences"]


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    command_line = CommandLine()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if line:
            for output in command_line.execute(line):
                print(output)


if __name__ == "__main__":
    main()
