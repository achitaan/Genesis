"""Paths, and what policy files and packet files have in common."""
from errors import UsageError


def normal_path(path: str) -> str:
    """The path without . and .. parts, as far as they can be taken away."""
    parts: list[str] = []
    for part in path.split("/"):
        if part == "" or part == ".":
            continue
        if part == ".." and len(parts) > 0 and parts[len(parts) - 1] != "..":
            parts.pop()
        elif part != ".." or not path.startswith("/"):
            parts.append(part)
    joined = "/".join(parts)
    if path.startswith("/"):
        return "/" + joined
    return joined if joined != "" else "."


def path_beside(path: str, other: str) -> str:
    """The path of a file that is given relative to the folder of another file."""
    slash = path.rfind("/")
    if other.startswith("/") or slash < 0:
        return normal_path(other)
    return normal_path(path[:slash + 1] + other)


def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)


def write_file(path: str, text: str) -> None:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError:
        raise UsageError("cannot write " + path)


def words_of(line: str) -> list[str]:
    """The parts of a line without its comment."""
    text = line.split("#")[0].replace("\t", " ")
    return [word for word in text.split(" ") if word != ""]
