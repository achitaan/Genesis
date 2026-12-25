"""The command line: everything wrong with it is found before the file."""
import sys
from dataclasses import dataclass, field

from .commands import COMMANDS
from .refs import parse_area, parse_cell
from .render import FORMATS
from .sheetfile import BadFile, read


class UsageError(Exception):
    pass


@dataclass
class Request:
    command: str
    path: str = ""
    targets: object = None  # what the command works on
    options: dict = field(default_factory=dict)


def _required(value, what):
    if value is None:
        raise UsageError("not " + what)
    return value


def _cell(text):
    return _required(parse_cell(text), "a cell: " + text)


def _area(text):
    return _required(parse_area(text), "an area: " + text)


def _assignment(text):
    cell, equals, content = text.partition("=")
    content = content.strip()
    if not equals or "\n" in content:
        raise UsageError("not CELL=CONTENT: " + text)
    return _cell(cell), content


def _targets(command, words):
    """The arguments after FILE, checked."""
    counts = {"calc": (0, 0), "check": (0, 0), "copy": (2, 2),
              "get": (1, None), "set": (1, None)}
    least, most = counts[command]
    if len(words) < least or (most is not None and len(words) > most):
        raise UsageError("wrong number of arguments")
    if command == "get":
        return [_cell(w) for w in words]
    if command == "set":
        return [_assignment(w) for w in words]
    if command == "copy":
        return _area(words[0]), _cell(words[1])
    return None


def parse(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("expected one of: " + ", ".join(COMMANDS))
    request = Request(argv[0])
    allowed = ("range", "format", "formulas", "out") \
        if request.command == "calc" else ()
    positionals = []
    words = iter(argv[1:])
    for word in words:
        if not word.startswith("--"):
            positionals.append(word)
            continue
        name = word[2:]
        if name not in allowed or name in request.options:
            raise UsageError("unexpected option " + word)
        if name == "formulas":
            request.options[name] = True
            continue
        value = next(words, None)
        if not value or value.startswith("-"):
            raise UsageError("missing value for " + word)
        request.options[name] = value
    if not positionals:
        raise UsageError("no file")
    request.path = positionals[0]
    request.targets = _targets(request.command, positionals[1:])
    if "range" in request.options:
        request.options["range"] = _area(request.options["range"])
    if request.options.get("format", "grid") not in FORMATS:
        raise UsageError("unknown format")
    return request


def main(argv):
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape",
                           newline="\n")
    try:
        request = parse(argv)
        sheet = read(request.path)
        output, status = COMMANDS[request.command](sheet, request)
    except UsageError as error:
        print("sheet: %s" % error, file=sys.stderr)
        return 2
    except BadFile as error:
        print("error %s:%d" % (request.path, error.line))
        return 3
    except OSError as error:
        print("sheet: %s" % error, file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return status
