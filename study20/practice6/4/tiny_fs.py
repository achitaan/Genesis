"""An in-memory Unix-like file system driven by shell-style commands.

Inodes are kept in a table, directories map names to inode numbers, and hard
links, symbolic links, permissions for a single user and a disk quota are
modelled closely enough for the usual surprises to show up.
"""

from __future__ import annotations

import fnmatch
import shlex
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

BLOCK = 16
MAX_LINKS_FOLLOWED = 8


class FsError(Exception):
    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")


@dataclass
class Inode:
    number: int
    mode: int
    links: int = 0

    kind = "?"

    @property
    def size(self) -> int:
        return 0

    @property
    def blocks(self) -> int:
        return -(-self.size // BLOCK)

    def allows(self, bits: int) -> bool:
        return self.mode & bits == bits

    def mode_text(self) -> str:
        return self.kind + "".join(
            letter if self.mode & bit else "-" for letter, bit in zip("rwx", (4, 2, 1))
        )


@dataclass
class File(Inode):
    data: str = ""
    kind = "-"

    @property
    def size(self) -> int:
        return len(self.data.encode())


@dataclass
class Symlink(Inode):
    target: str = ""
    kind = "l"

    @property
    def size(self) -> int:
        return len(self.target)


@dataclass
class Directory(Inode):
    parent: int = 0
    entries: dict[str, int] = field(default_factory=dict)
    kind = "d"

    @property
    def size(self) -> int:
        return len(self.entries)

    @property
    def blocks(self) -> int:
        return 1


READ, WRITE, EXECUTE = 4, 2, 1


class FileSystem:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.inodes: dict[int, Inode] = {}
        self.next_number = 1
        root = self.allocate(Directory, "/", mode=7)
        root.parent = root.number
        root.links = 2
        self.root = root
        self.cwd = root

    # -- storage ----------------------------------------------------------

    @property
    def used(self) -> int:
        return sum(node.blocks for node in self.inodes.values())

    def allocate(self, cls: type, path: str, **attributes) -> Inode:
        node = cls(number=self.next_number, **attributes)
        if self.used + node.blocks > self.capacity:
            raise FsError(path, "no space left on device")
        self.inodes[node.number] = node
        self.next_number += 1
        return node

    def release(self, node: Inode) -> None:
        node.links -= 1
        if node.links <= 0:
            del self.inodes[node.number]

    # -- path handling ----------------------------------------------------

    def lookup(self, path: str, follow: bool = True) -> Inode:
        node = self._walk(path, follow, MAX_LINKS_FOLLOWED, self.cwd)
        if node is None:
            raise FsError(path, "no such file or directory")
        return node

    def _walk(self, path: str, follow: bool, budget: int, base: Directory) -> Inode | None:
        node: Inode = self.root if path.startswith("/") else base
        parts = [p for p in path.split("/") if p and p != "."]
        for i, part in enumerate(parts):
            if not isinstance(node, Directory):
                raise FsError(path, "not a directory")
            if not node.allows(EXECUTE):
                raise FsError(path, "permission denied")
            if part == "..":
                node = self.inodes[node.parent]
                continue
            if part not in node.entries:
                return None
            child = self.inodes[node.entries[part]]
            if isinstance(child, Symlink) and (follow or i < len(parts) - 1):
                if budget == 0:
                    raise FsError(path, "too many levels of symbolic links")
                target = self._walk(child.target, True, budget - 1, node)
                if target is None:
                    return None
                child = target
            node = child
        return node

    def split(self, path: str) -> tuple[Directory, str]:
        """Return the directory that holds the last component, and its name."""
        head, _, name = path.rstrip("/").rpartition("/")
        if name in ("", ".", ".."):
            raise FsError(path, "invalid name")
        if path.startswith("/") and not head:
            head = "/"
        parent = self.lookup(head) if head else self.cwd
        if not isinstance(parent, Directory):
            raise FsError(path, "not a directory")
        return parent, name

    def path_of(self, directory: Directory) -> str:
        names: list[str] = []
        while directory is not self.root:
            parent = self.inodes[directory.parent]
            assert isinstance(parent, Directory)
            names.append(next(n for n, i in parent.entries.items() if i == directory.number))
            directory = parent
        return "/" + "/".join(reversed(names))

    # -- changes ----------------------------------------------------------

    def attach(self, path: str, node_for: Callable[[Directory], Inode]) -> None:
        parent, name = self.split(path)
        if name in parent.entries:
            raise FsError(path, "file exists")
        if not parent.allows(WRITE | EXECUTE):
            raise FsError(path, "permission denied")
        node = node_for(parent)
        parent.entries[name] = node.number
        node.links += 1

    def make_directory(self, path: str) -> None:
        def create(parent: Directory) -> Inode:
            node = self.allocate(Directory, path, mode=7, parent=parent.number)
            node.links = 1
            parent.links += 1
            return node
        self.attach(path, create)

    def read(self, path: str) -> str:
        node = self.lookup(path)
        if isinstance(node, Directory):
            raise FsError(path, "is a directory")
        if not node.allows(READ):
            raise FsError(path, "permission denied")
        assert isinstance(node, File)
        return node.data

    def write(self, path: str, data: str, append: bool = False) -> None:
        node = self._walk(path, True, MAX_LINKS_FOLLOWED, self.cwd)
        if node is None:
            self.attach(path, lambda _: self.allocate(File, path, mode=6, data=data))
            return
        if not isinstance(node, File):
            raise FsError(path, "is a directory")
        if not node.allows(WRITE):
            raise FsError(path, "permission denied")
        before = node.data
        room = self.capacity - self.used + node.blocks
        node.data = before + data if append else data
        if node.blocks > room:
            node.data = before
            raise FsError(path, "no space left on device")

    def detach(self, path: str) -> None:
        parent, name = self.split(path)
        if name not in parent.entries:
            raise FsError(path, "no such file or directory")
        if not parent.allows(WRITE | EXECUTE):
            raise FsError(path, "permission denied")
        node = self.inodes[parent.entries[name]]
        if isinstance(node, Directory):
            if node.entries:
                raise FsError(path, "directory not empty")
            if node is self.cwd:
                raise FsError(path, "device or resource busy")
            node.links -= 1
            parent.links -= 1
        del parent.entries[name]
        self.release(node)

    def move(self, source: str, target: str) -> None:
        old_parent, old_name = self.split(source)
        node = self.lookup(source, follow=False)
        existing = self._walk(target, True, MAX_LINKS_FOLLOWED, self.cwd)
        if isinstance(existing, Directory):
            target = f"{target.rstrip('/')}/{old_name}"
        new_parent, _ = self.split(target)
        ancestor = new_parent
        while isinstance(node, Directory) and ancestor is not self.root:
            if ancestor is node:
                raise FsError(target, "cannot move a directory into itself")
            ancestor = self.inodes[ancestor.parent]
        self.attach(target, lambda _: node)
        del old_parent.entries[old_name]
        node.links -= 1
        if isinstance(node, Directory):
            node.parent = new_parent.number
            old_parent.links -= 1
            new_parent.links += 1

    def walk(self, path: str, node: Inode) -> Iterator[tuple[str, Inode]]:
        yield path, node
        if isinstance(node, Directory) and node.allows(READ | EXECUTE):
            for name, number in sorted(node.entries.items()):
                yield from self.walk(f"{path.rstrip('/')}/{name}", self.inodes[number])


class Shell:
    def __init__(self, fs: FileSystem) -> None:
        self.fs = fs
        self.status = 0

    def run(self, line: str) -> None:
        try:
            words = shlex.split(line, comments=True)
        except ValueError as error:
            print(f"sh: {error}".lower())
            return
        if not words:
            return
        print(f"{self.fs.path_of(self.fs.cwd)}$ {line.strip()}")
        name, *args = words
        command = getattr(self, f"sh_{name}", None)
        if command is None:
            print(f"sh: {name}: command not found")
            return
        try:
            command(*args)
        except FsError as error:
            print(f"{name}: {error}")
        except TypeError:
            print(f"{name}: wrong number of arguments")

    def sh_pwd(self) -> None:
        print(self.fs.path_of(self.fs.cwd))

    def sh_cd(self, path: str = "/") -> None:
        node = self.fs.lookup(path)
        if not isinstance(node, Directory):
            raise FsError(path, "not a directory")
        if not node.allows(EXECUTE):
            raise FsError(path, "permission denied")
        self.fs.cwd = node

    def sh_mkdir(self, *paths: str) -> None:
        make_parents = paths[:1] == ("-p",)
        for path in paths[make_parents:]:
            if not make_parents:
                self.fs.make_directory(path)
                continue
            prefix = "/" if path.startswith("/") else ""
            for part in filter(None, path.split("/")):
                prefix += part
                try:
                    self.fs.lookup(prefix)
                except FsError:
                    self.fs.make_directory(prefix)
                prefix += "/"

    def sh_echo(self, *words: str) -> None:
        for operator in (">", ">>"):
            if operator in words:
                at = words.index(operator)
                if len(words) != at + 2:
                    print("sh: bad redirection")
                    return
                text = " ".join(words[:at]) + "\n"
                self.fs.write(words[-1], text, append=operator == ">>")
                return
        print(*words)

    def sh_cat(self, *paths: str) -> None:
        for path in paths:
            print(self.fs.read(path), end="")

    def sh_cp(self, source: str, target: str) -> None:
        self.fs.write(target, self.fs.read(source))

    def sh_mv(self, source: str, target: str) -> None:
        self.fs.move(source, target)

    def sh_rm(self, *paths: str) -> None:
        recursive = paths[:1] == ("-r",)
        for path in paths[recursive:]:
            node = self.fs.lookup(path, follow=False)
            if isinstance(node, Directory) and not recursive:
                raise FsError(path, "is a directory")
            for inner, _ in reversed(list(self.fs.walk(path, node))):
                self.fs.detach(inner)

    def sh_rmdir(self, path: str) -> None:
        if not isinstance(self.fs.lookup(path, follow=False), Directory):
            raise FsError(path, "not a directory")
        self.fs.detach(path)

    def sh_ln(self, *args: str) -> None:
        if args[:1] == ("-s",):
            _, target, path = args if len(args) == 3 else (None, None, None)
            if path is None:
                raise TypeError
            self.fs.attach(path, lambda _: self.fs.allocate(
                Symlink, path, mode=7, target=target))
            return
        if len(args) != 2:
            raise TypeError
        node = self.fs.lookup(args[0], follow=False)
        if isinstance(node, Directory):
            raise FsError(args[0], "hard link not allowed for directory")
        self.fs.attach(args[1], lambda _: node)

    def sh_chmod(self, digit: str, path: str) -> None:
        if digit not in list("01234567"):
            raise FsError(digit, "invalid mode")
        self.fs.lookup(path).mode = int(digit)

    def sh_ls(self, *args: str) -> None:
        long = args[:1] == ("-l",)
        for path in args[long:] or (".",):
            node = self.fs.lookup(path)
            if not isinstance(node, Directory):
                shown = [(path, node)]
            elif node.allows(READ):
                shown = [(n, self.fs.inodes[i]) for n, i in sorted(node.entries.items())]
            else:
                raise FsError(path, "permission denied")
            if not long:
                print("  ".join(n + "/" * isinstance(x, Directory) for n, x in shown))
                continue
            for name, item in shown:
                arrow = f" -> {item.target}" if isinstance(item, Symlink) else ""
                print(f"{item.number:>3} {item.mode_text()} {item.links:>2} "
                      f"{item.size:>4} {name}{arrow}")

    def sh_find(self, path: str, pattern: str = "*") -> None:
        for found, _ in self.fs.walk(path, self.fs.lookup(path)):
            if fnmatch.fnmatchcase(found.rpartition("/")[2], pattern):
                print(found)

    def sh_du(self, path: str = ".") -> None:
        nodes = {n.number: n for _, n in self.fs.walk(path, self.fs.lookup(path))}
        print(f"{sum(n.blocks for n in nodes.values())}\t{path}")

    def sh_df(self) -> None:
        used, total = self.fs.used, self.fs.capacity
        print(f"{used} of {total} blocks used, {len(self.fs.inodes)} inodes")


def main() -> None:
    first = sys.stdin.readline().split()
    match first:
        case ["disk", size] if size.isdecimal() and int(size) > 0:
            shell = Shell(FileSystem(int(size)))
        case _:
            sys.exit("the first line must be: disk BLOCKS")
    for line in sys.stdin:
        shell.run(line)


if __name__ == "__main__":
    main()
