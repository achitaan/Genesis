"""The booking office of a small campsite: python3 campsite/main.py COMMAND [WORD...]"""
import sys

from commands import parse_command, parse_script_line
from errors import Refused, SiteError, UsageError
from site_file import load_site
from store import Bookings

SITE_FILE = "site.txt"
BOOKINGS_FILE = "bookings.txt"


def run_script(lines, site, bookings):
    """Carries out the lines of a run; returns (exit status, changed)."""
    changed = False
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        try:
            command = parse_script_line(line)
            command.execute(site, bookings)
        except Refused as error:
            print("line %d: refused: %s" % (number, error))
            return 1, False
        except UsageError:
            print("line %d: not understood" % number)
            return 2, False
        changed = changed or command.changes
    return 0, changed


def main(argv):
    try:
        command = parse_command(argv, allow_run=True)
    except UsageError:
        return 2
    try:
        site = load_site(SITE_FILE)
    except SiteError as error:
        print(error)
        return 3
    bookings = Bookings.load(BOOKINGS_FILE)
    if command.name == "run":
        status, changed = run_script(command.lines, site, bookings)
    else:
        try:
            command.execute(site, bookings)
        except Refused as error:
            print("refused: %s" % error)
            return 1
        status, changed = 0, command.changes
    if status == 0 and changed:
        bookings.save(BOOKINGS_FILE)
    return status


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
