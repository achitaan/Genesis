"""Running a command line, or a batch of them, and the exit status."""

import shlex
import sys

from commandline import DEFAULT_STORE, STORE_OPTION, BatchRequest, parse_command_line
from commands import run_request
from errors import Refused, StoreError, UsageError
from store.folder import Folder
from textio import WHITE_SPACE

DONE, USAGE, BAD_STORE, REFUSED = 0, 2, 3, 4


def run_command_line(words):
    try:
        request, store = parse_command_line(words)
    except UsageError as error:
        return _report_usage(error)
    folder = Folder(DEFAULT_STORE if store is None else store)
    if isinstance(request, BatchRequest):
        return _run_batch(sys.stdin.read(), folder)
    return _run(request, folder)


def _run_batch(text, folder):
    """Run the commands in the lines of a text until one does not end with DONE."""
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(WHITE_SPACE)
        if not line or line.startswith("#"):
            continue
        status = _run_batch_line(line, folder)
        if status != DONE:
            print(f"stopped at line {number}")
            return status
    return DONE


def _run_batch_line(line, folder):
    try:
        request, store = parse_command_line(_split_line(line))
        if store is not None or isinstance(request, BatchRequest):
            raise UsageError(f"{STORE_OPTION} and batch cannot stand in a batch")
    except UsageError as error:
        return _report_usage(error)
    return _run(request, folder)


def _split_line(line):
    try:
        return shlex.split(line)
    except ValueError as error:
        raise UsageError(str(error)) from None


def _run(request, folder):
    try:
        print(run_request(request, folder))
    except StoreError as error:
        print(error)
        return BAD_STORE
    except Refused as reason:
        print(f"refused: {reason}")
        return REFUSED
    return DONE


def _report_usage(error):
    print(f"usage: {error}", file=sys.stderr)
    return USAGE
