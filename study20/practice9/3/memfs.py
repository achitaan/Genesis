"""An in-memory Unix-like file system driven by shell-style commands.

Supports directories, files, hard and symbolic links, owners and permission
bits, a disk quota, wildcards and a handful of familiar commands.  Lines are
split like a shell would (quotes work); 'help' lists the commands.
"""

import fnmatch
import shlex
import sys
from itertools import count

BLOCK = 16          # bytes per block
CAPACITY = 24       # blocks on the disk
MAX_LINKS = 8       # symlinks followed before giving up
READ, WRITE, EXEC = 4, 2, 1


class FsError(Exception):
    def __init__(self, path, reason):
        super().__init__(f"{path}: {reason}" if path else reason)


class Node:
    kind = "?"
    numbers = count(1)

    def __init__(self, owner, mode):
        self.number = next(Node.numbers)
        self.owner = owner
        self.mode = mode
        self.links = 1

    def allows(self, user, wanted):
        if user == "root":
            return True
        shift = 3 if user == self.owner else 0
        return (self.mode >> shift) & wanted == wanted

    @property
    def blocks(self):
        return -(-self.size // BLOCK)

    def describe(self):
        bits = "".join(
            letter if self.mode & (1 << i) else "-"
            for i, letter in zip(range(5, -1, -1), "rwxrwx")
        )
        return f"{self.kind}{bits} {self.links} {self.owner:<5} {self.size:>4}"


class File(Node):
    kind = "-"

    def __init__(self, owner, mode=0o64):
        super().__init__(owner, mode)
        self.text = ""

    @property
    def size(self):
        return len(self.text.encode())


class Link(Node):
    kind = "l"

    def __init__(self, owner, target):
        super().__init__(owner, 0o77)
        self.target = target

    @property
    def size(self):
        return len(self.target)


class Dir(Node):
    kind = "d"

    def __init__(self, owner, parent=None, mode=0o75):
        super().__init__(owner, mode)
        self.parent = parent or self
        self.entries = {}

    @property
    def size(self):
        return len(self.entries)

    @property
    def blocks(self):
        return 1

    def __iter__(self):
        return iter(sorted(self.entries.items()))


class FileSystem:
    """The tree itself, with path lookup, permissions and space accounting."""

    def __init__(self):
        self.root = Dir("root", mode=0o77)
        self.cwd = self.root
        self.user = "root"

    # -- lookup -----------------------------------------------------------

    def lookup(self, path, follow=True):
        node, _, _ = self._walk(path, follow, MAX_LINKS)
        if node is None:
            raise FsError(path, "no such file or directory")
        return node

    def locate(self, path):
        """Return (parent directory, last name, node or None) without
        following a symlink in the last place."""
        node, parent, name = self._walk(path, False, MAX_LINKS)
        if name in ("", ".", ".."):
            raise FsError(path, "invalid name")
        return parent, name, node

    def _walk(self, path, follow, budget, start=None):
        if not path:
            raise FsError("''", "empty path")
        node = self.root if path.startswith("/") else (start or self.cwd)
        parent, name = node, ""
        parts = [p for p in path.split("/") if p]
        for position, name in enumerate(parts):
            if node is None:
                raise FsError(path, "no such file or directory")
            if not isinstance(node, Dir):
                raise FsError(path, "not a directory")
            self.require(node, EXEC, path)
            parent = node
            if name == ".":
                continue
            node = node.parent if name == ".." else node.entries.get(name)
            last = position == len(parts) - 1
            if isinstance(node, Link) and (follow or not last):
                if budget == 0:
                    raise FsError(path, "too many levels of symbolic links")
                node, target_parent, target_name = self._walk(
                    node.target, True, budget - 1, parent)
                if last:
                    parent, name = target_parent, target_name
        return node, parent, name

    def require(self, node, wanted, path):
        if not node.allows(self.user, wanted):
            raise FsError(path, "permission denied")

    def path_of(self, directory):
        names = []
        while directory.parent is not directory:
            up = directory.parent
            names.append(next(n for n, x in up.entries.items() if x is directory))
            directory = up
        return "/" + "/".join(reversed(names))

    # -- space ------------------------------------------------------------

    def walk(self, node, path):
        yield path, node
        if isinstance(node, Dir):
            for name, child in node:
                yield from self.walk(child, f"{path.rstrip('/')}/{name}")

    def used(self, top=None):
        nodes = {n.number: n for _, n in self.walk(top or self.root, "")}
        return sum(n.blocks for n in nodes.values())

    def reserve(self, blocks):
        if self.used() + blocks > CAPACITY:
            raise FsError("", "no space left on device")

    # -- changes ----------------------------------------------------------

    def attach(self, path, make):
        """Create a new entry; make(parent) builds the node."""
        parent, name, existing = self.locate(path)
        if existing is not None:
            raise FsError(path, "already exists")
        self.require(parent, WRITE, path)
        node = make(parent)
        if node.links == 1:
            self.reserve(node.blocks)
        parent.entries[name] = node
        return node

    def store(self, path, text, append=False):
        node, parent, name = self._walk(path, True, MAX_LINKS)
        if isinstance(node, Dir):
            raise FsError(path, "is a directory")
        fresh = node is None
        if fresh:
            self.require(parent, WRITE, path)
            node = File(self.user)
        else:
            self.require(node, WRITE, path)
        old, before = node.text, node.blocks
        node.text = old + text if append else text
        growth = node.blocks - before
        try:
            if growth > 0:
                self.reserve(growth)
        except FsError:
            node.text = old
            raise
        if fresh:
            parent.entries[name] = node

    def detach(self, path, recursive=False):
        parent, name, node = self.locate(path)
        if node is None:
            raise FsError(path, "no such file or directory")
        self.require(parent, WRITE, path)
        if isinstance(node, Dir):
            if not recursive:
                raise FsError(path, "is a directory")
            if self.contains(node, self.cwd):
                raise FsError(path, "directory is in use")
        for _, inner in self.walk(node, name):
            inner.links -= 1
        del parent.entries[name]

    @staticmethod
    def contains(outer, inner):
        while inner is not outer and inner.parent is not inner:
            inner = inner.parent
        return inner is outer

    def destination(self, source, target):
        """'cp a dir' and 'mv a dir' mean dir/a."""
        node, _, _ = self._walk(target, True, MAX_LINKS)
        if isinstance(node, Dir):
            return f"{target.rstrip('/')}/{source.rstrip('/').split('/')[-1]}"
        return target


class Shell:
    def __init__(self, fs):
        self.fs = fs

    def run(self, line):
        name, *args = shlex.split(line, comments=True)
        method = getattr(self, "do_" + name, None)
        if method is None:
            raise FsError(name, "command not found")
        flags = {a for a in args if a.startswith("-") and len(a) > 1}
        rest = [a for a in args if a not in flags]
        known, low, high = method.usage
        if not flags <= set(known.split()):
            raise FsError(name, "unknown option " + min(flags - set(known.split())))
        if not low <= len(rest) <= high:
            raise FsError(name, "wrong number of arguments")
        method(flags, *rest)

    def usage(flags, low, high):        # decorator, used only in this body
        def mark(method):
            method.usage = (flags, low, high)
            return method
        return mark

    def expand(self, pattern):
        """Wildcards are allowed in the last part of a path."""
        folder, slash, last = pattern.rpartition("/")
        if not any(c in last for c in "*?["):
            return [pattern]
        base = self.fs.lookup(folder or slash or ".")
        if not isinstance(base, Dir):
            raise FsError(folder, "not a directory")
        found = [folder + slash + n for n, _ in base if fnmatch.fnmatchcase(n, last)]
        if not found:
            raise FsError(pattern, "no match")
        return found

    @usage("", 0, 0)
    def do_help(self, flags):
        names = sorted(n[3:] for n in dir(self) if n.startswith("do_"))
        print("commands:", ", ".join(names))

    @usage("", 0, 0)
    def do_pwd(self, flags):
        print(self.fs.path_of(self.fs.cwd))

    @usage("", 0, 1)
    def do_cd(self, flags, path="/"):
        node = self.fs.lookup(path)
        if not isinstance(node, Dir):
            raise FsError(path, "not a directory")
        self.fs.require(node, EXEC, path)
        self.fs.cwd = node

    @usage("-p", 1, 99)
    def do_mkdir(self, flags, *paths):
        fs = self.fs
        for path in paths:
            if "-p" in flags:
                parts = path.split("/")
                for end in range(1, len(parts)):
                    prefix = "/".join(parts[:end])
                    if prefix and fs._walk(prefix, True, MAX_LINKS)[0] is None:
                        fs.attach(prefix, lambda up: Dir(fs.user, up))
                if isinstance(fs._walk(path, True, MAX_LINKS)[0], Dir):
                    continue
            fs.attach(path, lambda up: Dir(fs.user, up))

    @usage("-l", 0, 1)
    def do_ls(self, flags, pattern="."):
        for path in self.expand(pattern):
            node = self.fs.lookup(path, follow="-l" not in flags)
            if isinstance(node, Dir) and path == pattern:
                self.fs.require(node, READ, path)
                items = list(node)
            else:
                items = [(path, node)]
            for name, item in items:
                if "-l" not in flags:
                    print(name + ("/" if isinstance(item, Dir) else ""))
                    continue
                arrow = f" -> {item.target}" if isinstance(item, Link) else ""
                print(f"{item.describe()} {name}{arrow}")

    @usage("-a", 1, 99)
    def do_write(self, flags, path, *words):
        text = " ".join(words).replace("\\n", "\n")
        self.fs.store(path, text + "\n", append="-a" in flags)

    @usage("", 1, 99)
    def do_cat(self, flags, *patterns):
        for pattern in patterns:
            for path in self.expand(pattern):
                node = self.fs.lookup(path)
                if isinstance(node, Dir):
                    raise FsError(path, "is a directory")
                self.fs.require(node, READ, path)
                print(node.text, end="")

    @usage("-r", 1, 99)
    def do_rm(self, flags, *patterns):
        for pattern in patterns:
            for path in self.expand(pattern):
                self.fs.detach(path, recursive="-r" in flags)

    @usage("-s", 2, 2)
    def do_ln(self, flags, target, path):
        if "-s" in flags:
            self.fs.attach(path, lambda up: Link(self.fs.user, target))
            return
        node = self.fs.lookup(target)
        if isinstance(node, Dir):
            raise FsError(target, "hard link not allowed for directory")
        node.links += 1
        try:
            self.fs.attach(path, lambda up: node)
        except FsError:
            node.links -= 1
            raise

    @usage("", 2, 2)
    def do_mv(self, flags, source, target):
        fs = self.fs
        old_parent, old_name, node = fs.locate(source)
        if node is None:
            raise FsError(source, "no such file or directory")
        target = fs.destination(source, target)
        parent, name, existing = fs.locate(target)
        if existing is node:
            raise FsError(target, "same file")
        fs.require(old_parent, WRITE, source)
        fs.require(parent, WRITE, target)
        if isinstance(node, Dir) and fs.contains(node, parent):
            raise FsError(target, "cannot move a directory into itself")
        if existing is not None:
            fs.detach(target)
        del old_parent.entries[old_name]
        parent.entries[name] = node
        if isinstance(node, Dir):
            node.parent = parent

    @usage("-r", 2, 2)
    def do_cp(self, flags, source, target):
        fs = self.fs
        node = fs.lookup(source)
        target = fs.destination(source, target)
        if isinstance(node, Dir):
            if "-r" not in flags:
                raise FsError(source, "is a directory")
            if fs.contains(node, fs.locate(target)[0]):
                raise FsError(target, "cannot copy a directory into itself")
        self._copy(node, source, target)

    def _copy(self, node, source, target):
        fs = self.fs
        fs.require(node, READ, source)
        if isinstance(node, File):
            fs.store(target, node.text)
        elif isinstance(node, Link):
            fs.attach(target, lambda up: Link(fs.user, node.target))
        else:
            fs.attach(target, lambda up: Dir(fs.user, up))
            for name, child in node:
                self._copy(child, f"{source}/{name}", f"{target}/{name}")

    @usage("", 2, 2)
    def do_chmod(self, flags, mode, path):
        """Two octal digits: owner, others."""
        if len(mode) != 2 or not set(mode) <= set("01234567"):
            raise FsError(mode, "invalid mode")
        node = self.fs.lookup(path)
        if self.fs.user not in ("root", node.owner):
            raise FsError(path, "not the owner")
        node.mode = int(mode, 8)

    @usage("", 1, 1)
    def do_su(self, flags, user):
        self.fs.user = user

    @usage("", 1, 2)
    def do_find(self, flags, path, pattern="*"):
        for full, node in self.fs.walk(self.fs.lookup(path), path):
            if fnmatch.fnmatchcase(full.rstrip("/").split("/")[-1], pattern):
                print(full)

    @usage("", 0, 1)
    def do_tree(self, flags, path="."):
        def show(directory, indent):
            entries = list(directory)
            for i, (name, node) in enumerate(entries, 1):
                last = i == len(entries)
                print(indent + ("`-- " if last else "|-- ") + name)
                if isinstance(node, Dir):
                    show(node, indent + ("    " if last else "|   "))

        node = self.fs.lookup(path)
        if not isinstance(node, Dir):
            raise FsError(path, "not a directory")
        print(path)
        show(node, "")

    @usage("", 1, 1)
    def do_du(self, flags, path):
        print(f"{self.fs.used(self.fs.lookup(path))} blocks {path}")

    @usage("", 0, 0)
    def do_df(self, flags):
        used = self.fs.used()
        print(f"{used} of {CAPACITY} blocks used ({used / CAPACITY:.0%})")


def main():
    shell = Shell(FileSystem())
    failures = 0
    for line in map(str.strip, sys.stdin):
        if not line or line.startswith("#"):
            continue
        print(f"{shell.fs.user}$ {line}")
        try:
            shell.run(line)
        except FsError as error:
            failures += 1
            print(f"error: {error}")
        except ValueError as error:         # unbalanced quotes
            failures += 1
            print(f"error: syntax: {error}")
    print(f"{failures} command(s) failed")


if __name__ == "__main__":
    main()
