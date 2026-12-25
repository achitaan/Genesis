"""The command line of each command: what it takes and how it is checked.

parse() does all checks of the usage and returns a function of the store that
runs the command.
"""
from . import changes, query, values
from .errors import UsageError
from .reports import board, listing, show
from .sorting import parse_sort, sort_issues


def _checked(parse, text):
    try:
        return parse(text)
    except ValueError as failure:
        raise UsageError(str(failure)) from None


def _people(text):
    names = [values.parse_name(part) for part in values.split_list(text)]
    if not names or len(set(names)) != len(names):
        raise ValueError("people must be named once each, at least one")
    return names


def _project_labels(text):
    names = [values.parse_name(part) for part in values.split_list(text)]
    if len(set(names)) != len(names):
        raise ValueError("label named twice")
    return names


def _choice(choices, text):
    if text not in choices:
        raise UsageError(f"unknown choice {text}")
    return text


def _author(options):
    return (_checked(values.parse_name, options["--by"]),
            _checked(values.parse_date, options["--on"]))


def _init(arguments, options):
    name = _checked(values.parse_text, arguments[0])
    people = _checked(_people, options["--people"])
    labels = _checked(_project_labels, options.get("--labels", ""))
    return lambda store: changes.init(store, name, people, labels)


def _new(arguments, options):
    title = _checked(values.parse_text, arguments[0])
    by, on = _author(options)
    priority = _checked(values.parse_priority, options.get("--priority", "3"))
    owner = ""
    if "--owner" in options:
        owner = _checked(values.parse_name, options["--owner"])
    labels = _checked(values.parse_labels, options.get("--labels", ""))
    return lambda store: changes.new(store, title, by, on, priority, owner, labels)


def _set(arguments, options):
    number = _checked(values.parse_id, arguments[0])
    by, on = _author(options)
    updates = []
    for word in arguments[1:]:
        name, separator, value = word.partition("=")
        if not separator or name not in changes.FIELD_PARSERS:
            raise UsageError(f"wrong change {word}")
        updates.append((name, _checked(changes.FIELD_PARSERS[name], value.strip())))
    return lambda store: changes.set_fields(store, number, updates, by, on)


def _say(arguments, options):
    number = _checked(values.parse_id, arguments[0])
    text = _checked(values.parse_text, arguments[1])
    by, on = _author(options)
    return lambda store: changes.say(store, number, text, by, on)


def _show(arguments, options):
    number = _checked(values.parse_id, arguments[0])
    report = show.FORMATS[_choice(show.FORMATS, options.get("--format", "text"))]

    def run(store):
        tracker = store.load()
        report(tracker, changes.find_issue(tracker, number))

    return run


def _found(tracker, test):
    """The issues that pass the query, in order of their ids."""
    return [i for i in tracker.issues.values() if test is None or test(tracker, i)]


def _query(arguments):
    return query.parse(arguments[0]) if arguments else None


def _list(arguments, options):
    test = _query(arguments)
    order = parse_sort(options.get("--sort", "id"))
    report = listing.FORMATS[_choice(listing.FORMATS, options.get("--format", "table"))]

    def run(store):
        report(sort_issues(_found(store.load(), test), order))

    return run


def _board(arguments, options):
    test = _query(arguments)
    by = _choice(board.GROUPINGS, options.get("--by", "status"))

    def run(store):
        tracker = store.load()
        board.board(tracker.project, _found(tracker, test), by)

    return run


# name: (builder, least arguments, most arguments, required options, other options)
COMMANDS = {
    "init": (_init, 1, 1, ("--people",), ("--labels",)),
    "new": (_new, 1, 1, ("--by", "--on"), ("--priority", "--owner", "--labels")),
    "set": (_set, 2, None, ("--by", "--on"), ()),
    "say": (_say, 2, 2, ("--by", "--on"), ()),
    "show": (_show, 1, 1, (), ("--format",)),
    "list": (_list, 0, 1, (), ("--sort", "--format")),
    "board": (_board, 0, 1, (), ("--by",)),
}
