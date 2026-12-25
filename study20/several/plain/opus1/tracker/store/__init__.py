"""The folder with the files of a project."""

import os

from errors import StoreError
from model import Tracker
from store.forms import issue_text, parse_issue, parse_project, project_text


class Store:
    def __init__(self, folder):
        self.folder = folder
        self._project_path = f"{folder}/project.txt"

    def _issue_path(self, number):
        return f"{self.folder}/{number:04d}.txt"

    def has_project(self):
        return os.path.exists(self._project_path)

    def read(self):
        """Returns the Tracker in the folder; raises StoreError."""
        if not self.has_project():
            raise StoreError(f"no project in {self.folder}")
        tracker = Tracker(_read(self._project_path, parse_project))
        number = 1
        while os.path.exists(self._issue_path(number)):
            path = self._issue_path(number)
            tracker.issues.append(_read(path, lambda text: parse_issue(number, text)))
            number += 1
        return tracker

    def write_project(self, project):
        os.makedirs(self.folder, exist_ok=True)
        _write(self._project_path, project_text(project))

    def write_issue(self, issue):
        _write(self._issue_path(issue.id), issue_text(issue))


def _read(path, parse):
    try:
        with open(path, "rb") as file:
            return parse(file.read().decode("utf-8", "surrogateescape"))
    except (OSError, ValueError):
        raise StoreError(f"broken {path}") from None


def _write(path, text):
    with open(path, "wb") as file:
        file.write(text.encode("utf-8", "surrogateescape"))
