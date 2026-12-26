"""Check and test firewall policies.

This file starts the program and runs the commands. The work is divided over
  cli.py        the command line
  intervals.py  sets of numbers as ranges
  items.py      addresses and services: reading and writing them
  model.py      what policy files consist of
  reader.py     reads policy files (first stage of errors)
  checker.py    checks names and sets (the other stages of errors)
  policy.py     the rules of one policy and what they decide
  packets.py    reads files of packets
  reports.py    the reports in all their formats
"""
import sys

sys.dont_write_bytecode = True      # leave no files behind

import checker
import packets
import reports
from cli import UsageError, parse_arguments
from errors import ContentError
from policy import RuleSet
from reader import read_policies


def run_check(source):
    return [f"ok: {len(source.files)} files, {len(source.of_group('address'))}"
            f" addresses, {len(source.of_group('service'))} services,"
            f" {len(source.policies)} policies, {len(source.rules)} rules"]


def run(options):
    """Return the lines to print or to write to OUT, and the exit status."""
    source = read_policies(options.files[0])
    checker.check(source)
    chosen = source.find("policy", options.policy)
    if chosen is None:
        raise ContentError([f"no policy {options.policy}"])
    if options.command == "check":
        return run_check(source), 0
    rules = RuleSet(chosen, source)
    status = 0
    if options.command == "show":
        report = reports.show(rules)
    elif options.command == "test":
        report = reports.test(rules, packets.read_packets(options.files[1]))
    else:
        report = reports.audit(rules, source)
        status = 3 if report.records else 0
    return report.lines(options.format), status


def main():
    sys.setrecursionlimit(1_000_000)    # names may lead to names many times
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        options = parse_arguments(sys.argv[1:])
        lines, status = run(options)
        text = "".join(line + "\n" for line in lines)
        if options.out is None:
            print(text, end="")
        else:
            with open(options.out, "w", encoding="utf-8",
                      errors="surrogateescape", newline="\n") as file:
                file.write(text)
        return status
    except ContentError as error:
        print("\n".join(error.lines))
        return 1
    except (UsageError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
