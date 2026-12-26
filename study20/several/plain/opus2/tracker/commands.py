"""Carrying out the requests of the command line, except batch."""

import commandline
from errors import Refused
from model.issue import Event, Issue
from model.project import Project
from query.sorting import sort_issues
from reports.board import board_text
from reports.listing import LIST_FORMATS
from reports.show import SHOW_FORMATS
from rules.checks import require_change_allowed, require_issue, require_labels, require_person
from rules.fields import change_field
from values import NOBODY


def run_request(request, folder):
    """Carry out a request in the folder of a project and return what is to be printed."""
    return _COMMANDS[type(request)](request, folder)


def _init(request, folder):
    if folder.has_project():
        raise Refused(f"{folder.path} has a project")
    folder.create(Project(request.name, request.people, request.labels))
    return f"started {request.name}"


def _new(request, folder):
    project = folder.load()
    require_person(project, request.person)
    if request.owner != NOBODY:
        require_person(project, request.owner)
    require_labels(project, request.labels)
    issue = Issue(
        id=project.next_id,
        title=request.title,
        priority=request.priority,
        owner=request.owner,
        labels=request.labels,
        events=[Event(request.day, request.person, "opened")],
    )
    folder.save_issue(issue)
    return f"added #{issue.id}"


def _set(request, folder):
    project = folder.load()
    issue = require_change_allowed(project, request.id, request.person, request.day)
    changes = [
        change_field(project, issue, name, value, request.person, request.day)
        for name, value in request.changes
    ]
    events = [event for event in changes if event is not None]
    if not events:
        return "no change"
    folder.save_issue(issue)
    return "\n".join(f"#{issue.id} {event.text}" for event in events)


def _say(request, folder):
    project = folder.load()
    issue = require_change_allowed(project, request.id, request.person, request.day)
    issue.events.append(Event(request.day, request.person, f"says {request.text}"))
    folder.save_issue(issue)
    return f"#{issue.id} noted"


def _show(request, folder):
    project = folder.load()
    return SHOW_FORMATS[request.format](project, require_issue(project, request.id))


def _list(request, folder):
    issues = _find(folder.load(), request.condition)
    return LIST_FORMATS[request.format](sort_issues(issues, request.sort_keys))


def _board(request, folder):
    project = folder.load()
    return board_text(project, _find(project, request.condition), request.grouping)


def _find(project, condition):
    return [issue for issue in project.issues if condition(project, issue)]


_COMMANDS = {
    commandline.InitRequest: _init,
    commandline.NewRequest: _new,
    commandline.SetRequest: _set,
    commandline.SayRequest: _say,
    commandline.ShowRequest: _show,
    commandline.ListRequest: _list,
    commandline.BoardRequest: _board,
}
