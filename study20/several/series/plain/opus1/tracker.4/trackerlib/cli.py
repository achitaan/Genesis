"""Running one command, or a batch of them."""
import sys

from trackerlib import agenda
from trackerlib import arguments
from trackerlib import changes
from trackerlib import history
from trackerlib import reports
from trackerlib.errors import Failure
from trackerlib.errors import usage_error
from trackerlib.query import parse_query
from trackerlib.shell import split_words

SHOW_STYLES = ["text", "markdown", "json"]
LIST_STYLES = ["table", "csv", "json"]
GROUPINGS = ["status", "priority", "owner", "label"]


def run_init(line, folder):
    name = arguments.text_value(line.arguments[0])
    people = arguments.init_list(line.option("--people", ""))
    labels = arguments.init_list(line.option("--labels", ""))
    if len(people) == 0:
        raise usage_error()
    return changes.init_project(folder, name, people, labels)


def optional_value(line, name, check, default):
    """The checked value of an option, or `default` if it is not given."""
    if name not in line.options:
        return default
    return check(line.option(name, ""))


def run_new(line, folder):
    title = arguments.text_value(line.arguments[0])
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    priority = arguments.priority_value(line.option("--priority", "3"))
    owner = optional_value(line, "--owner", arguments.person_value, "")
    due = optional_value(line, "--due", arguments.date_value, "")
    labels = arguments.labels_value(line.option("--labels", ""))
    return changes.add_issue(folder, title, priority, owner, due, labels, person, day)


def run_set(line, folder):
    numbers = arguments.id_ranges_value(line.arguments[0])
    assignments = [arguments.assignment_value(text) for text in line.arguments[1:]]
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    return changes.change_issues(folder, numbers, assignments, person, day)


def run_say(line, folder):
    numbers = arguments.id_ranges_value(line.arguments[0])
    text = arguments.text_value(line.arguments[1])
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    return changes.add_comments(folder, numbers, text, person, day)


def run_show(line, folder):
    number = arguments.number_value(line.arguments[0])
    style = line.option("--format", "text")
    if style not in SHOW_STYLES:
        raise usage_error()
    return reports.show(folder, number, style)


def sort_keys(text):
    keys = []
    if text.strip() == "":
        return keys
    for part in text.split(","):
        key = part.strip()
        descending = key.endswith(":desc")
        if descending:
            key = key[:-5]
        if key not in reports.SORT_KEYS:
            raise usage_error()
        keys.append((key, descending))
    return keys


def query_of(line):
    if len(line.arguments) == 0:
        return None
    return parse_query(line.arguments[0])


def run_list(line, folder):
    query = query_of(line)
    keys = sort_keys(line.option("--sort", "id"))
    style = line.option("--format", "table")
    if style not in LIST_STYLES:
        raise usage_error()
    return reports.list_issues(folder, query, keys, style)


def run_board(line, folder):
    query = query_of(line)
    by = line.option("--by", "status")
    if by not in GROUPINGS:
        raise usage_error()
    return reports.board(folder, query, by)


def run_agenda(line, folder):
    query = query_of(line)
    day = arguments.date_value(line.option("--on", ""))
    return agenda.agenda(folder, query, day)


def run_history(line, folder):
    query = query_of(line)
    person = optional_value(line, "--person", arguments.person_value, "")
    first_day = optional_value(line, "--from", arguments.date_value, "")
    last_day = optional_value(line, "--to", arguments.date_value, "")
    last_count = optional_value(line, "--last", arguments.number_value, 0)
    style = line.option("--format", "text")
    if style not in history.STYLES or (last_day != "" and first_day > last_day):
        raise usage_error()
    selection = history.Selection(person, first_day, last_day, last_count)
    return history.history(folder, query, selection, style)


def run_field(line, folder):
    return changes.add_field(folder, arguments.own_field_value(line.arguments[0], line.arguments[1]))


RUNNERS = {
    "init": run_init,
    "new": run_new,
    "set": run_set,
    "say": run_say,
    "show": run_show,
    "list": run_list,
    "board": run_board,
    "agenda": run_agenda,
    "history": run_history,
    "field": run_field,
}


def execute(line, folder):
    """Run a command other than batch and return the lines to print."""
    return RUNNERS[line.command](line, folder)


def print_failure(failure):
    if failure.message != "":
        print(failure.message)


def run_batch(folder):
    text = sys.stdin.read()
    number = 0
    for raw in text.split("\n"):
        number += 1
        stripped = raw.strip()
        if stripped == "" or stripped.startswith("#"):
            continue
        try:
            line = arguments.split_command_line(split_words(raw), True)
            for output in execute(line, folder):
                print(output)
        except Failure as failure:
            print_failure(failure)
            print("stopped at line " + str(number))
            return failure.status
    return 0


def run(argv):
    try:
        line = arguments.split_command_line(argv, False)
        folder = line.option("--store", "issues")
        if folder == "":
            raise usage_error()
        if line.command == "batch":
            return run_batch(folder)
        output = execute(line, folder)
    except Failure as failure:
        print_failure(failure)
        return failure.status
    for text in output:
        print(text)
    return 0
