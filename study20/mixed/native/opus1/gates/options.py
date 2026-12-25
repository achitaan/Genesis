"""The command line."""
import os

from errors import UsageError

CHECK = "check"
TABLE = "table"
RUN = "run"


class Options:
    def __init__(self, command: str) -> None:
        self.command = command
        self.files: list[str] = []
        self.top = ""
        self.has_top = False
        self.style = "text"
        self.out = ""


def styles_of(command: str) -> list[str]:
    if command == RUN:
        return ["text", "csv", "vcd"]
    return ["text", "csv"]


def set_option(options: Options, name: str, value: str) -> None:
    if name == "--top":
        options.top = value
        options.has_top = True
    elif name == "--format" and options.command != CHECK:
        if value not in styles_of(options.command):
            raise UsageError("impossible format")
        options.style = value
    elif name == "--out" and options.command == RUN:
        if value == "":
            raise UsageError("impossible file name")
        options.out = value
    else:
        raise UsageError("unknown option")


def check_out(path: str) -> None:
    folder = os.path.dirname(path)
    if os.path.isdir(path) or (folder != "" and not os.path.isdir(folder)):
        raise UsageError("cannot write to " + path)


def parse_options(args: list[str]) -> Options:
    if len(args) == 0 or args[0] not in [CHECK, TABLE, RUN]:
        raise UsageError("the command is check, table or run")
    options = Options(args[0])
    at = 1
    while at < len(args):
        arg = args[at]
        at += 1
        if not arg.startswith("-"):
            options.files.append(arg)
            continue
        if at >= len(args) or args[at].startswith("-"):
            raise UsageError("missing value")
        set_option(options, arg, args[at])
        at += 1
    if len(options.files) != (2 if options.command == RUN else 1):
        raise UsageError("wrong number of files")
    if options.out != "":
        check_out(options.out)
    return options
