"""Keeping a project in a folder of text files."""

import os
import re

import fields
import values
from errors import BROKEN_STORE, Stop
from model import WORKED, Event, Issue, Project

EVENT = re.compile(r"(\S+) ([^ :]+): (.+)")
WORK = re.compile(rf"{WORKED}(?=[0-9]){values.TIME.pattern}(: .+)?")
OWN_FIELD = re.compile(r"field ([^ :]+): (.+)")
PROJECT_FIELDS = {"name": values.text, "people": values.names, "labels": values.names}
STEPS = "steps: "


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

    def issue_path(self, number, archived=False):
        return f"{self.folder}/{'archive/' if archived else ''}{number:04d}.txt"

    def _place(self, number):
        """(path, whether that is in the archive) of an issue, None if there is none."""
        for archived in (False, True):
            path = self.issue_path(number, archived)
            if os.path.exists(path):
                return path, archived
        return None

    def load(self):
        if not self.exists():
            raise Stop(BROKEN_STORE, [f"no project in {self.folder}"])
        try:
            lines = self._lines(self.project_path)
            count = len(PROJECT_FIELDS)
            project = Project(**_read_fields(lines[:count], PROJECT_FIELDS))
            if lines[count:] and lines[count].startswith(STEPS):
                project.steps = values.steps(lines[count][len(STEPS):])
                count += 1
            for line in lines[count:]:
                self._read_own_field(project, line)
        except ValueError:
            raise _broken(self.project_path)
        while place := self._place(len(project.issues) + 1):
            number = len(project.issues) + 1
            try:
                project.issues[number] = self._read_issue(project, number, *place)
            except ValueError:
                raise _broken(place[0])
        return project

    @staticmethod
    def _read_own_field(project, line):
        match = OWN_FIELD.fullmatch(line)
        if not match or match[1] in project.fields:
            raise ValueError(line)
        project.add_field(fields.Field(fields.field_name(match[1]), *fields.kind(match[2])))

    @staticmethod
    def _read_own_values(project, issue, lines):
        names = [line.partition(":")[0] for line in lines]
        if names != [name for name in project.fields if name in names]:
            raise ValueError("fields")
        for name, line in zip(names, lines):
            issue.own[name] = project.fields[name].read(line.partition(":")[2].strip())
            if issue.own[name] is None:
                raise ValueError(line)

    def _read_issue(self, project, number, path, archived):
        lines = self._lines(path)
        count = lines.index("")
        own = next((i for i, line in enumerate(lines) if line.startswith("needs:")), count) + 1
        issue = Issue(number, **_read_fields(lines[:own], values.FIELDS))
        issue.archived = archived
        if issue.status not in project.statuses:
            raise ValueError(issue.status)
        self._read_own_values(project, issue, lines[own:count])
        if len(lines) < count + 2:
            raise ValueError("no events")
        for line in lines[count + 1:]:
            match = EVENT.fullmatch(line)
            if not match:
                raise ValueError(line)
            issue.events.append(Event(values.day(match[1]), values.name(match[2]), match[3]))
            if match[3].startswith(WORKED) and not WORK.fullmatch(match[3]):
                raise ValueError(line)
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
        own = [f"field {field.name}: {field.show()}" for field in project.fields.values()]
        steps = [STEPS + values.show(project.steps)]
        if project.steps == values.DEFAULT_STEPS:
            steps = []
        self._write(self.project_path, _field_lines(project, PROJECT_FIELDS) + steps + own)

    def move(self, issue):
        """Move an issue into the archive or back."""
        os.makedirs(f"{self.folder}/archive", exist_ok=True)
        os.rename(self.issue_path(issue.id, issue.archived),
                  self.issue_path(issue.id, not issue.archived))
        issue.archived = not issue.archived

    def save_issue(self, issue):
        events = [f"{event.day} {event.person}: {event.text}" for event in issue.events]
        own = [f"{name}: {value}" for name, value in issue.own.items()]
        lines = _field_lines(issue, values.FIELDS) + own + [""] + events
        self._write(self.issue_path(issue.id), lines)
