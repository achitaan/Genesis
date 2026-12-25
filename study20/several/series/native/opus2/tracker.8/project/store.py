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
        write_text(issue_path(self.folder, issue.number), format_issue(self.project, issue))

    def save_project(self) -> None:
        write_text(self.folder + "/" + PROJECT_FILE, format_project(self.project))

    def save_all(self, issues: list[Issue]) -> None:
        for issue in issues:
            self.save(issue)


    def needed_by_open(self, issue: Issue) -> bool:
        """Whether an issue that is not closed needs this one."""
        return any(not self.issue(number).is_closed() for number in self.needed_by(issue))

    def archive(self, issues: list[Issue]) -> None:
        """Moves the files of issues to the archive, unchanged."""
        os.makedirs(self.folder + "/" + ARCHIVE_FOLDER, exist_ok=True)
        for issue in issues:
            os.rename(issue_path(self.folder, issue.number), archive_path(self.folder, issue.number))
            issue.archived = True

    def restore(self, issues: list[Issue]) -> None:
        """Moves the files of archived issues back, unchanged."""
        for issue in issues:
            os.rename(archive_path(self.folder, issue.number), issue_path(self.folder, issue.number))
            issue.archived = False


def issue_path(folder: str, number: int) -> str:
    return folder + "/" + issue_file(number)


def archive_path(folder: str, number: int) -> str:
    return folder + "/" + ARCHIVE_FOLDER + "/" + issue_file(number)


def issue_file(number: int) -> str:
    return f"{number:04d}.txt"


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
        path = issue_path(folder, number)
        archived = not os.path.isfile(path)
        if archived:
            path = archive_path(folder, number)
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
