"""Reading and writing the files of a project."""

import os

from errors import StoreError
from store.fileformat import format_issue, format_project, parse_issue, parse_project
from textio import read_text, write_text

PROJECT_FILE = "project.txt"


class Folder:
    def __init__(self, path):
        self.path = path

    def has_project(self):
        return os.path.exists(self._file(PROJECT_FILE))

    def load(self):
        """The project with all its issues."""
        if not self.has_project():
            raise StoreError(f"no project in {self.path}")
        project = self._read(PROJECT_FILE, parse_project)
        while os.path.exists(self._file(_issue_file(project.next_id))):
            number = project.next_id
            project.issues.append(self._read(_issue_file(number), lambda text: parse_issue(number, text)))
        return project

    def create(self, project):
        os.makedirs(self.path, exist_ok=True)
        write_text(self._file(PROJECT_FILE), format_project(project))

    def save_issue(self, issue):
        write_text(self._file(_issue_file(issue.id)), format_issue(issue))

    def _file(self, name):
        return f"{self.path}/{name}"

    def _read(self, name, parse):
        try:
            return parse(read_text(self._file(name)))
        except (OSError, ValueError):
            raise StoreError(f"broken {self._file(name)}") from None


def _issue_file(number):
    return f"{number:04d}.txt"
