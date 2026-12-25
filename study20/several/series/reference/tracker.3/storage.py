"""Keeping a project in a folder of text files."""

import os
import re

import values
from errors import BROKEN_STORE, Stop
from model import Event, Issue, Project

EVENT = re.compile(r"(\S+) ([^ :]+): (.+)")
PROJECT_FIELDS = {"name": values.text, "people": values.names, "labels": values.names}


def _broken(path):
    return Stop(BROKEN_STORE, [f"broken {path}"])


def _read_fields(lines, readers):
    """Read `name: value` lines: those of readers, in order; some may be left out."""
    written = {line.partition(":")[0] for line in lines}
    readers = {name: read for name, read in readers.items()
               if name not in values.LEFT_OUT or name in written}
    found = {}
    for (name, read), line in zip(readers.items(), lines, strict=True):
        written, _, value = line.partition(":")
        if written != name:
            raise ValueError(line)
        found[name] = read(value.strip())
        if name in values.LEFT_OUT and not found[name]:
            raise ValueError(line)
    return found


def _field_lines(owner, names):
    return [f"{name}: {values.show(getattr(owner, name))}".rstrip() for name in names
            if name not in values.LEFT_OUT or getattr(owner, name)]


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.project_path = f"{folder}/project.txt"

    def exists(self):
        return os.path.exists(self.project_path)

    def issue_path(self, number):
        return f"{self.folder}/{number:04d}.txt"

    def load(self):
        if not self.exists():
            raise Stop(BROKEN_STORE, [f"no project in {self.folder}"])
        try:
            project = Project(**_read_fields(self._lines(self.project_path), PROJECT_FIELDS))
        except ValueError:
            raise _broken(self.project_path)
        while os.path.exists(self.issue_path(len(project.issues) + 1)):
            number = len(project.issues) + 1
            try:
                project.issues[number] = self._read_issue(number)
            except ValueError:
                raise _broken(self.issue_path(number))
        return project

    def _read_issue(self, number):
        lines = self._lines(self.issue_path(number))
        count = lines.index("")
        issue = Issue(number, **_read_fields(lines[:count], values.FIELDS))
        if len(lines) < count + 2:
            raise ValueError("no events")
        for line in lines[count + 1:]:
            match = EVENT.fullmatch(line)
            if not match:
                raise ValueError(line)
            issue.events.append(Event(values.day(match[1]), values.name(match[2]), match[3]))
        return issue

    @staticmethod
    def _lines(path):
        with open(path, encoding="ascii") as handle:
            return handle.read().splitlines()

    @staticmethod
    def _write(path, lines):
        with open(path, "w", encoding="ascii", newline="\n") as handle:
            handle.write("".join(line + "\n" for line in lines))

    def save_project(self, project):
        os.makedirs(self.folder, exist_ok=True)
        self._write(self.project_path, _field_lines(project, PROJECT_FIELDS))

    def save_issue(self, issue):
        events = [f"{event.day} {event.person}: {event.text}" for event in issue.events]
        lines = _field_lines(issue, values.FIELDS) + [""] + events
        self._write(self.issue_path(issue.id), lines)
