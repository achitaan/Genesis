"""Check and test firewall policies."""
import os
import sys

from checks import Checker
from model import PolicySet
from options import Options, UsageError, parse_options
from packets import PacketFile
from reader import Reader, Unreadable, read_text
from report import Report, audit_report, show_report, test_report
from rules import rules_of

OK = 0
WRONG_FILES = 1
WRONG_USAGE = 2
FINDINGS = 3


def print_lines(lines: list[str]) -> None:
    for line in lines:
        print(line)


def summary(policy_set: PolicySet) -> str:
    rules = 0
    for policy in policy_set.policies:
        for line in policy.lines:
            if line.use == "":
                rules += 1
    return (f"ok: {len(policy_set.files)} files, {len(policy_set.addresses)} addresses, "
            f"{len(policy_set.services)} services, {len(policy_set.policies)} policies, "
            f"{rules} rules")


def write_report(report: Report, options: Options) -> None:
    lines = report.lines(options.form)
    if not options.has_out:
        print_lines(lines)
        return
    with open(options.out, "w", encoding="utf-8") as file:
        for line in lines:
            file.write(line + "\n")


def execute(options: Options) -> int:
    reader = Reader()
    reader.read(os.path.normpath(options.files[0]))
    errors = reader.errors.texts()
    checker = Checker(reader.result)
    if len(errors) == 0:
        errors = checker.check()
    if len(errors) == 0 and options.policy not in checker.policies:
        errors = ["no policy " + options.policy]
    if len(errors) > 0:
        print_lines(errors)
        return WRONG_FILES
    if options.command == "check":
        print(summary(reader.result))
        return OK
    policy = checker.policies[options.policy]
    rules = rules_of(checker, policy)
    if options.command == "show":
        write_report(show_report(policy, rules), options)
        return OK
    if options.command == "test":
        packet_file = PacketFile(options.files[1], read_text(options.files[1]))
        if len(packet_file.errors) > 0:
            print_lines(packet_file.errors)
            return WRONG_FILES
        write_report(test_report(policy, rules, packet_file.packets), options)
        return OK
    report = audit_report(checker, policy, rules)
    write_report(report, options)
    return FINDINGS if len(report.rows) > 0 else OK


def main() -> int:
    try:
        return execute(parse_options(sys.argv[1:]))
    except UsageError as error:
        print("fence: " + str(error), file=sys.stderr)
    except Unreadable as error:
        print("fence: cannot read " + str(error), file=sys.stderr)
    except OSError:
        print("fence: cannot write the report", file=sys.stderr)
    return WRONG_USAGE


if __name__ == "__main__":
    sys.exit(main())
