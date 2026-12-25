"""The command line: options, files, the four commands and the exit status."""

import sys

import report
from checker import PolicyErrors, load
from items import ADDRESS, POLICY, SERVICE
from packets import PacketErrors, read_packets
from reader import clean_path

FILES = {"check": 1, "show": 1, "test": 2, "audit": 1}
OPTIONS = {"check": ("-p",), "show": ("-p", "-f", "-o"), "test": ("-p", "-f", "-o"),
           "audit": ("-p", "-f", "-o")}
FORMATS = ("text", "csv", "json")

OK, ERRORS, UNUSABLE, FINDINGS = 0, 1, 2, 3  # exit status


class UsageError(Exception):
    """The command line is wrong."""


def main(args):
    sys.setrecursionlimit(100000)  # definitions may use each other in long chains
    sys.set_int_max_str_digits(0)
    try:
        command, options, files = parse_arguments(args)
        status, lines = execute(command, options, files)
        if "-o" in options and status != ERRORS:
            write_file(options["-o"], lines)
            lines = []
    except (UsageError, OSError, ValueError) as error:
        print("fence: %s" % error, file=sys.stderr)
        return UNUSABLE
    sys.stdout.buffer.write(join(lines))
    return status


def parse_arguments(args):
    """Return (command, options, files)."""
    if not args or args[0] not in FILES:
        raise UsageError("the first argument must be check, show, test or audit")
    command = args[0]
    options = {}
    position = 1
    while position < len(args) and args[position].startswith("-"):
        option = args[position]
        if option not in OPTIONS[command]:
            raise UsageError("unknown option " + option)
        if position + 1 == len(args):
            raise UsageError("no value for " + option)
        options[option] = args[position + 1]
        if option == "-f" and options[option] not in FORMATS:
            raise UsageError("unknown format " + options[option])
        position += 2
    files = args[position:]
    if len(files) != FILES[command] or any(name.startswith("-") for name in files):
        raise UsageError("wrong number of files")
    return command, options, files


def execute(command, options, files):
    """Run a command; return the exit status and the lines to print or write."""
    if not files[0]:
        raise UsageError("empty file name")
    try:
        policy_set = load(clean_path(files[0]))
        name = options.get("-p", "main")
        policy = policy_set.by_name.get((POLICY, name))
        if policy is None:
            return ERRORS, ["no policy " + name]
        if command == "check":
            return OK, [summary(policy_set)]
        packets = read_packets(files[1]) if command == "test" else None
    except (PolicyErrors, PacketErrors) as errors:
        return ERRORS, errors.lines
    rules = policy_set.flat_rules(policy)
    status = OK
    if command == "show":
        result = report.show(policy, rules)
    elif command == "test":
        result = report.test(policy, rules, packets)
    else:
        result = report.audit_report(policy_set, policy, rules)
        status = FINDINGS if result.rows else OK
    return status, result.lines(options.get("-f", "text"))


def summary(policy_set):
    return "ok: %d files, %d addresses, %d services, %d policies, %d rules" % (
        len(policy_set.files), len(policy_set.of_group(ADDRESS)),
        len(policy_set.of_group(SERVICE)), len(policy_set.of_group(POLICY)),
        len(policy_set.rules))


def join(lines):
    return "".join(line + "\n" for line in lines).encode("utf-8", "surrogateescape")


def write_file(name, lines):
    with open(name, "wb") as file:
        file.write(join(lines))
