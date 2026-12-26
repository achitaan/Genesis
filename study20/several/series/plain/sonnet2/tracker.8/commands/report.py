"""The commands that only read: show, list and board."""
import sys

from commands.checks import Refused
from commands.columns import columns
from commands.json_text import issue_list, issue_object
from model.custom import FieldDef
from model.issue import Issue, join_ids
from model.store import Store
from model.worktime import format_time
from query.nodes import matches
from query.order import sort_issues
from request import Request


def listed(items: list[str]) -> str:
    return ", ".join(items) if len(items) > 0 else "none"


def facts(store: Store, issue: Issue) -> list[list[str]]:
    """The pairs of name and value that `show` prints."""
    needs: list[str] = []
    for number in issue.needs:
        state = store.issue(number).status if store.find(number) else "unknown"
        needs.append("#" + str(number) + " " + state)
    needed_by: list[str] = []
    for other in store.issues:
        if issue.number in other.needs:
            needed_by.append("#" + str(other.number))
    pairs = [
        ["status", issue.status],
        ["priority", str(issue.priority)],
        ["owner", issue.owner if issue.owner != "" else "none"],
        ["due", issue.due if issue.due != "" else "none"],
        ["labels", listed(issue.labels)],
        ["needs", listed(needs)],
        ["needed by", listed(needed_by)],
        ["worked", format_time(issue.minutes())],
    ]
    for definition in store.project.fields:
        pairs.append([definition.name, issue.values.get(definition.name, "none")])
    return pairs


def show_text(store: Store, issue: Issue) -> str:
    mark = " (archived)" if issue.archived else ""
    text = "#" + str(issue.number) + " " + issue.title + mark + "\n"
    for pair in facts(store, issue):
        text += pair[0] + ": " + pair[1] + "\n"
    text += "\n"
    for event in issue.events:
        text += event.day + " " + event.person + ": " + event.text + "\n"
    return text


def show_markdown(store: Store, issue: Issue) -> str:
    mark = ", archived" if issue.archived else ""
    text = "# " + issue.title + " (#" + str(issue.number) + mark + ")\n\n"
    text += "| Field | Value |\n| --- | --- |\n"
    for pair in facts(store, issue):
        text += "| " + pair[0] + " | " + pair[1] + " |\n"
    day = ""
    for event in issue.events:
        if event.day != day:
            day = event.day
            text += "\n## " + day + "\n\n"
        text += "- **" + event.person + "** " + event.text + "\n"
    return text


def show(store: Store, request: Request) -> int:
    if not store.find(request.number):
        raise Refused("no issue " + str(request.number))
    issue = store.issue(request.number)
    if request.format == "json":
        text = issue_object(issue, store.project.fields, True, "") + "\n"
    elif request.format == "markdown":
        text = show_markdown(store, issue)
    else:
        text = show_text(store, issue)
    sys.stdout.write(text)
    return 0


def found_issues(store: Store, request: Request) -> list[Issue]:
    """What the QUERY finds; archived issues only with --all."""
    return [issue for issue in store.issues
            if (request.include_archived or not issue.archived)
            and matches(request.query, issue, store.issues)]


def table(issues: list[Issue]) -> str:
    text = ""
    if len(issues) > 0:
        rows: list[list[str]] = [["ID", "PRI", "STATUS", "OWNER", "TITLE"]]
        for issue in issues:
            owner = issue.owner if issue.owner != "" else "none"
            rows.append([str(issue.number), str(issue.priority), issue.status,
                         owner, issue.title])
        text = columns(rows)
    return text + str(len(issues)) + " issues\n"


def csv_field(value: str) -> str:
    if "," in value or '"' in value:
        return '"' + value.replace('"', '""') + '"'
    return value


def csv(issues: list[Issue], fields: list[FieldDef]) -> str:
    heading = ["id", "title", "status", "priority", "owner", "due", "labels", "needs",
               "created", "updated", "minutes"]
    text = ",".join(heading + [definition.name for definition in fields]) + "\n"
    for issue in issues:
        values = [str(issue.number), issue.title, issue.status, str(issue.priority),
                  issue.owner, issue.due, ", ".join(issue.labels), join_ids(issue.needs),
                  issue.created(), issue.updated(), str(issue.minutes())]
        values += [issue.values.get(definition.name, "") for definition in fields]
        text += ",".join([csv_field(value) for value in values]) + "\n"
    return text


def list_issues(store: Store, request: Request) -> int:
    issues = sort_issues(found_issues(store, request), request.sort,
                         store.project)
    if request.format == "json":
        text = issue_list(issues, store.project.fields) + "\n"
    elif request.format == "csv":
        text = csv(issues, store.project.fields)
    else:
        text = table(issues)
    sys.stdout.write(text)
    return 0


def groups_of(issue: Issue, group: str) -> list[str]:
    if group == "status":
        return [issue.status]
    if group == "priority":
        return [str(issue.priority)]
    if group == "owner":
        return [issue.owner if issue.owner != "" else "none"]
    if group != "label":
        return [issue.values.get(group, "none")]
    return issue.labels if len(issue.labels) > 0 else ["none"]


def group_names(store: Store, group: str) -> list[str]:
    if group == "status":
        return store.project.statuses()
    if group == "priority":
        return ["1", "2", "3", "4", "5"]
    if group == "owner":
        return store.project.people + ["none"]
    if group == "label":
        return store.project.labels + ["none"]
    own = store.project.find_field(group)
    assert own is not None
    return own.words + ["none"]


def board(store: Store, request: Request) -> int:
    issues = found_issues(store, request)
    text = store.project.name + "\n"
    for name in group_names(store, request.group):
        members = ["#" + str(issue.number) for issue in issues
                   if name in groups_of(issue, request.group)]
        text += name + ": " + str(len(members))
        if len(members) > 0:
            text += " (" + ", ".join(members) + ")"
        text += "\n"
    sys.stdout.write(text)
    return 0
