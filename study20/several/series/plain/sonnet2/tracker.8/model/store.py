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


def project_path(folder: str) -> str:
    return folder + "/project.txt"


def archive_folder(folder: str) -> str:
    return folder + "/archive"


def issue_path(folder: str, number: int, archived: bool = False) -> str:
    place = archive_folder(folder) if archived else folder
    return place + "/" + str(number).rjust(4, "0") + ".txt"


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
    while True:
        archived = not os.path.exists(issue_path(folder, number))
        path = issue_path(folder, number, archived)
        if archived and not os.path.exists(path):
            break
        try:
            issue = parse_issue(number, read_file(path), project)
        except FormError:
            raise StoreProblem("broken " + path)
        issue.archived = archived
        issues.append(issue)
        number += 1
    return Store(folder, project, issues)


def move_issue(folder: str, issue: Issue, archived: bool) -> None:
    """Moves the file, unchanged, into the archive or back out of it."""
    if archived:
        os.makedirs(archive_folder(folder), exist_ok=True)
    os.rename(issue_path(folder, issue.number, issue.archived),
              issue_path(folder, issue.number, archived))
    issue.archived = archived


def save_issue(store: Store, issue: Issue) -> None:
    path = issue_path(store.folder, issue.number)
    write_file(path, issue_text(issue, store.project.fields))


def save_project(folder: str, project: Project) -> None:
    write_file(project_path(folder), project_text(project))


def create_project(folder: str, project: Project) -> None:
    os.makedirs(folder, exist_ok=True)
    save_project(folder, project)
