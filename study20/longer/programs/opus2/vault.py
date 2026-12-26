"""Vault: a miniature version control system driven by commands on stdin."""

import re
import sys
from dataclasses import dataclass, field

PATH_PATTERN = re.compile(r"[a-z0-9./_-]+")
COMMIT_ID_PATTERN = re.compile(r"c[0-9]+")


class VaultError(Exception):
    """A command failed; the message is shown to the user."""


# --- Snapshots ------------------------------------------------------------
# A snapshot is a dict from path to text. Snapshots held by commits are never
# modified; the workspace is always a separate copy.


@dataclass(frozen=True)
class Change:
    """A difference at one path; None stands for an absent file."""

    path: str
    old: str | None
    new: str | None

    @property
    def symbol(self):
        if self.old is None:
            return "+"
        if self.new is None:
            return "-"
        return "~"


def compare(old, new):
    """Return the changes from one snapshot to another, sorted by path."""
    return [
        Change(path, old.get(path), new.get(path))
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path)
    ]


def set_file(files, path, text):
    """Store `text` at `path`, or remove the file if `text` is None."""
    if text is None:
        files.pop(path, None)
    else:
        files[path] = text


def merge_snapshots(base, ours, theirs):
    """Three-way merge. Return (files, sorted conflicting paths).

    Conflicting paths keep our version.
    """
    files = dict(ours)
    conflicts = []
    for change in compare(ours, theirs):
        base_text = base.get(change.path)
        if change.new == base_text:
            continue
        if change.old == base_text:
            set_file(files, change.path, change.new)
        else:
            conflicts.append(change.path)
    return files, conflicts


# --- Repository -----------------------------------------------------------


@dataclass(frozen=True, eq=False)
class Commit:
    number: int
    message: str
    parents: tuple
    files: dict

    @property
    def id(self):
        return f"c{self.number}"

    def ancestors(self):
        """Return this commit and all it descends from, highest number first."""
        found = {self.number: self}
        pending = [self]
        while pending:
            for parent in pending.pop().parents:
                if parent.number not in found:
                    found[parent.number] = parent
                    pending.append(parent)
        return [found[number] for number in sorted(found, reverse=True)]


@dataclass
class Merge:
    """A merge that stopped because of conflicts."""

    branch: str
    commit: Commit
    unresolved: set


@dataclass
class Repository:
    workspace: dict = field(default_factory=dict)
    commits: list = field(default_factory=list)
    branches: dict = field(default_factory=lambda: {"main": None})
    current_branch: str = "main"
    merge: Merge | None = None

    @property
    def head(self):
        """The current branch's commit, or None before the first commit."""
        return self.branches[self.current_branch]

    @property
    def head_files(self):
        return self.head.files if self.head else {}

    def history(self):
        return self.head.ancestors() if self.head else []

    def changes(self):
        return compare(self.head_files, self.workspace)

    def add_commit(self, message, merged=None):
        """Commit the workspace; `merged` is the second parent, if any."""
        parents = tuple(parent for parent in (self.head, merged) if parent)
        commit = Commit(
            len(self.commits) + 1, message, parents, dict(self.workspace)
        )
        self.commits.append(commit)
        self.branches[self.current_branch] = commit
        return commit

    def restore_head(self):
        """Make the workspace equal to the current commit."""
        self.workspace = dict(self.head_files)

    def find_revision(self, name):
        """Return the commit for a branch name or commit id."""
        commit = self.branches.get(name)
        if commit is None and COMMIT_ID_PATTERN.fullmatch(name):
            commit = next((c for c in self.commits if c.id == name), None)
        if commit is None:
            raise VaultError(f"no such revision {name}")
        return commit


# --- Commands -------------------------------------------------------------
# Each command takes the repository and its arguments, and returns the lines
# to print. It raises VaultError before changing anything.


def require_file(repo, path):
    if path not in repo.workspace:
        raise VaultError(f"no such file {path}")


def require_branch(repo, name):
    if name not in repo.branches:
        raise VaultError(f"no such branch {name}")


def require_no_changes(repo):
    if repo.changes():
        raise VaultError("uncommitted changes")


def require_merge(repo):
    if repo.merge is None:
        raise VaultError("no merge in progress")


def commit_line(repo, commit):
    return f"[{commit.id} {repo.current_branch}] {commit.message}"


def write_command(repo, path, text):
    if not PATH_PATTERN.fullmatch(path):
        raise VaultError(f"bad name {path}")
    repo.workspace[path] = text
    return ["ok"]


def remove_command(repo, path):
    require_file(repo, path)
    del repo.workspace[path]
    return ["ok"]


def show_command(repo, path):
    require_file(repo, path)
    return [repo.workspace[path]]


def commit_command(repo, message):
    if repo.merge is None:
        if not repo.changes():
            raise VaultError("nothing to commit")
        commit = repo.add_commit(message)
    else:
        if repo.merge.unresolved:
            raise VaultError("unresolved conflicts")
        commit = repo.add_commit(message, merged=repo.merge.commit)
        repo.merge = None
    return [commit_line(repo, commit)]


def branch_command(repo, name):
    if not PATH_PATTERN.fullmatch(name) or COMMIT_ID_PATTERN.fullmatch(name):
        raise VaultError(f"bad name {name}")
    if name in repo.branches:
        raise VaultError(f"branch exists {name}")
    if repo.head is None:
        raise VaultError("no commits")
    repo.branches[name] = repo.head
    return [f"branch {name} at {repo.head.id}"]


def switch_command(repo, name):
    require_branch(repo, name)
    if name == repo.current_branch:
        raise VaultError(f"already on {name}")
    require_no_changes(repo)
    repo.current_branch = name
    repo.restore_head()
    return [f"on {name}"]


def merge_command(repo, name):
    require_branch(repo, name)
    if name == repo.current_branch:
        raise VaultError("cannot merge into itself")
    require_no_changes(repo)

    # A second branch can only exist once there are commits, so both branches
    # have one here, and all commits descend from c1.
    ours, theirs = repo.head, repo.branches[name]
    our_ancestors = set(ours.ancestors())
    base = next(c for c in theirs.ancestors() if c in our_ancestors)
    if base is theirs:
        return ["up to date"]
    if base is ours:
        repo.branches[repo.current_branch] = theirs
        repo.restore_head()
        return [f"fast-forward to {theirs.id}"]

    repo.workspace, conflicts = merge_snapshots(base.files, ours.files, theirs.files)
    if conflicts:
        repo.merge = Merge(name, theirs, set(conflicts))
        return [f"conflict {path}" for path in conflicts]
    return [commit_line(repo, repo.add_commit(f"merge {name}", merged=theirs))]


def take_command(repo, path, side):
    require_merge(repo)
    if side not in ("ours", "theirs"):
        raise VaultError(f"bad side {side}")
    if path not in repo.merge.unresolved:
        raise VaultError(f"not in conflict {path}")
    source = repo.head if side == "ours" else repo.merge.commit
    set_file(repo.workspace, path, source.files.get(path))
    repo.merge.unresolved.remove(path)
    return ["ok"]


def abort_command(repo):
    require_merge(repo)
    repo.merge = None
    repo.restore_head()
    return ["aborted"]


def status_command(repo):
    lines = [f"on {repo.current_branch}"]
    changes = repo.changes()
    if repo.merge:
        lines.append(f"merging {repo.merge.branch}")
        lines += [f"unresolved {path}" for path in sorted(repo.merge.unresolved)]
    elif not changes:
        lines.append("clean")
    lines += [f"{change.symbol} {change.path}" for change in changes]
    return lines


def log_command(repo):
    lines = []
    for commit in repo.history():
        line = f"{commit.id} {commit.message}"
        if len(commit.parents) == 2:
            first, second = commit.parents
            line += f" (merge {first.id} {second.id})"
        lines.append(line)
    return lines or ["no commits"]


def history_command(repo, path):
    lines = []
    for commit in repo.history():
        previous = commit.parents[0].files if commit.parents else {}
        change = Change(path, previous.get(path), commit.files.get(path))
        if change.old == change.new:
            continue
        line = f"{commit.id} {change.symbol}"
        if change.new is not None:
            line += f" {change.new}"
        lines.append(line)
    return lines or ["no history"]


def diff_command(repo, old_name, new_name):
    old = repo.find_revision(old_name)
    new = repo.find_revision(new_name)
    lines = []
    for change in compare(old.files, new.files):
        texts = [text for text in (change.old, change.new) if text is not None]
        lines.append(f"{change.symbol} {change.path}: {' -> '.join(texts)}")
    return lines or ["no differences"]


# --- Command dispatch -----------------------------------------------------


@dataclass(frozen=True)
class Command:
    run: object
    arity: int
    takes_text: bool = False  # the last argument is the rest of the line
    during_merge: bool = True

    def parse_arguments(self, rest):
        arguments = []
        while rest:
            if self.takes_text and len(arguments) == self.arity - 1:
                arguments.append(rest)
                break
            word, _, rest = rest.partition(" ")
            arguments.append(word)
            rest = rest.lstrip(" ")
        if len(arguments) != self.arity:
            raise VaultError("bad arguments")
        return arguments


COMMANDS = {
    "write": Command(write_command, 2, takes_text=True, during_merge=False),
    "remove": Command(remove_command, 1, during_merge=False),
    "show": Command(show_command, 1),
    "commit": Command(commit_command, 1, takes_text=True),
    "branch": Command(branch_command, 1, during_merge=False),
    "switch": Command(switch_command, 1, during_merge=False),
    "merge": Command(merge_command, 1, during_merge=False),
    "take": Command(take_command, 2),
    "abort": Command(abort_command, 0),
    "status": Command(status_command, 0),
    "log": Command(log_command, 0),
    "history": Command(history_command, 1),
    "diff": Command(diff_command, 2),
}


def execute(repo, line):
    """Run one non-blank, trimmed command line and return its output lines."""
    name, _, rest = line.partition(" ")
    command = COMMANDS.get(name)
    if command is None:
        raise VaultError(f"unknown command {name}")
    arguments = command.parse_arguments(rest.lstrip(" "))
    if repo.merge and not command.during_merge:
        raise VaultError("merge in progress")
    return command.run(repo, *arguments)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    repo = Repository()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            output = execute(repo, line)
        except VaultError as error:
            output = [f"error: {error}"]
        print("\n".join(output))


if __name__ == "__main__":
    main()
