"""Start of the campsite booking office."""

import sys

from commands import Office, Refused, UsageError, parse_command
from sitefile import SiteError, read_site
from storage import load_bookings, save_bookings


def show(lines):
    print("".join(f"{line}\n" for line in lines), end="")


def main(arguments):
    try:
        command = parse_command(arguments)
        site = read_site("site.txt")
        office = Office(site, load_bookings("bookings.txt"))
        command(office)
    except UsageError as error:
        show(error.output)
        return 2
    except SiteError as error:
        print(error)
        return 3
    except Refused as error:
        show([*error.output, str(error)])
        return 1
    if office.changed:
        save_bookings("bookings.txt", office.bookings)
    show(office.output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
