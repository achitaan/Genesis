"""The booking office of a small campsite: python3 campsite/main.py COMMAND [WORD...]"""
import sys

sys.dont_write_bytecode = True

import bookings
import commands
import script
import sitefile
from errors import Refused, SiteError, Usage


def execute(words):
    # Usage errors of the command line come before errors in site.txt.
    if words[:1] == ['run']:
        if len(words) != 2:
            raise Usage()
        lines = script.read(words[1])
        session = commands.Session(sitefile.load())
        status = script.run(lines, session, print)
    else:
        action = commands.parse(words)
        session = commands.Session(sitefile.load())
        for line in action(session):
            print(line)
        status = 0
    if status == 0 and session.changed:
        bookings.save(session.bookings)
    return status


def main():
    sys.stdout.reconfigure(errors='surrogateescape')
    try:
        return execute(sys.argv[1:])
    except Usage:
        return Usage.status
    except (Refused, SiteError) as failure:
        print(failure)
        return failure.status


if __name__ == '__main__':
    sys.exit(main())
