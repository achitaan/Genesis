"""Reads and writes the folder of a project."""

import os

from errors import StoreError
from fileform import BrokenFile, read_lines, write_lines
from issue_file import issue_lines, parse_issue
from model import Issue, Project
from project_file import parse_project, project_lines

PROJECT_FILE = "project.txt"
ARCHIVE_FOLDER = "archive"


def _project_path(folder: str) -> str:
    return f"{folder}/{PROJECT_FILE}"


def _issue_path(folder: str, number: int, archived: bool) -> str:
    if archived:
        folder = f"{folder}/{ARCHIVE_FOLDER}"
    return f"{folder}/{str(number).rjust(4, '0')}.txt"


def project_exists(folder: str) -> bool:
    return os.path.exists(_project_path(folder))


def load_project(folder: str) -> Project:
    """Reads the whole store; raises StoreError if that is not possible."""
    if not project_exists(folder):
        raise StoreError(f"no project in {folder}")
    path = _project_path(folder)
    try:
        project = parse_project(read_lines(path))
        number = 1
        while True:
            archived = not os.path.exists(_issue_path(folder, number, False))
            path = _issue_path(folder, number, archived)
            if not os.path.exists(path):
                break
            issue = parse_issue(number, read_lines(path), project)
            issue.archived = archived
            project.issues.append(issue)
            number += 1
    except BrokenFile:
        raise StoreError(f"broken {path}")
    return project


def save_project(folder: str, project: Project) -> None:
    """Writes project.txt, making the folder if needed."""
    os.makedirs(folder, exist_ok=True)
    write_lines(_project_path(folder), project_lines(project))


def save_issue(folder: str, project: Project, issue: Issue) -> None:
    path = _issue_path(folder, issue.number, issue.archived)
    write_lines(path, issue_lines(issue, project.fields))


def move_issue(folder: str, issue: Issue, archived: bool) -> None:
    """Moves the file of the issue into the archive or out of it, unchanged."""
    target = _issue_path(folder, issue.number, archived)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    os.rename(_issue_path(folder, issue.number, issue.archived), target)
    issue.archived = archived
