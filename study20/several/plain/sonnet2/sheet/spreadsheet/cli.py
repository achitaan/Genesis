"""Command line handling."""
import sys

from . import commands
from .refs import parse_area, parse_cell
from .render import FORMATS
from .storage import BadFile


class UsageError(Exception):
    pass


def _required(value):
    if value is None:
        raise UsageError("argument of the wrong form")
    return value


def _split_options(words, allowed):
    """Separate arguments from options; allowed maps option -> takes a value."""
    arguments, options = [], {}
    words = iter(words)
    for word in words:
        if not word.startswith("-"):
            arguments.append(word)
            continue
        if word not in allowed:
            raise UsageError(f"unknown option {word}")
        if allowed[word]:
            value = next(words, None)
            if value is None or value.startswith("-"):
                raise UsageError(f"{word} needs a value")
            options[word] = value
        else:
            options[word] = True
    return arguments, options


def _assignment(word):
    name, separator, content = word.partition("=")
    if not separator:
        raise UsageError("CELL=CONTENT expected")
    return _required(parse_cell(name)), content.strip()


def _count(arguments, minimum, maximum=None):
    if len(arguments) < minimum or (maximum is not None and len(arguments) > maximum):
        raise UsageError("wrong number of arguments")


_CALC_OPTIONS = {"--range": True, "--format": True, "--formulas": False, "--out": True}


def parse_command(argv):
    """Turn the command line into a function that runs the command."""
    if not argv:
        raise UsageError("no command")
    name, words = argv[0], argv[1:]
    if name not in ("calc", "get", "set", "copy", "check"):
        raise UsageError(f"unknown command {name}")
    arguments, options = _split_options(words, _CALC_OPTIONS if name == "calc" else {})
    if name == "calc":
        _count(arguments, 1, 1)
        area = None
        if "--range" in options:
            area = _required(parse_area(options["--range"]))
        output_format = options.get("--format", "grid")
        if output_format not in FORMATS:
            raise UsageError(f"unknown format {output_format}")
        return lambda: commands.calc(arguments[0], area, output_format,
                                     "--formulas" in options, options.get("--out"))
    if name == "check":
        _count(arguments, 1, 1)
        return lambda: commands.check(arguments[0])
    if name == "copy":
        _count(arguments, 3, 3)
        source = _required(parse_area(arguments[1]))
        target = _required(parse_cell(arguments[2]))
        return lambda: commands.copy(arguments[0], source, target)
    _count(arguments, 2)
    path = arguments[0]
    if name == "get":
        cells = [_required(parse_cell(word)) for word in arguments[1:]]
        return lambda: commands.get(path, cells)
    assignments = [_assignment(word) for word in arguments[1:]]
    return lambda: commands.set_cells(path, assignments)


def main(argv):
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        run = parse_command(argv)
    except UsageError as failure:
        print(f"usage error: {failure}", file=sys.stderr)
        return 2
    try:
        return run()
    except BadFile as failure:
        print(f"error {failure.path}:{failure.line}")
        return 3
