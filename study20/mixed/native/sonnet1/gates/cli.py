"""The command line."""

import os

from errors import UsageError


class Request:
    def __init__(self):
        self.command = ""
        self.files: list[str] = []
        self.top = ""
        self.has_top = False
        self.style = "text"
        self.out = ""
        self.has_out = False


def set_option(request: Request, option: str, value: str) -> None:
    if option == "--top":
        request.top = value
        request.has_top = True
    elif option == "--format" and request.command != "check":
        request.style = value
    elif option == "--out" and request.command == "run":
        request.out = value
        request.has_out = True
    else:
        raise UsageError()


def parse_arguments(arguments: list[str]) -> Request:
    request = Request()
    if len(arguments) == 0 or arguments[0] not in ["check", "table", "run"]:
        raise UsageError()
    request.command = arguments[0]
    position = 1
    while position < len(arguments):
        argument = arguments[position]
        if not argument.startswith("-"):
            request.files.append(argument)
            position += 1
            continue
        if position + 1 >= len(arguments) or arguments[position + 1].startswith("-"):
            raise UsageError()
        set_option(request, argument, arguments[position + 1])
        position += 2
    styles = ["text", "csv"]
    if request.command == "run":
        styles.append("vcd")
    if request.style not in styles:
        raise UsageError()
    if len(request.files) != (2 if request.command == "run" else 1):
        raise UsageError()
    if request.has_out:
        check_out(request.out)
    return request


def check_out(path: str) -> None:
    folder = os.path.dirname(path)
    if folder == "":
        folder = "."
    if path == "" or os.path.isdir(path) or not os.path.isdir(folder):
        raise UsageError()


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        raise UsageError()
