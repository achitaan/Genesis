"""Carries out the commands, except for batch."""

from changes import (
    run_archive,
    run_field,
    run_new,
    run_restore,
    run_say,
    run_set,
    run_steps,
    run_work,
)
from commandline import Request, parse_command_line
from errors import Refusal, StoreError, UsageError
from project.files import Project
from project.rules import require_person
from project.store import Store, create_store, read_store
from queries.sorting import check_sort_keys, sort_issues
from reports.agenda import agenda_report
from reports.board import board_report, check_grouping
from reports.entries import collect_entries
from reports.history import history_report
from reports.hours import hours_report
from reports.listing import list_report
from reports.show import show_report


class Result:
    """What a run gives: stdout, the exit status, and text for stderr."""

    def __init__(self, output: str, status: int, complaint: str) -> None:
        self.output = output
        self.status = status
        self.complaint = complaint


def run_words(words: list[str]) -> Result:
    """Runs one command line from its words."""
    try:
        return Result(run(parse_command_line(words)), 0, "")
    except UsageError as error:
        return Result("", 2, "tracker: " + error.message + "\n")
    except StoreError as error:
        return Result(error.message + "\n", 3, "")
    except Refusal as error:
        return Result("refused: " + error.reason + "\n", 4, "")


def run(request: Request) -> str:
    if request.command == "init":
        create_store(request.folder, Project(request.text, request.people, request.labels))
        return f"started {request.text}\n"
    store = read_store(request.folder)
    if request.command == "steps":
        return run_steps(store, request.steps)
    if request.command == "field":
        return run_field(store, request.field)
    if request.command == "new":
        return run_new(store, request)
    if request.command == "set":
        return run_set(store, request)
    if request.command == "say":
        return run_say(store, request)
    if request.command == "work":
        return run_work(store, request)
    if request.command == "show":
        return show_report(store, store.issue(request.numbers[0]), request.format)
    if request.command == "archive":
        return run_archive(store, request)
    if request.command == "restore":
        return run_restore(store, request.numbers)
    return run_query(store, request)


def run_query(store: Store, request: Request) -> str:
    """The commands that report on the issues found by a query."""
    request.query.check(store.project)
    shown = store.issues
    if "--all" not in request.flags:
        shown = [issue for issue in store.issues if not issue.archived]
    found = [issue for issue in shown if request.query.matches(issue, store)]
    if request.command == "history":
        if request.events.person != "":
            require_person(store.project, request.events.person)
        entries = collect_entries(found, request.events)
        return history_report(store.project, entries, request.format)
    if request.command == "hours":
        entries = collect_entries(found, request.events)
        return hours_report(store.project, entries, request.grouping, request.format)
    if request.command == "agenda":
        return agenda_report(store, found, request.day)
    if request.command == "board":
        check_grouping(store.project, request.grouping)
        return board_report(store, found, request.grouping)
    check_sort_keys(store.project, request.sort_keys)
    ordered = sort_issues(store.project, found, request.sort_keys)
    return list_report(store.project, ordered, request.format)
