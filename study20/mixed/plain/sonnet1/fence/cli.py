"""The command line and the four commands."""

import sys

import reports
from configuration import Configuration
from errors import Rejected, Unusable
from loader import load
from packets import read_packets

# command -> (number of files, options)
COMMANDS = {
    "check": (1, ("-p",)),
    "show": (1, ("-p", "-f", "-o")),
    "test": (2, ("-p", "-f", "-o")),
    "audit": (1, ("-p", "-f", "-o")),
}
FORMATS = ("text", "csv", "json")


def parse_arguments(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Unusable("expected the command check, show, test or audit")
    command = argv[0]
    file_count, allowed = COMMANDS[command]
    options = {"-p": "main", "-f": "text", "-o": None}
    position = 1
    while position < len(argv) and argv[position].startswith("-"):
        option = argv[position]
        if option not in allowed:
            raise Unusable("unknown option " + option)
        if position + 1 >= len(argv):
            raise Unusable(option + " needs a value")
        options[option] = argv[position + 1]
        position += 2
    files = argv[position:]
    if len(files) != file_count or any(f.startswith("-") for f in files):
        raise Unusable("wrong number of files")
    if options["-f"] not in FORMATS:
        raise Unusable("unknown format " + options["-f"])
    return command, files, options


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def execute(argv):
    command, files, options = parse_arguments(argv)
    configuration = Configuration(load(files[0]))
    name = options["-p"]
    policy = configuration.policy(name)
    if policy is None:
        raise Rejected(["no policy " + name])

    if command == "check":
        emit("ok: %d files, %d addresses, %d services, %d policies, "
             "%d rules\n" % configuration.counts())
        return 0
    if command == "show":
        report = reports.show(configuration.rules_of(name), policy.action)
    elif command == "test":
        packets = read_packets(files[1])
        report = reports.test(configuration.rules_of(name), policy.action,
                              packets)
    else:
        report = reports.findings(configuration, name)

    text = report.render(options["-f"])
    out = options["-o"]
    if out is None:
        emit(text)
    else:
        try:
            with open(out, "wb") as handle:
                handle.write(text.encode("utf-8", "surrogateescape"))
        except (OSError, ValueError) as error:
            raise Unusable("cannot write %s: %s" % (out, error))
    return 3 if report.findings else 0


def main(argv):
    try:
        return execute(argv)
    except Unusable as error:
        print("fence: %s" % error, file=sys.stderr)
        return 2
    except Rejected as error:
        emit("".join(line + "\n" for line in error.lines))
        return 1
