"""Command line handling and the course of each command."""
import sys

import audit
import files
import loader
import packets
import show
import trial
from errors import Rejected, Unusable
from resolve import Model

# command -> (number of files, options)
COMMANDS = {
    "check": (1, ("-p",)),
    "show": (1, ("-p", "-f", "-o")),
    "test": (2, ("-p", "-f", "-o")),
    "audit": (1, ("-p", "-f", "-o")),
}


def parse_args(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Unusable("usage: fence check|show|test|audit [options] FILE...")
    command = argv[0]
    count, allowed = COMMANDS[command]
    options = {"-p": "main", "-f": "text", "-o": None}
    position = 1
    while position < len(argv) and argv[position].startswith("-"):
        option = argv[position]
        if option not in allowed or position + 1 >= len(argv):
            raise Unusable("wrong option " + option)
        options[option] = argv[position + 1]
        position += 2
    names = argv[position:]
    if len(names) != count or any(n.startswith("-") for n in names):
        raise Unusable("wrong number of files, or an option after them")
    if options["-f"] not in ("text", "csv", "json"):
        raise Unusable("unknown format " + options["-f"])
    return command, options, names


def emit(text):
    sys.stdout.buffer.write(text.encode(*files.ENCODING))


def execute(command, options, names):
    model = Model(loader.load(names[0]))
    policy = model.policy(options["-p"])
    if policy is None:
        raise Rejected(["no policy " + options["-p"]])
    fmt, status = options["-f"], 0
    if command == "check":
        source = model.source
        groups = [d.group for d in source.definitions]
        emit("ok: %d files, %d addresses, %d services, %d policies, "
             "%d rules\n" % (source.file_count, groups.count("address"),
                             groups.count("service"), groups.count("policy"),
                             len(source.rules)))
        return 0
    if command == "show":
        report = show.report(model, policy, fmt)
    elif command == "test":
        report = trial.report(model, policy, fmt, packets.read(names[1]))
    else:
        report, findings = audit.report(model, policy, fmt)
        status = 3 if findings else 0
    if options["-o"] is None:
        emit(report)
    else:
        files.write(options["-o"], report)
    return status


def run(argv):
    try:
        return execute(*parse_args(argv))
    except Unusable as error:
        print("fence: %s" % error, file=sys.stderr)
        return 2
    except Rejected as rejected:
        emit("".join(message + "\n" for message in rejected.messages))
        return 1
