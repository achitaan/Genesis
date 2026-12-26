"""Splitting a command line and checking the values on it."""
from trackerlib import values
from trackerlib.assignments import ADJUSTABLE_FIELDS
from trackerlib.assignments import Adjustment
from trackerlib.assignments import Assignment
from trackerlib.assignments import OwnAssignment
from trackerlib.board import GROUPINGS
from trackerlib.errors import usage_error
from trackerlib.ownfields import is_field_name
from trackerlib.ownfields import parse_kind
from trackerlib.sorting import SORT_KEYS
from trackerlib.worktime import parse_time
from trackerlib.workflow import parse_steps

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
    "agenda": (0, 1), "history": (0, 1), "field": (2, 2),
    "steps": (1, 1), "work": (2, 3), "hours": (0, 1), "archive": (0, 0), "restore": (1, 1),
    "batch": (0, 0),
}


class CommandLine:
    def __init__(self, command):
        self.command = command
        self.arguments = []
        self.options = {}

    def option(self, name, default):
        return self.options.get(name, default)

    def has(self, name):
        return name in self.options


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


def name_value(text):
    """A person, a label or a status."""
    if not values.is_name(text):
        raise usage_error()
    return text


def date_value(text):
    if not values.is_date(text):
        raise usage_error()
    return text


def time_value(text):
    minutes = parse_time(text)
    if minutes == 0:
        raise usage_error()
    return minutes


def number_value(text):
    number = values.parse_number(text)
    if number == 0:
        raise usage_error()
    return number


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


def ids_value(text):
    numbers = values.parse_ids(text)
    if numbers is None:
        raise usage_error()
    return numbers


def id_ranges_value(text):
    numbers = values.parse_id_ranges(text)
    if numbers is None:
        raise usage_error()
    return numbers


def adjustment_value(field, sign, value):
    """The FIELD+=VALUE or FIELD-=VALUE of `set`."""
    if field not in ADJUSTABLE_FIELDS:
        raise usage_error()
    parts = []
    amount = 0
    if field == "labels" or field == "needs":
        parts = labels_value(value) if field == "labels" else ids_value(value)
        if len(parts) == 0:
            raise usage_error()
    elif field == "priority":
        amount = priority_value(value)
    else:
        amount = number_value(value)
    return Adjustment(field, sign, parts, amount)


def split_assignment(text):
    """The part before the first `=` and the value after it."""
    pieces = text.split("=", 1)
    if len(pieces) != 2:
        raise usage_error()
    return pieces[0], pieces[1].strip()


def own_assignment_value(text):
    """One NAME=VALUE of `new`, which takes own fields only."""
    name, value = split_assignment(text)
    if not is_field_name(name):
        raise usage_error()
    return OwnAssignment(name, value)


def assignment_value(text):
    """One change of `set`, absolute or relative."""
    field, value = split_assignment(text)
    if field.endswith("+"):
        return adjustment_value(field[:-1], 1, value)
    if field.endswith("-"):
        return adjustment_value(field[:-1], -1, value)
    change = Assignment(field)
    if field == "title":
        change.text = text_value(value)
    elif field == "priority":
        change.text = str(priority_value(value))
    elif field == "owner":
        if value != "":
            change.text = name_value(value)
    elif field == "due":
        if value != "":
            change.text = date_value(value)
    elif field == "labels":
        change.names = labels_value(value)
    elif field == "status":
        change.text = name_value(value)
    elif field == "needs":
        change.numbers = ids_value(value)
    elif is_field_name(field):
        return OwnAssignment(field, value)
    else:
        raise usage_error()
    return change


def steps_value(text):
    steps = parse_steps(text)
    if steps is None:
        raise usage_error()
    return steps


def own_field_value(name, kind):
    """The field that the command `field` defines."""
    field = parse_kind(name, kind)
    if field is None or not is_field_name(name):
        raise usage_error()
    return field


def sort_keys(text):
    """The (name, descending) pairs of --sort."""
    keys = []
    if text.strip() == "":
        return keys
    for part in text.split(","):
        key = part.strip()
        descending = key.endswith(":desc")
        if descending:
            key = key[:-5]
        if key not in SORT_KEYS and not is_field_name(key):
            raise usage_error()
        keys.append((key, descending))
    return keys


def grouping_value(text):
    if text not in GROUPINGS and not is_field_name(text):
        raise usage_error()
    return text
