"""The commands; each takes its options and the store and returns lines to print."""

import agenda
import history
import reports
import values
from errors import refused
from model import Event, Project


def change(raw):
    """Read `FIELD=VALUE` into (field, value)."""
    name, equals, value = raw.partition("=")
    if not equals or name not in values.FIELDS:
        raise ValueError(raw)
    return name, values.FIELDS[name](value.strip())


def do_init(options, store):
    if not options.people:
        raise ValueError("no people")
    if store.exists():
        raise refused(f"{store.folder} has a project")
    store.save_project(Project(options.name, options.people, options.labels))
    return [f"started {options.name}"]


def do_new(options, store):
    project = store.load()
    issue = project.add(options.on, options.by, options.title, options.priority,
                        options.owner or "", options.due or "", options.labels)
    store.save_issue(issue)
    return [f"added #{issue.id}"]


def _record(options, store, project, issue, texts):
    issue.events += [Event(options.on, options.by, text) for text in texts]
    store.save_issue(issue)


def do_set(options, store):
    project = store.load()
    issue = project.touch(options.id, options.on, options.by)
    texts = [project.change(issue, name, value) for name, value in options.changes]
    texts = [text for text in texts if text]
    if not texts:
        return ["no change"]
    _record(options, store, project, issue, texts)
    return [f"#{issue.id} {text}" for text in texts]


def do_say(options, store):
    project = store.load()
    issue = project.touch(options.id, options.on, options.by)
    _record(options, store, project, issue, [f"says {options.text}"])
    return [f"#{issue.id} noted"]


def do_show(options, store):
    project = store.load()
    return reports.ISSUE_FORMATS[options.format](project, project.issue(options.id))


def _found(options, project):
    issues = project.issues.values()
    return [issue for issue in issues if not options.query or options.query(project, issue)]


def do_list(options, store):
    return reports.LIST_FORMATS[options.format](options.sort(_found(options, store.load())))


def do_agenda(options, store):
    project = store.load()
    return agenda.lines(project, _found(options, project), options.on)


def do_history(options, store):
    if options.first and options.end and options.first > options.end:
        raise ValueError("--from is later than --to")
    project = store.load()
    project.check_person(options.person)
    entries = history.collect(_found(options, project), options.person, options.first,
                              options.end, options.last)
    return history.FORMATS[options.format](project, entries)


def do_board(options, store):
    project = store.load()
    return reports.board(project, _found(options, project), options.by)
