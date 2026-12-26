"""What one run of a program gets, its command line, input and files, and what it leaves behind.

On disk a case is a folder with `args` (the command line, as in a shell), `stdin` and `files` (the folder in which the
program starts). Each of the three may be missing.
"""
import os
import shlex
import shutil
from pathlib import Path
from typing import NamedTuple

MOST_LEFT = 4 << 20  # bytes in all files that one run leaves


class Case(NamedTuple):
    stdin: bytes = b""
    args: tuple = ()
    files: tuple = ()  # (name, content), where a name that ends in / is a folder

    def parts(self):
        """The contents: that of stdin, then those of the files."""
        return [self.stdin, *(data for _, data in self.files)]

    def with_part(self, i, data):
        if i == 0:
            return self._replace(stdin=data)
        return self._replace(files=(*self.files[:i - 1], (self.files[i - 1][0], data), *self.files[i:]))

    def size(self):
        return sum(map(len, self.parts())) + sum(map(len, self.args))


class Result(NamedTuple):
    status: object  # None if there is no result to compare
    out: bytes = b""
    err: bytes = b""
    files: dict = {}


def content(folder, most=None):
    """All files below a folder, by name. None if they are larger than most."""
    found, size = {}, 0
    for top, folders, names in os.walk(folder):
        place = os.path.relpath(top, folder)
        for name in folders + names:
            path, short = os.path.join(top, name), os.path.normpath(os.path.join(place, name))
            if os.path.islink(path):
                found[short] = b"-> " + os.fsencode(os.readlink(path))
            elif os.path.isdir(path):
                found[short + "/"] = b""
            elif os.path.isfile(path):
                size += os.path.getsize(path)
                if most is not None and size > most:
                    return None
                found[short] = Path(path).read_bytes()
    return dict(sorted(found.items()))


def lay(case, folder):
    """Put the files of a case into an empty folder."""
    for name, data in case.files:
        path = Path(folder, name)
        if name.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def read(samples, folders, args=()):
    """The cases given with --sample (files with input, or folders of them) and with --case (folders as described above)."""
    found = []
    for s in map(Path, samples):
        found += [Case(p.read_bytes(), tuple(args)) for p in ([p for p in sorted(s.iterdir()) if p.is_file()] if s.is_dir() else [s])]
    for f in map(Path, folders):
        if not f.is_dir():
            raise NotADirectoryError(f"{f} is not a folder")
        line, stdin = f / "args", f / "stdin"
        found.append(Case(stdin.read_bytes() if stdin.exists() else b"",
                          tuple(shlex.split(line.read_text(encoding="utf-8")) if line.exists() else args),
                          tuple(content(f / "files").items()) if (f / "files").is_dir() else ()))
    return found


def save(case, path):
    """Write a case as a folder that --case can read."""
    path = Path(path)
    if path.is_dir():
        shutil.rmtree(path)
    path.unlink(missing_ok=True)
    (path / "files").mkdir(parents=True)
    (path / "args").write_text(shlex.join(case.args) + "\n", encoding="utf-8")
    (path / "stdin").write_bytes(case.stdin)
    lay(case, path / "files")
