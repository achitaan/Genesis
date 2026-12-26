"""The commands; each takes its options and the store and returns lines to print."""

import agenda
import fields
import history
import hours
import reports
import values
from errors import refused
from model import Event, Project, ids


def own_value(raw):
    """Read `NAME=VALUE` for an own field into (name, text)."""
    name, equals, value = raw.partition("=")
    if not equals:
        raise ValueError(raw)
    return fields.field_name(name), value.strip()


def change(raw):
    """Read `FIELD=VALUE`, `FIELD+=VALUE` or `FIELD-=VALUE` into (field, sign, value)."""
    name, equals, value = raw.partition("=")
    if equals and name[-1:] in ("+", "-") and name[:-1] in values.STEPS:
        return name[:-1], name[-1], values.STEPS[name[:-1]](value.strip())
    if equals and name not in values.FIELDS:
        return fields.field_name(name), "", value.strip()
    if not equals:
        raise ValueError(raw)
    return name, "", values.FIELDS[name](value.strip())


def do_init(options, store):
    if not options.people:
        raise ValueError("no people")
    if store.exists():
        raise refused(f"{store.folder} has a project")
    store.save_project(Project(options.name, options.people, options.labels))
    return [f"started {options.name}"]


def do_field(options, store):
    project = store.load()
    project.add_field(fields.Field(options.name, *options.kind))
    store.save_project(project)
    return [f"added field {options.name}"]


def do_steps(options, store):
    project = store.load()
    if not project.set_steps(options.steps):
        return ["no change"]
    store.save_project(project)
    return ["steps " + " -> ".join(["open", *project.steps, "done"])]


def do_new(options, store):
    project = store.load()
    issue = project.add(options.on, options.by, options.title, options.priority,
                        options.owner or "", options.due or "", options.labels, options.own)
    store.save_issue(issue)
    return [f"added #{issue.id}"]


def _record(options, issue, texts):
    issue.events += [Event(options.on, options.by, text) for text in texts]


def _save(store, issues):
    """Write only when nothing has been refused for any of the issues."""
    for issue in issues:
        store.save_issue(issue)


def do_set(options, store):
    project = store.load()
    changed, lines = [], []
    for number in options.ids:
        issue = project.touch(number, options.on, options.by)
        texts = [project.change(issue, name, sign, value, options.by)
                 for name, sign, value in options.changes]
        texts = [text for text in texts if text]
        if texts:
            _record(options, issue, texts)
            changed.append(issue)
            lines += [f"#{number} {text}" for text in texts]
    _save(store, changed)
    return lines or ["no change"]


def do_say(options, store):
    project = store.load()
    issues = []
    for number in options.ids:
        issues.append(project.touch(number, options.on, options.by))
        _record(options, issues[-1], [f"says {options.text}"])
    _save(store, issues)
    return [f"#{issue.id} noted" for issue in issues]


def do_work(options, store):
    project = store.load()
    issue = project.touch(options.id, options.on, options.by)
    project.check_work(options.by, options.on, options.time)
    time = values.show_time(options.time)
    lines = []
    if issue.status == "open":
        begun = project.change(issue, "status", "", project.steps[0], options.by)
        _record(options, issue, [begun])
        lines.append(f"#{issue.id} {begun}")
    _record(options, issue, [f"worked {time}: {options.text}" if options.text else f"worked {time}"])
    _save(store, [issue])
    return lines + [f"#{issue.id} worked {time}, {values.show_time(issue.minutes)} in all"]


def do_archive(options, store):
    issues = store.load().to_archive(options.before)
    if not issues:
        return ["nothing to archive"]
    names = ids(issue.id for issue in issues)
    if options.dry_run:
        return [f"would archive {names}"]
    for issue in issues:
        store.move(issue)
    return [f"archived {names}"]


def do_restore(options, store):
    project = store.load()
    issues = [project.in_archive(number) for number in options.ids]
    for issue in issues:
        store.move(issue)
    return [f"#{issue.id} restored" for issue in issues]


def do_show(options, store):
    project = store.load()
    return reports.ISSUE_FORMATS[options.format](project, project.issue(options.id))


def _found(options, project, archived=False):
    """The issues of the query; archived ones only if they are asked for."""
    issues = [issue for issue in project.issues.values() if archived or not issue.archived]
    if not options.query:
        return issues
    options.query.check(project)
    return [issue for issue in issues if options.query.test(project, issue)]


def do_list(options, store):
    project = store.load()
    issues = options.sort(project, _found(options, project, options.all))
    return reports.LIST_FORMATS[options.format](project, issues)


def do_agenda(options, store):
    project = store.load()
    return agenda.lines(project, _found(options, project), options.on)


def _check_period(options):
    if options.first and options.end and options.first > options.end:
        raise ValueError("--from is later than --to")


def do_hours(options, store):
    _check_period(options)
    project = store.load()
    entries = history.collect(_found(options, project, options.all), None, options.first, options.end)
    return hours.FORMATS[options.format](project, options.by, entries)


def do_history(options, store):
    _check_period(options)
    project = store.load()
    issues = _found(options, project, options.all)
    project.check_person(options.person)
    entries = history.collect(issues, options.person, options.first,
                              options.end, options.last)
    return history.FORMATS[options.format](project, entries)


def do_board(options, store):
    project = store.load()
    issues = _found(options, project, options.all)
    return reports.board(project, issues, *reports.grouping(project, options.by))
