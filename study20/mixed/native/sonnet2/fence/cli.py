"""The command line and the four commands."""
import sys

from analysis import Evaluator, check_circles, check_empty, check_names, policy_rules
from audit import audit
from loader import clean_path, load_program, read_text
from packets import decide, read_packets
from report import audit_report, show_report, test_report

COMMANDS = ("check", "show", "test", "audit")


class Arguments:
    def __init__(self):
        self.command = ""
        self.policy = "main"
        self.style = "text"
        self.out = None
        self.files = []


def fail(message):
    """Wrong usage, or a file that cannot be read or written."""
    sys.stderr.write("fence: " + message + "\n")
    sys.exit(2)


def parse_arguments(words):
    arguments = Arguments()
    if len(words) == 0 or words[0] not in COMMANDS:
        fail("expected check, show, test or audit")
    arguments.command = words[0]
    i = 1
    while i < len(words) and words[i].startswith("-"):
        option = words[i]
        allowed = option == "-p" or (arguments.command != "check"
                                     and (option == "-f" or option == "-o"))
        if not allowed or i + 1 >= len(words):
            fail("wrong option " + option)
        value = words[i + 1]
        if option == "-p":
            arguments.policy = value
        elif option == "-f":
            arguments.style = value
        else:
            arguments.out = value
        i += 2
    arguments.files = words[i:]
    for word in arguments.files:
        if word.startswith("-"):
            fail("options stand before the files")
    wanted = 2 if arguments.command == "test" else 1
    if len(arguments.files) != wanted:
        fail("wrong number of files")
    if arguments.style not in ("text", "csv", "json"):
        fail("unknown format " + arguments.style)
    return arguments


def stop_on(program, failures):
    """Prints the errors of a stage, if it has any, and ends the program."""
    if len(failures) == 0:
        return
    for failure in sorted(failures, key=lambda f: (f.file_number, f.number)):
        print(failure.place + ": " + failure.message)
    sys.exit(1)


def emit(arguments, lines):
    if arguments.out is None:
        for line in lines:
            print(line)
        return
    try:
        with open(arguments.out, "wb") as handle:
            text = "".join([line + "\n" for line in lines])
            handle.write(text.encode("utf-8", "surrogateescape"))
    except OSError:
        fail("cannot write " + arguments.out)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    arguments = parse_arguments(sys.argv[1:])
    path = arguments.files[0]
    text = None
    if path != "":
        path = clean_path(path)
        text = read_text(path)
    if text is None:
        fail("cannot read " + arguments.files[0])
    program = load_program(path, text)
    stop_on(program, program.syntax_errors)
    stop_on(program, program.item_errors)
    stop_on(program, check_names(program))
    stop_on(program, check_circles(program))
    rules_by_place = {}
    stop_on(program, check_empty(program, Evaluator(program), rules_by_place))
    if arguments.policy not in program.defined("policy"):
        print("no policy " + arguments.policy)
        sys.exit(1)
    command = arguments.command
    if command == "check":
        print("ok: %d files, %d addresses, %d services, %d policies, %d rules" % (
            len(program.files),
            len(program.defined("address")),
            len(program.defined("service")),
            len(program.defined("policy")),
            len(rules_by_place)))
        return
    rules = policy_rules(program, arguments.policy, rules_by_place)
    default = program.defined("policy")[arguments.policy].action
    if command == "show":
        emit(arguments, show_report(rules, default, arguments.style))
    elif command == "test":
        name = arguments.files[1]
        packet_text = read_text(name)
        if packet_text is None:
            fail("cannot read " + name)
        packets, errors = read_packets(name, packet_text)
        if len(errors) > 0:
            for error in errors:
                print(error)
            sys.exit(1)
        for packet in packets:
            decide(packet, rules, default)
        emit(arguments, test_report(packets, arguments.style))
    else:
        findings = audit(program, arguments.policy, rules)
        emit(arguments, audit_report(findings, len(rules), arguments.style))
        if len(findings) > 0:
            sys.exit(3)
