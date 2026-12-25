"""The folder of a project."""
import os

from model.issue import (FormError, Issue, Project, issue_text, parse_issue,
                         parse_project, project_text)


class StoreProblem(Exception):
    """No project, or a broken file; the message is what is printed."""


class Store:
    def __init__(self, folder: str, project: Project, issues: list[Issue]):
        self.folder = folder
        self.project = project
        self.issues = issues

    def find(self, number: int) -> bool:
        return 1 <= number <= len(self.issues)

    def issue(self, number: int) -> Issue:
        return self.issues[number - 1]

    def open_needs(self, issue: Issue) -> list[str]:
        """The needed issues that are not closed, as `#2`."""
        waits: list[str] = []
        for number in issue.needs:
            if self.find(number) and not self.issue(number).closed():
                waits.append("#" + str(number))
        return waits


def project_path(folder: str) -> str:
    return folder + "/project.txt"


def issue_path(folder: str, number: int) -> str:
    return folder + "/" + str(number).rjust(4, "0") + ".txt"


def read_file(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except OSError:
        raise StoreProblem("broken " + path)
    except UnicodeDecodeError:
        raise StoreProblem("broken " + path)


def write_file(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def load_store(folder: str) -> Store:
    path = project_path(folder)
    if not os.path.exists(path):
        raise StoreProblem("no project in " + folder)
    try:
        project = parse_project(read_file(path))
    except FormError:
        raise StoreProblem("broken " + path)
    issues: list[Issue] = []
    number = 1
    while os.path.exists(issue_path(folder, number)):
        path = issue_path(folder, number)
        try:
            issues.append(parse_issue(number, read_file(path), project))
        except FormError:
            raise StoreProblem("broken " + path)
        number += 1
    return Store(folder, project, issues)


def save_issue(store: Store, issue: Issue) -> None:
    path = issue_path(store.folder, issue.number)
    write_file(path, issue_text(issue, store.project))


def save_project(folder: str, project: Project) -> None:
    write_file(project_path(folder), project_text(project))


def create_project(folder: str, project: Project) -> None:
    os.makedirs(folder, exist_ok=True)
    save_project(folder, project)
