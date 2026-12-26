"""Check and test firewall policies. See fence.txt."""
import sys

import commands
from engine import read_packets
from model import FileErrors, load
from reports import FORMATS, render

FILES = {"check": 1, "show": 1, "test": 2, "audit": 1}
OPTIONS = {"-p": "policy", "-f": "format", "-o": "out"}


class Usage(Exception):
    pass


def parse(args):
    """(command, options, files)"""
    if not args or args[0] not in FILES:
        raise Usage()
    command, rest = args[0], args[1:]
    options = {"policy": "main", "format": "text", "out": None}
    while rest and rest[0].startswith("-"):
        if rest[0] not in OPTIONS or len(rest) < 2 or command == "check" and rest[0] != "-p":
            raise Usage()
        options[OPTIONS[rest[0]]] = rest[1]
        rest = rest[2:]
    if len(rest) != FILES[command] or options["format"] not in FORMATS:
        raise Usage()
    return command, options, rest


def choose(path, name):
    model = load(path)
    chosen = model.choose(name)
    if chosen is None:
        raise FileErrors([f"no policy {name}"])
    return model, chosen


def packets_of(path):
    packets, wrong = read_packets(path)
    if wrong:
        raise FileErrors([f"{path}:{number}: bad packet" for number in wrong])
    return packets


def run(command, name, files):
    """The report of a command (for check: a text)."""
    model, chosen = choose(files[0], name)
    if command == "check":
        return commands.check(model)
    if command == "show":
        return commands.show(chosen)
    if command == "test":
        return commands.test(chosen, packets_of(files[1]))
    return commands.audit(model, chosen, name)


def main(args):
    try:
        command, options, files = parse(args)
        report = run(command, options["policy"], files)
        if command == "check":
            print(report)
            return 0
        text = render(report, options["format"])
        if options["out"] is None:
            sys.stdout.write(text)
        else:
            with open(options["out"], "w") as file:
                file.write(text)
        return report.status
    except FileErrors as errors:
        print("\n".join(errors.lines))
        return 1
    except (Usage, OSError) as error:
        print(f"fence: {error or 'wrong usage'}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
