"""The folder with the project and its issues."""

import os

from errors import Refusal, StoreError
from project.files import Project, format_issue, format_project, parse_issue, parse_project
from project.issue import Issue

PROJECT_FILE = "project.txt"
ARCHIVE_FOLDER = "archive"


class Store:
    """The whole content of the folder."""

    def __init__(self, folder: str, project: Project, issues: list[Issue]) -> None:
        self.folder = folder
        self.project = project
        self.issues = issues  # by number, without a gap

    def has(self, number: int) -> bool:
        return 1 <= number <= len(self.issues)

    def issue(self, number: int) -> Issue:
        if not self.has(number):
            raise Refusal(f"no issue {number}")
        return self.issues[number - 1]

    def open_needs(self, issue: Issue) -> list[int]:
        """The issues that this one waits for."""
        return [number for number in issue.needs if not self.issue(number).is_closed()]

    def needed_by(self, issue: Issue) -> list[int]:
        return [other.number for other in self.issues if issue.number in other.needs]

    def save(self, issue: Issue) -> None:
        path = issue_path(self.folder, issue.number, issue.archived)
        write_text(path, format_issue(self.project, issue))

    def save_project(self) -> None:
        write_text(self.folder + "/" + PROJECT_FILE, format_project(self.project))

    def save_all(self, issues: list[Issue]) -> None:
        for issue in issues:
            self.save(issue)


    def move_all(self, issues: list[Issue], archived: bool) -> None:
        """Moves the files of the issues to the archive or back from it."""
        if archived:
            os.makedirs(self.folder + "/" + ARCHIVE_FOLDER, exist_ok=True)
        for issue in issues:
            old_path = issue_path(self.folder, issue.number, issue.archived)
            os.rename(old_path, issue_path(self.folder, issue.number, archived))
            issue.archived = archived


def issue_path(folder: str, number: int, archived: bool) -> str:
    if archived:
        folder += "/" + ARCHIVE_FOLDER
    return f"{folder}/{number:04d}.txt"


def read_store(folder: str) -> Store:
    path = folder + "/" + PROJECT_FILE
    if not os.path.isfile(path):
        raise StoreError("no project in " + folder)
    project = parse_project(read_text(path))
    if project is None:
        raise StoreError("broken " + path)
    issues: list[Issue] = []
    while True:
        number = len(issues) + 1
        path = issue_path(folder, number, False)
        archived = not os.path.isfile(path)
        if archived:
            path = issue_path(folder, number, True)
            if not os.path.isfile(path):
                return Store(folder, project, issues)
        issue = parse_issue(project, number, read_text(path))
        if issue is None:
            raise StoreError("broken " + path)
        issue.archived = archived
        issues.append(issue)


def create_store(folder: str, project: Project) -> None:
    path = folder + "/" + PROJECT_FILE
    if os.path.exists(path):
        raise Refusal(folder + " has a project")
    os.makedirs(folder, exist_ok=True)
    write_text(path, format_project(project))


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as file:
        return file.read()


def write_text(path: str, content: str) -> None:
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)
