"""What the commands share in reading their arguments."""

from arguments import Arguments
from errors import UsageError
from model import Issue, Project
from query.conditions import Condition, Everything
from query.parser import parse_query


def expect_count(arguments: Arguments, least: int, most: int) -> None:
    if not least <= len(arguments.positional) <= most:
        raise UsageError("wrong number of arguments")


def query_argument(arguments: Arguments) -> Condition:
    expect_count(arguments, 0, 1)
    if arguments.positional:
        return parse_query(arguments.positional[0])
    return Everything()


def find_issues(project: Project, condition: Condition) -> list[Issue]:
    """The issues the query finds; refuses one that does not go with the project."""
    condition.check(project)
    return [issue for issue in project.issues if condition.holds(issue, project)]


def reported_issues(project: Project, condition: Condition, arguments: Arguments) -> list[Issue]:
    """The issues a report is about: archived ones only with --all."""
    found = find_issues(project, condition)
    if "--all" in arguments.flags:
        return found
    return [issue for issue in found if not issue.archived]
