"""The files of a project.

A file has the right form exactly if writing what was read from it gives the
same text again, so reading and writing cannot drift apart.
"""
import os

from . import values
from .errors import StoreError
from .model import Event, Issue, Project, Tracker

PROJECT_FILE = "project.txt"


def issue_file(number):
    return f"{number:04d}.txt"


def format_project(project):
    return (f"name: {project.name}\n"
            f"people: {values.join(project.people)}\n"
            + _field("labels", values.join(project.labels)))


def _field(name, value):
    return f"{name}: {value}\n" if value else f"{name}:\n"


def format_event(event):
    return f"{event.day} {event.person}: {event.text}"


def format_issue(issue):
    return "".join([
        _field("title", issue.title),
        _field("status", issue.status),
        _field("priority", issue.priority),
        _field("owner", issue.owner),
        _field("labels", values.join(issue.labels)),
        _field("needs", values.join(issue.needs)),
        "\n",
        *(format_event(event) + "\n" for event in issue.events),
    ])


def _value(line, name):
    """The value of a `name: value` line."""
    key, separator, value = line.partition(":")
    if key != name or not separator:
        raise ValueError(f"expected {name}")
    return value[1:] if value.startswith(" ") else value


def parse_project(text):
    lines = text.split("\n")
    if len(lines) != 4 or lines[3]:
        raise ValueError("not three lines")
    name = values.parse_text(_value(lines[0], "name"))
    lists = []
    for line, key in zip(lines[1:3], ("people", "labels")):
        items = [values.parse_name(p) for p in values.split_list(_value(line, key))]
        if len(set(items)) != len(items):
            raise ValueError("named twice")
        lists.append(items)
    if not lists[0]:
        raise ValueError("no people")
    return Project(name, *lists)


def _parse_event(line):
    head, _, text = line.partition(": ")
    day, _, person = head.partition(" ")
    return Event(values.parse_date(day), values.parse_name(person),
                 values.parse_text(text))


def parse_issue(number, text):
    lines = text.split("\n")
    if len(lines) < 9 or lines[6] or lines[-1]:
        raise ValueError("wrong layout")
    issue = Issue(
        number,
        title=values.parse_text(_value(lines[0], "title")),
        status=values.parse_status(_value(lines[1], "status")),
        priority=values.parse_priority(_value(lines[2], "priority")),
        owner=values.parse_owner(_value(lines[3], "owner")),
        labels=values.parse_labels(_value(lines[4], "labels")),
        needs=values.parse_ids(_value(lines[5], "needs")),
        events=[_parse_event(line) for line in lines[7:-1]],
    )
    days = [event.day for event in issue.events]
    if days != sorted(days):
        raise ValueError("events out of order")
    return issue


class Store:
    def __init__(self, directory):
        self.directory = directory

    def path(self, name):
        return f"{self.directory}/{name}"

    def has_project(self):
        return os.path.exists(self.path(PROJECT_FILE))

    def load(self):
        if not self.has_project():
            raise StoreError(f"no project in {self.directory}")
        project = self._read(PROJECT_FILE, parse_project, format_project)
        issues = {}
        number = 1
        while os.path.exists(self.path(issue_file(number))):
            issues[number] = self._read(
                issue_file(number),
                lambda text: parse_issue(number, text), format_issue)
            number += 1
        return Tracker(project, issues)

    def _read(self, name, parse, unparse):
        try:
            with open(self.path(name), encoding="utf-8",
                      errors="surrogateescape", newline="") as stream:
                text = stream.read()
            if not text.endswith("\n"):
                text += "\n"
            result = parse(text)
            if unparse(result) != text:
                raise ValueError("not in the exact form")
        except (OSError, ValueError):
            raise StoreError(f"broken {self.path(name)}") from None
        return result

    def save_project(self, project):
        os.makedirs(self.directory, exist_ok=True)
        self._write(PROJECT_FILE, format_project(project))

    def save_issue(self, issue):
        self._write(issue_file(issue.id), format_issue(issue))

    def _write(self, name, text):
        with open(self.path(name), "w", encoding="utf-8",
                  errors="surrogateescape", newline="") as stream:
            stream.write(text)
