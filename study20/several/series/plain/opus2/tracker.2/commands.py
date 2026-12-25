"""Carries out the commands, except for batch."""

from commandline import Request, parse_command_line
from errors import Refusal, StoreError, UsageError
from project.files import Project
from project.history import select_events
from project.issue import Event, Issue
from project.rules import apply_edit, check_due, issue_to_change, require_labels, require_person
from project.store import Store, create_store, read_store
from queries.sorting import sort_issues
from reports.agenda import agenda_report
from reports.board import board_report
from reports.history import history_report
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
    if request.command == "show":
        return show_report(store, store.issue(request.number), request.format)
    if request.command == "history" and request.event_filter.person != "":
        require_person(store.project, request.event_filter.person)
    found = [issue for issue in store.issues if request.query.matches(issue, store)]
    if request.command == "board":
        return board_report(store, found, request.grouping)
    if request.command == "agenda":
        return agenda_report(store, found, request.day)
    if request.command == "history":
        entries = select_events(found, request.event_filter)
        return history_report(store.project, entries, request.format)
    return list_report(sort_issues(found, request.sort_keys), request.format)


def run_new(store: Store, request: Request) -> str:
    require_person(store.project, request.person)
    if request.owner != "":
        require_person(store.project, request.owner)
    require_labels(store.project, request.labels)
    check_due(request.due, request.day)
    issue = Issue(len(store.issues) + 1, request.text)
    issue.priority = request.priority
    issue.owner = request.owner
    issue.due = request.due
    issue.labels = request.labels
    issue.events.append(Event(request.day, request.person, "opened"))
    store.save(issue)
    return f"added #{issue.number}\n"


def run_say(store: Store, request: Request) -> str:
    issue = issue_to_change(store, request.number, request.person, request.day)
    issue.events.append(Event(request.day, request.person, "says " + request.text))
    store.save(issue)
    return f"#{issue.number} noted\n"


def run_set(store: Store, request: Request) -> str:
    issue = issue_to_change(store, request.number, request.person, request.day)
    lines: list[str] = []
    for edit in request.edits:
        if apply_edit(store, issue, edit, request.person, request.day):
            lines.append(f"#{issue.number} {issue.events[-1].text}\n")
    if not lines:
        return "no change\n"
    store.save(issue)
    return "".join(lines)
