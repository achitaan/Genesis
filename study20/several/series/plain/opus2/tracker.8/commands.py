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
from project.history import select_events
from project.rules import require_person
from project.store import Store, create_store, read_store
from queries.sorting import check_sort_keys, sort_issues
from reports.agenda import agenda_report
from reports.board import board_report, check_grouping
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
    if request.command == "new":
        return run_new(store, request)
    if request.command == "set":
        return run_set(store, request)
    if request.command == "say":
        return run_say(store, request)
    if request.command == "work":
        return run_work(store, request)
    if request.command == "steps":
        return run_steps(store, request)
    if request.command == "field":
        return run_field(store, request)
    if request.command == "archive":
        return run_archive(store, request)
    if request.command == "restore":
        return run_restore(store, request)
    if request.command == "show":
        return show_report(store, store.issue(request.number), request.format)
    return run_report(store, request)


def run_report(store: Store, request: Request) -> str:
    """The commands that take a query."""
    project = store.project
    request.query.check(project)
    candidates = [
        issue for issue in store.issues if request.with_archived or not issue.archived
    ]
    found = [issue for issue in candidates if request.query.matches(issue, store)]
    if request.command == "board":
        check_grouping(project, request.grouping)
        return board_report(store, found, request.grouping)
    if request.command == "agenda":
        return agenda_report(store, found, request.day)
    if request.command == "history":
        if request.event_filter.person != "":
            require_person(project, request.event_filter.person)
        entries = select_events(found, request.event_filter)
        return history_report(project, entries, request.format)
    if request.command == "hours":
        entries = select_events(found, request.event_filter)
        return hours_report(project, entries, request.grouping, request.format)
    check_sort_keys(project, request.sort_keys)
    issues = sort_issues(project, found, request.sort_keys)
    return list_report(project, issues, request.format)
