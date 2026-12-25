"""The booking office of a small campsite: start of the program."""
import sys

from bookings import load_bookings, save_bookings
from commands import parse_command, split_words
from errors import Refused, SiteError, UsageError
from office import Office
from siteplan import load_site

OK, REFUSED, USAGE, BAD_SITE = 0, 1, 2, 3


def print_lines(lines):
    for line in lines:
        print(line)


def read_run_file(path):
    """The lines of a run file; raises UsageError if it cannot be read."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="\n") as handle:
            return handle.read().split("\n")
    except (OSError, ValueError):
        raise UsageError()


def run_single(command, office):
    try:
        print_lines(command.action(office))
    except Refused as reason:
        print("refused: %s" % reason)
        return REFUSED
    if command.changes_bookings:
        save_bookings(office.booking_list)
    return OK


def run_lines(lines, office):
    """Carry out a run file; the bookings are saved only if all goes well."""
    changed = False
    for number, line in enumerate(lines, 1):
        if line.startswith("#") or not line.strip(" \t"):
            continue
        try:
            command = parse_command(split_words(line))
            print_lines(command.action(office))
        except UsageError:
            print("line %d: not understood" % number)
            return USAGE
        except Refused as reason:
            print("line %d: refused: %s" % (number, reason))
            return REFUSED
        changed = changed or command.changes_bookings
    if changed:
        save_bookings(office.booking_list)
    return OK


def main(words):
    try:
        is_run = words[:1] == ["run"]
        if is_run:
            if len(words) != 2:
                raise UsageError()
            work = read_run_file(words[1])
        else:
            work = parse_command(words)
        office = Office(load_site(), load_bookings())
    except UsageError:
        return USAGE
    except SiteError as message:
        print(message)
        return BAD_SITE
    return run_lines(work, office) if is_run else run_single(work, office)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)  # an INTEGER may have any length
    sys.exit(main(sys.argv[1:]))
