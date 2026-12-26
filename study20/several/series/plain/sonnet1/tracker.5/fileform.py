"""What the files of a store have in common: lines `NAME: VALUE`."""

from forms import normalize


class BrokenFile(Exception):
    """The text of a file does not have the right form."""


def require(condition: bool) -> None:
    if not condition:
        raise BrokenFile("wrong form")


def read_lines(path: str) -> list[str]:
    with open(path, encoding="utf-8") as file:
        text = file.read()
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def write_lines(path: str, lines: list[str]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")


def field_value(line: str, name: str) -> str:
    """The value of a line `NAME: VALUE`, empty for a line `NAME:`."""
    if line == f"{name}:":
        return ""
    start = f"{name}: "
    require(line.startswith(start) and len(line) > len(start))
    return line[len(start) :]


def text_value(line: str, name: str) -> str:
    """A value that must be a tidied text."""
    value = field_value(line, name)
    require(value != "" and value == normalize(value))
    return value


def field_line(name: str, value: str) -> str:
    return f"{name}: {value}" if value else f"{name}:"
