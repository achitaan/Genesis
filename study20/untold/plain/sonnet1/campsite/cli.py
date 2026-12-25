"""Command line handling: order of errors, output and saving."""
import sys

import bookings
import commands
import script
import site_file
from commands import UsageError
from pricing import Refused


def read_script(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise UsageError("cannot read %s" % path)


def run_script(text, site, entries):
    """Returns (status, whether something is to be saved)."""
    writes = False
    for number, line in script.command_lines(text):
        try:
            name, action = commands.parse(script.split(line))
            print("\n".join(action(site, entries)))
        except Refused as problem:
            print("line %d: refused: %s" % (number, problem))
            return 1, False
        except UsageError:
            print("line %d: not understood" % number)
            return 2, False
        writes = writes or name in commands.WRITING
    return 0, writes


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        if argv[:1] == ["run"]:
            if len(argv) != 2:
                raise UsageError("run takes one FILE")
            text, action = read_script(argv[1]), None
        else:
            name, action = commands.parse(argv)
        site = site_file.load()
        entries = bookings.load()
        if action is None:
            status, writes = run_script(text, site, entries)
        else:
            print("\n".join(action(site, entries)))
            status, writes = 0, name in commands.WRITING
    except UsageError as problem:
        print("campsite: %s" % problem, file=sys.stderr)
        return 2
    except site_file.SiteError as problem:
        print(problem)
        return 3
    except Refused as problem:
        print("refused: %s" % problem)
        return 1
    if writes:
        bookings.save(entries)
    return status
