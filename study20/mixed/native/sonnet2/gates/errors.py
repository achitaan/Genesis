"""Ending the program with the exit status of each kind of error."""
import sys


def usage_error(message):
    sys.stderr.write("gates: " + message + "\n")
    sys.exit(2)


def design_error(line):
    print("design error in line " + str(line))
    sys.exit(3)


def loop_error():
    print("design error: loop")
    sys.exit(3)


def script_error(line):
    print("script error in line " + str(line))
    sys.exit(4)
