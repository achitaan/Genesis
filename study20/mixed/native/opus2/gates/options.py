"""Reads the command line."""
import os

from errors import UsageError

ALLOWED = {"check": ["--top"], "table": ["--top", "--format"], "run": ["--top", "--format", "--out"]}
FORMATS = {"check": ["text"], "table": ["text", "csv"], "run": ["text", "csv", "vcd"]}


class Options:
    def __init__(self) -> None:
        self.command = ""
        self.files: list[str] = []
        self.has_top = False
        self.top = ""
        self.form = "text"
        self.out = ""  # empty for stdout


def check_out(path: str) -> None:
    if path == "" or os.path.isdir(path):
        raise UsageError("not a file: " + path)
    folder = os.path.dirname(path)
    if folder != "" and not os.path.isdir(folder):
        raise UsageError("no such folder: " + folder)


def parse_options(args: list[str]) -> Options:
    options = Options()
    if len(args) == 0 or args[0] not in ALLOWED:
        raise UsageError("the first argument must be check, table or run")
    options.command = args[0]
    has_out = False
    position = 1
    while position < len(args):
        arg = args[position]
        position += 1
        if not arg.startswith("-"):
            options.files.append(arg)
            continue
        if arg not in ALLOWED[options.command]:
            raise UsageError("unknown option " + arg)
        if position == len(args) or args[position].startswith("-"):
            raise UsageError("missing value of " + arg)
        value = args[position]
        position += 1
        if arg == "--top":
            options.has_top = True
            options.top = value
        elif arg == "--format":
            if value not in FORMATS[options.command]:
                raise UsageError("unknown format " + value)
            options.form = value
        else:
            has_out = True
            options.out = value
    expected = 2 if options.command == "run" else 1
    if len(options.files) != expected:
        raise UsageError("wrong number of files")
    if has_out:
        check_out(options.out)
    return options
