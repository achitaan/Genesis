"""The commands.

Each gets its values already checked, as a Request, and returns what it
prints.
"""
from .model import Event, Project
from .reports import board, listing, show, to_lines
from .rules import change, changeable_issue, find_issue, open_issue
from .sorting import sort
from .store import Store


def init(request):
    project = Project(request.args["name"], request.args["people"],
                      request.args.get("labels", []))
    Store(request.store).create(project)
    return "started %s\n" % project.name


def new(request):
    store = Store(request.store).read()
    args = request.args
    issue = open_issue(store, args["title"], args["by"], args["on"],
                       args.get("priority", 3), args.get("owner", ""),
                       args.get("labels", []))
    store.save(issue)
    return "added #%d\n" % issue.id


def set_fields(request):
    store = Store(request.store).read()
    number, by, day = (request.args[k] for k in ("id", "by", "on"))
    issue = changeable_issue(store, number, by, day)
    done = change(store, issue, request.args["assignments"])
    if not done:
        return "no change\n"
    issue.events += [Event(day, by, text) for text in done]
    store.save(issue)
    return to_lines("#%d %s" % (number, text) for text in done)


def say(request):
    store = Store(request.store).read()
    number, by, day = (request.args[k] for k in ("id", "by", "on"))
    issue = changeable_issue(store, number, by, day)
    issue.events.append(Event(day, by, "says " + request.args["text"]))
    store.save(issue)
    return "#%d noted\n" % number


def show_issue(request):
    store = Store(request.store).read()
    issue = find_issue(store, request.args["id"])
    return show.render(issue, store.issues, request.args.get("format", "text"))


def _found(request):
    """The store and the issues the query finds, by id."""
    store = Store(request.store).read()
    matches = request.args.get("query", lambda issue, issues: True)
    return store, [i for _, i in sorted(store.issues.items())
                   if matches(i, store.issues)]


def list_issues(request):
    _, issues = _found(request)
    issues = sort(issues, request.args.get("sort", []))
    return listing.render(issues, request.args.get("format", "table"))


def show_board(request):
    store, issues = _found(request)
    return board.render(store.project, issues,
                        request.args.get("by", "status"))


COMMANDS = {"init": init, "new": new, "set": set_fields, "say": say,
            "show": show_issue, "list": list_issues, "board": show_board}
