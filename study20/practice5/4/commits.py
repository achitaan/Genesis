#!/usr/bin/env python3
"""A toy version history: commits, branches, merges and the questions asked of them.

Commands:
    commit MESSAGE              snapshot the working files on the current branch
    write PATH CONTENT...       create or replace a working file
    rm PATH                     delete a working file
    branch NAME                 create a branch at HEAD
    switch NAME                 change branch (needs a clean tree)
    merge NAME                  merge another branch into this one
    log [NAME]                  history, newest first
    status                      uncommitted changes
    show ID                     what one commit changed
    blame PATH                  which commit last changed a file
    base A B                    nearest common ancestor of two branches
    tag NAME [ID]               name a commit
    branches
"""

import hashlib
import sys
from collections import deque
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

Tree = Mapping[str, str]


class HistoryError(Exception):
    pass


@dataclass(frozen=True)
class Commit:
    number: int
    message: str
    parents: tuple["Commit", ...]
    tree: Tree = field(repr=False)

    @property
    def ident(self) -> str:
        seed = f"{self.number}:{self.message}:{sorted(self.tree.items())}"
        return hashlib.sha1(seed.encode()).hexdigest()[:7]

    def ancestors(self):
        """This commit and everything reachable from it, newest first."""
        seen = {self.number: self}
        queue = deque([self])
        while queue:
            for parent in queue.popleft().parents:
                if parent.number not in seen:
                    seen[parent.number] = parent
                    queue.append(parent)
        return [seen[n] for n in sorted(seen, reverse=True)]


def changes(old: Tree, new: Tree) -> list[tuple[str, str]]:
    result = []
    for path in sorted(old.keys() | new.keys()):
        if path not in old:
            result.append(("added", path))
        elif path not in new:
            result.append(("deleted", path))
        elif old[path] != new[path]:
            result.append(("modified", path))
    return result


def common_ancestor(left: Commit, right: Commit) -> Commit:
    reachable = {c.number for c in left.ancestors()}
    # Numbers only grow, so the first shared one is the closest.
    return next(c for c in right.ancestors() if c.number in reachable)


def merge_trees(base: Tree, ours: Tree, theirs: Tree) -> tuple[dict[str, str], list[str]]:
    merged: dict[str, str] = {}
    conflicts = []
    for path in sorted(base.keys() | ours.keys() | theirs.keys()):
        original, mine, other = base.get(path), ours.get(path), theirs.get(path)
        if mine == other or other == original:
            winner = mine
        elif mine == original:
            winner = other
        else:
            conflicts.append(path)
            winner = f"<{mine or 'deleted'}|{other or 'deleted'}>"
        if winner is not None:
            merged[path] = winner
    return merged, conflicts


class Repository:
    def __init__(self) -> None:
        root = Commit(0, "start", (), MappingProxyType({}))
        self.commits = [root]
        self.branches = {"main": root}
        self.tags: dict[str, Commit] = {}
        self.current = "main"
        self.work: dict[str, str] = {}

    @property
    def head(self) -> Commit:
        return self.branches[self.current]

    def branch_tip(self, name: str) -> Commit:
        if name not in self.branches:
            raise HistoryError(f"no branch named {name}")
        return self.branches[name]

    def resolve(self, ref: str) -> Commit:
        if ref in self.branches:
            return self.branches[ref]
        if ref in self.tags:
            return self.tags[ref]
        found = [c for c in self.commits if c.ident.startswith(ref)]
        if len(ref) < 4 or not found:
            raise HistoryError(f"unknown revision {ref}")
        if len(found) > 1:
            raise HistoryError(f"revision {ref} is ambiguous")
        return found[0]

    def require_clean(self) -> None:
        if changes(self.head.tree, self.work):
            raise HistoryError("commit your changes first")

    def record(self, message: str, parents: tuple[Commit, ...]) -> Commit:
        snapshot = MappingProxyType(dict(self.work))
        commit = Commit(len(self.commits), message, parents, snapshot)
        self.commits.append(commit)
        self.branches[self.current] = commit
        return commit

    def commit(self, message: str) -> str:
        if not message:
            raise HistoryError("a commit needs a message")
        if not changes(self.head.tree, self.work):
            raise HistoryError("nothing to commit")
        made = self.record(message, (self.head,))
        return f"[{self.current} {made.ident}] {message}"

    def write(self, path: str, content: str) -> None:
        self.work[path] = content

    def remove(self, path: str) -> None:
        if self.work.pop(path, None) is None:
            raise HistoryError(f"no file {path}")

    def create_branch(self, name: str) -> str:
        if name in self.branches:
            raise HistoryError(f"branch {name} already exists")
        self.branches[name] = self.head
        return f"branch {name} at {self.head.ident}"

    def switch(self, name: str) -> str:
        target = self.branch_tip(name)
        self.require_clean()
        self.current = name
        self.work = dict(target.tree)
        return f"on {name}"

    def merge(self, name: str) -> list[str]:
        other = self.branch_tip(name)
        self.require_clean()
        base = common_ancestor(self.head, other)
        if base == other:
            return ["already up to date"]
        if base == self.head:
            self.branches[self.current] = other
            self.work = dict(other.tree)
            return [f"fast-forward to {other.ident}"]
        self.work, conflicts = merge_trees(base.tree, self.head.tree, other.tree)
        made = self.record(f"merge {name} into {self.current}", (self.head, other))
        report = [f"merged {name} as {made.ident}"]
        return report + [f"  conflict in {path}" for path in conflicts]

    def log(self, ref: str | None = None) -> list[str]:
        start = self.resolve(ref) if ref else self.head
        lines = []
        for commit in start.ancestors():
            labels = [n for n, c in self.branches.items() if c is commit]
            labels += [f"tag: {n}" for n, c in self.tags.items() if c is commit]
            suffix = f" ({', '.join(labels)})" if labels else ""
            joined = " (merge)" if len(commit.parents) > 1 else ""
            lines.append(f"{commit.ident} {commit.message}{joined}{suffix}")
        return lines

    def status(self) -> list[str]:
        pending = changes(self.head.tree, self.work)
        header = f"on branch {self.current}"
        if not pending:
            return [header, "  clean"]
        return [header] + [f"  {kind}: {path}" for kind, path in pending]

    def show(self, ref: str) -> list[str]:
        commit = self.resolve(ref)
        previous = commit.parents[0].tree if commit.parents else {}
        lines = [f"commit {commit.ident}: {commit.message}"]
        for kind, path in changes(previous, commit.tree):
            value = f" = {commit.tree[path]}" if path in commit.tree else ""
            lines.append(f"  {kind} {path}{value}")
        return lines

    def blame(self, path: str) -> str:
        if path not in self.head.tree:
            raise HistoryError(f"{path} is not committed on {self.current}")
        commit = self.head
        value = commit.tree[path]
        # Walk back while some parent already had this exact content.
        while older := [p for p in commit.parents if p.tree.get(path) == value]:
            commit = older[0]
        return f"{path}: {commit.ident} {commit.message}"

    def base(self, left: str, right: str) -> str:
        found = common_ancestor(self.resolve(left), self.resolve(right))
        return f"base of {left} and {right}: {found.ident} {found.message}"

    def tag(self, name: str, ref: str | None = None) -> str:
        if name in self.tags or name in self.branches:
            raise HistoryError(f"name {name} is taken")
        self.tags[name] = self.resolve(ref) if ref else self.head
        return f"tagged {self.tags[name].ident} as {name}"

    def list_branches(self) -> list[str]:
        return [
            f"{'*' if name == self.current else ' '} {name} {tip.ident}"
            for name, tip in sorted(self.branches.items())
        ]

    def dispatch(self, line: str) -> str | list[str] | None:
        verb, _, rest = line.partition(" ")
        rest = rest.strip()
        match [verb, *rest.split()]:
            case ["commit", *_]:
                return self.commit(rest)
            case ["write", path, _, *_]:
                return self.write(path, rest.split(maxsplit=1)[1])
            case ["rm", path]:
                return self.remove(path)
            case ["branch", name]:
                return self.create_branch(name)
            case ["switch", name]:
                return self.switch(name)
            case ["merge", name]:
                return self.merge(name)
            case ["log"]:
                return self.log()
            case ["log", ref]:
                return self.log(ref)
            case ["status"]:
                return self.status()
            case ["show", ref]:
                return self.show(ref)
            case ["blame", path]:
                return self.blame(path)
            case ["base", left, right]:
                return self.base(left, right)
            case ["tag", name]:
                return self.tag(name)
            case ["tag", name, ref]:
                return self.tag(name, ref)
            case ["branches"]:
                return self.list_branches()
            case _:
                raise HistoryError(f"cannot understand: {line}")


def main() -> None:
    repo = Repository()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = repo.dispatch(line)
        except HistoryError as err:
            print(f"! line {number}: {err}")
            continue
        match output:
            case str():
                print(output)
            case list():
                print("\n".join(output))


if __name__ == "__main__":
    main()
