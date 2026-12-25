"""The folder of a project."""
import os
import re

from .errors import Refused, StoreError
from .formats import issue_text, parse_issue, parse_project, project_text

_ISSUE_FILE = re.compile(r"([0-9]{4,})\.txt")


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.project = None
        self.issues = {}  # id -> Issue

    def _path(self, name):
        return self.folder + "/" + name

    def _parse(self, name, parse):
        path = self._path(name)
        try:
            with open(path, encoding="utf-8", errors="surrogateescape",
                      newline="") as handle:
                return parse(handle.read())
        except (OSError, ValueError):
            raise StoreError("broken " + path)

    def read(self):
        """Read and check every file of the store."""
        if not os.path.isfile(self._path("project.txt")):
            raise StoreError("no project in " + self.folder)
        self.project = self._parse("project.txt", parse_project)
        numbers = []
        for name in os.listdir(self.folder):
            match = _ISSUE_FILE.fullmatch(name)
            if match and int(match[1]) and name == "%04d.txt" % int(match[1]):
                numbers.append(int(match[1]))
        # numbers have no gaps, so a missing file counts as broken
        for number in range(1, max(numbers, default=0) + 1):
            self.issues[number] = self._parse(
                "%04d.txt" % number,
                lambda content: parse_issue(number, content))
        return self

    def create(self, project):
        if os.path.exists(self._path("project.txt")):
            raise Refused(self.folder + " has a project")
        os.makedirs(self.folder, exist_ok=True)
        self._write("project.txt", project_text(project))

    def save(self, issue):
        self._write("%04d.txt" % issue.id, issue_text(issue))
        self.issues[issue.id] = issue

    def _write(self, name, content):
        with open(self._path(name), "w", encoding="utf-8",
                  errors="surrogateescape", newline="") as handle:
            handle.write(content)
