"""fence: check and test firewall policies."""

import sys

from audit import audit
from checks import Meaning, check_sources
from cli import Request, UsageError, parse_arguments
from formats import table_lines
from loader import Unreadable, load, read_lines
from model import Sources
from packets import parse_packets, run_tests
from report import Report
from show import show


def print_lines(lines: list[str]) -> None:
    for line in lines:
        print(line)


def summary(sources: Sources, meaning: Meaning) -> str:
    return ("ok: " + str(sources.files) + " files, " + str(len(meaning.addresses))
            + " addresses, " + str(len(meaning.services)) + " services, "
            + str(len(meaning.policies)) + " policies, " + str(meaning.rule_lines) + " rules")


def deliver(request: Request, report: Report) -> int:
    lines = report.text
    if request.style != "text":
        lines = table_lines(report.keys, report.rows, request.style)
    if not request.has_out:
        print_lines(lines)
        return report.status
    try:
        with open(request.out, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise UsageError()
    return report.status


def execute(request: Request) -> int:
    sources = load(request.files[0])
    meaning = check_sources(sources)
    if len(sources.errors) > 0:
        print_lines(sources.error_lines())
        return 1
    if request.policy not in meaning.policies:
        print("no policy " + request.policy)
        return 1
    if request.command == "check":
        print(summary(sources, meaning))
        return 0
    if request.command == "show":
        return deliver(request, show(meaning, request.policy))
    if request.command == "audit":
        return deliver(request, audit(meaning, request.policy))
    wrong: list[str] = []
    path = request.files[1]
    packets = parse_packets(path, read_lines(path), wrong)
    if len(wrong) > 0:
        print_lines(wrong)
        return 1
    return deliver(request, run_tests(meaning, request.policy, packets))


def main() -> int:
    try:
        return execute(parse_arguments(sys.argv[1:]))
    except UsageError:
        sys.stderr.write("usage: fence check|show|test|audit [options] FILE [PACKETS]\n")
        return 2
    except Unreadable:
        sys.stderr.write("cannot read a file\n")
        return 2


sys.exit(main())
