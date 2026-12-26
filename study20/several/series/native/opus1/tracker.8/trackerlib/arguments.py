"""Splitting a command line and checking the values on it."""
from trackerlib import values
from trackerlib.assignments import Assignment
from trackerlib.errors import usage_error
from trackerlib.fields import is_field_name
from trackerlib.fields import parse_field
from trackerlib.worktime import parse_time

# The options of each command besides --store, then the required ones.
OPTIONS = {
    "init": (["--people", "--labels"], ["--people"]),
    "new": (["--by", "--on", "--priority", "--owner", "--due", "--labels"], ["--by", "--on"]),
    "set": (["--by", "--on"], ["--by", "--on"]),
    "say": (["--by", "--on"], ["--by", "--on"]),
    "show": (["--format"], []),
    "list": (["--sort", "--format", "--all"], []),
    "board": (["--by", "--all"], []),
    "agenda": (["--on"], ["--on"]),
    "history": (["--person", "--from", "--to", "--last", "--format", "--all"], []),
    "field": ([], []),
    "steps": ([], []),
    "work": (["--by", "--on"], ["--by", "--on"]),
    "hours": (["--by", "--from", "--to", "--format", "--all"], []),
    "archive": (["--before", "--dry-run"], ["--before"]),
    "restore": ([], []),
    "batch": ([], []),
}
# The options that have no value.
FLAGS = ["--all", "--dry-run"]
# The least and the most arguments of each command (-1: no limit).
COUNTS = {
    "init": (1, 1), "new": (1, -1), "set": (2, -1), "say": (2, 2),
    "show": (1, 1), "list": (0, 1), "board": (0, 1),
    "agenda": (0, 1), "history": (0, 1), "field": (2, 2), "steps": (1, 1), "archive": (0, 0), "restore": (1, 1),
    "work": (2, 3), "hours": (0, 1), "batch": (0, 0),
}


class CommandLine:
    def __init__(self, command):
        self.command = command
        self.arguments = []
        self.options = {}

    def has(self, name):
        return name in self.options

    def option(self, name, default):
        return self.options.get(name, default)


def split_command_line(argv, in_batch):
    """Sort the words into command, arguments and options."""
    if len(argv) == 0 or argv[0] not in OPTIONS:
        raise usage_error()
    command = argv[0]
    if in_batch and command == "batch":
        raise usage_error()
    allowed, required = OPTIONS[command]
    line = CommandLine(command)
    index = 1
    while index < len(argv):
        word = argv[index]
        index += 1
        if not word.startswith("--"):
            line.arguments.append(word)
            continue
        if word not in allowed and (word != "--store" or in_batch):
            raise usage_error()
        if word in FLAGS:
            line.options[word] = ""
            continue
        if index >= len(argv) or argv[index].startswith("-"):
            raise usage_error()
        line.options[word] = argv[index]
        index += 1
    for name in required:
        if name not in line.options:
            raise usage_error()
    least, most = COUNTS[command]
    count = len(line.arguments)
    if count < least or (most != -1 and count > most):
        raise usage_error()
    return line


def text_value(text):
    result = values.normalize(text)
    if result == "":
        raise usage_error()
    return result


def person_value(text):
    if not values.is_name(text):
        raise usage_error()
    return text


def date_value(text):
    if not values.is_date(text):
        raise usage_error()
    return text


def number_value(text):
    number = values.parse_number(text)
    if number == 0:
        raise usage_error()
    return number


def time_value(text):
    """The minutes of a TIME."""
    minutes = parse_time(text)
    if minutes == 0:
        raise usage_error()
    return minutes


def priority_value(text):
    priority = values.parse_priority(text)
    if priority == 0:
        raise usage_error()
    return priority


def labels_value(text):
    labels = values.parse_labels(text)
    if labels is None:
        raise usage_error()
    return labels


def init_list(text):
    names = values.parse_names(text)
    if names is None or len(set(names)) != len(names):
        raise usage_error()
    return names


def status_value(text):
    """A word that can be a status; only the project tells whether it is one."""
    if not values.is_name(text):
        raise usage_error()
    return text


def steps_value(text):
    steps = values.parse_steps(text)
    if steps is None:
        raise usage_error()
    return steps


def issues_value(text):
    """One or more issue numbers, given as a list of numbers and ranges."""
    numbers = values.parse_ranges(text)
    if numbers is None or len(numbers) == 0:
        raise usage_error()
    return numbers


def ids_value(text):
    numbers = values.parse_ids(text)
    if numbers is None:
        raise usage_error()
    return numbers


def step_value(field, operator, value):
    """The change FIELD+=VALUE or FIELD-=VALUE."""
    change = Assignment(field, operator)
    if value == "":
        raise usage_error()
    if field == "priority":
        change.text = str(priority_value(value))
    elif field == "due":
        change.text = str(number_value(value))
    elif field == "labels":
        change.names = labels_value(value)
    elif field == "needs":
        change.numbers = ids_value(value)
    else:
        raise usage_error()
    return change


def field_definition(name, kind):
    field = parse_field(name, kind)
    if field is None:
        raise usage_error()
    return field


def own_assignment_value(text):
    """The NAME=VALUE that gives an own field of a new issue its value."""
    pieces = text.split("=", 1)
    if len(pieces) != 2 or not is_field_name(pieces[0]):
        raise usage_error()
    change = Assignment(pieces[0], "=")
    change.text = pieces[1].strip()
    return change


def assignment_value(text):
    pieces = text.split("=", 1)
    if len(pieces) != 2:
        raise usage_error()
    field = pieces[0]
    value = pieces[1].strip()
    if field.endswith("+") or field.endswith("-"):
        return step_value(field[:-1], field[-1] + "=", value)
    change = Assignment(field, "=")
    if field == "title":
        change.text = text_value(value)
    elif field == "priority":
        change.text = str(priority_value(value))
    elif field == "owner":
        if value != "":
            change.text = person_value(value)
    elif field == "due":
        if value != "":
            change.text = date_value(value)
    elif field == "labels":
        change.names = labels_value(value)
    elif field == "status":
        change.text = status_value(value)
    elif field == "needs":
        change.numbers = ids_value(value)
    elif is_field_name(field):
        change.text = value
    else:
        raise usage_error()
    return change
