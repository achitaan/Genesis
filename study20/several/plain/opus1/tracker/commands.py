"""The commands, except batch.

Each function here takes an Invocation, checks its values (raising ValueError
if one is wrong) and returns a function that takes the Store, does the work
and returns the lines to print.
"""

from errors import Refused
from model import Event, Issue, Project
from query import parse_query, parse_sorting, sort_issues
from reports.board import GROUPINGS, board_lines
from reports.issue import FORMATS as ISSUE_FORMATS, issue_lines
from reports.listing import FORMATS as LIST_FORMATS, list_lines
from rules.checks import check_labels, check_person, find_issue, find_issue_to_change
from rules.fields import apply_change, parse_change
from values import (
    NOBODY, parse_date, parse_labels, parse_number, parse_priority, parse_text,
    parse_unique_words, parse_word,
)


def _choice(invocation, option, default, choices):
    value = invocation.options.get(option, default)
    if value not in choices:
        raise ValueError(f"{option} cannot be {value!r}")
    return value


def _author(invocation):
    """The person and the day of a change."""
    options = invocation.options
    return parse_word(options["--by"]), parse_date(options["--on"])


def init(invocation):
    [name] = invocation.arguments
    project = Project(
        parse_text(name),
        parse_unique_words(invocation.options["--people"]),
        parse_unique_words(invocation.options.get("--labels", "")),
    )
    if not project.people:
        raise ValueError("a project needs people")

    def run(store):
        if store.has_project():
            raise Refused(f"{store.folder} has a project")
        store.write_project(project)
        return [f"started {project.name}"]

    return run


def new(invocation):
    title = parse_text(invocation.arguments[0])
    person, day = _author(invocation)
    options = invocation.options
    priority = parse_priority(options.get("--priority", "3"))
    owner = parse_word(options["--owner"]) if "--owner" in options else NOBODY
    labels = parse_labels(options.get("--labels", ""))

    def run(store):
        tracker = store.read()
        check_person(tracker.project, person)
        if owner != NOBODY:
            check_person(tracker.project, owner)
        check_labels(tracker.project, labels)
        issue = Issue(
            len(tracker.issues) + 1,
            title,
            priority=priority,
            owner=owner,
            labels=labels,
            events=[Event(day, person, "opened")],
        )
        store.write_issue(issue)
        return [f"added #{issue.id}"]

    return run


def set_fields(invocation):
    number = parse_number(invocation.arguments[0])
    changes = [parse_change(text) for text in invocation.arguments[1:]]
    person, day = _author(invocation)

    def run(store):
        tracker = store.read()
        issue = find_issue_to_change(tracker, number, person, day)
        results = [apply_change(tracker, issue, *change) for change in changes]
        texts = [text for text in results if text is not None]
        if not texts:
            return ["no change"]
        issue.events += [Event(day, person, text) for text in texts]
        store.write_issue(issue)
        return [f"#{number} {text}" for text in texts]

    return run


def say(invocation):
    number = parse_number(invocation.arguments[0])
    text = parse_text(invocation.arguments[1])
    person, day = _author(invocation)

    def run(store):
        issue = find_issue_to_change(store.read(), number, person, day)
        issue.events.append(Event(day, person, f"says {text}"))
        store.write_issue(issue)
        return [f"#{number} noted"]

    return run


def show(invocation):
    number = parse_number(invocation.arguments[0])
    form = _choice(invocation, "--format", "text", ISSUE_FORMATS)

    def run(store):
        tracker = store.read()
        return issue_lines(tracker, find_issue(tracker, number), form)

    return run


def _finder(invocation):
    """Returns a function that takes the tracker and finds the issues."""
    if not invocation.arguments:
        return lambda tracker: tracker.issues
    condition = parse_query(invocation.arguments[0])
    return lambda tracker: [
        issue for issue in tracker.issues if condition(tracker, issue)
    ]


def list_issues(invocation):
    find = _finder(invocation)
    sorting = parse_sorting(invocation.options.get("--sort", "id"))
    form = _choice(invocation, "--format", "table", LIST_FORMATS)
    return lambda store: list_lines(sort_issues(find(store.read()), sorting), form)


def board(invocation):
    find = _finder(invocation)
    grouping = _choice(invocation, "--by", "status", GROUPINGS)

    def run(store):
        tracker = store.read()
        return board_lines(tracker.project, find(tracker), grouping)

    return run
