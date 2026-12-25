"""Campsite - the booking office of a small campsite (see campsite.txt)."""
import sys

from bookings import BookingList
from commands import CHANGING, Office, parse_command
from errors import Refused, SiteError, UsageError
from runfile import read_lines, run_lines
from sitefile import load_site


def execute(arguments, output):
    """Carries out the command line; output lines are appended. Returns the exit status."""
    try:
        if arguments[:1] == ["run"]:
            if len(arguments) != 2:
                raise UsageError
            lines, command = read_lines(arguments[1]), None
        else:
            lines, command = None, parse_command(arguments)
        office = Office(load_site(), BookingList.load())
        if command is None:
            status, changed = run_lines(office, lines, output)
        else:
            output.extend(command(office))
            status, changed = 0, arguments[0] in CHANGING
        if changed:
            office.bookings.save()
        return status
    except UsageError:
        print("campsite: the command is not understood", file=sys.stderr)
        return 2
    except SiteError as error:
        output.append(str(error))
        return 3
    except Refused as refusal:
        output.append(f"refused: {refusal}")
        return 1


def main():
    output = []
    status = execute(sys.argv[1:], output)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.write("".join(line + "\n" for line in output))
    return status


if __name__ == "__main__":
    sys.exit(main())
