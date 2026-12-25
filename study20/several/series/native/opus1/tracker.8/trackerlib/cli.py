"""Running one command, or a batch of them."""
import sys

from trackerlib import agenda
from trackerlib import archive
from trackerlib import arguments
from trackerlib import changes
from trackerlib import history
from trackerlib import hours
from trackerlib import reports
from trackerlib.errors import Failure
from trackerlib.errors import usage_error
from trackerlib.fields import is_field_name
from trackerlib.query import parse_query
from trackerlib.shell import split_words

SHOW_STYLES = ["text", "markdown", "json"]
LIST_STYLES = ["table", "csv", "json"]
HOURS_STYLES = ["table", "csv"]
HISTORY_STYLES = ["text", "markdown", "json", "summary"]


def run_init(line, folder):
    name = arguments.text_value(line.arguments[0])
    people = arguments.init_list(line.option("--people", ""))
    labels = arguments.init_list(line.option("--labels", ""))
    if len(people) == 0:
        raise usage_error()
    return changes.init_project(folder, name, people, labels)


def run_new(line, folder):
    title = arguments.text_value(line.arguments[0])
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    priority = arguments.priority_value(line.option("--priority", "3"))
    owner = ""
    if line.has("--owner"):
        owner = arguments.person_value(line.option("--owner", ""))
    labels = arguments.labels_value(line.option("--labels", ""))
    due = ""
    if line.has("--due"):
        due = arguments.date_value(line.option("--due", ""))
    own_values = [arguments.own_assignment_value(text) for text in line.arguments[1:]]
    return changes.add_issue(folder, title, priority, owner, due, labels, own_values, person, day)


def run_set(line, folder):
    numbers = arguments.issues_value(line.arguments[0])
    assignments = [arguments.assignment_value(text) for text in line.arguments[1:]]
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    return changes.change_issues(folder, numbers, assignments, person, day)


def run_say(line, folder):
    numbers = arguments.issues_value(line.arguments[0])
    text = arguments.text_value(line.arguments[1])
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    return changes.add_comment(folder, numbers, text, person, day)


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
        if key not in reports.SORT_KEYS and not is_field_name(key):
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
    return reports.list_issues(folder, query, line.has("--all"), keys, style)


def run_board(line, folder):
    query = query_of(line)
    by = line.option("--by", "status")
    if by not in reports.GROUPINGS and not is_field_name(by):
        raise usage_error()
    return reports.board(folder, query, line.has("--all"), by)


def run_agenda(line, folder):
    query = query_of(line)
    today = arguments.date_value(line.option("--on", ""))
    return agenda.agenda(folder, query, today)


def period_of(line):
    """The values of --from and --to, empty where the option is missing."""
    first_day = ""
    if line.has("--from"):
        first_day = arguments.date_value(line.option("--from", ""))
    last_day = ""
    if line.has("--to"):
        last_day = arguments.date_value(line.option("--to", ""))
    if first_day != "" and last_day != "" and first_day > last_day:
        raise usage_error()
    return first_day, last_day


def run_history(line, folder):
    query = query_of(line)
    person = ""
    if line.has("--person"):
        person = arguments.person_value(line.option("--person", ""))
    first_day, last_day = period_of(line)
    last = 0
    if line.has("--last"):
        last = arguments.number_value(line.option("--last", ""))
    style = line.option("--format", "text")
    if style not in HISTORY_STYLES:
        raise usage_error()
    selection = history.Selection(person, first_day, last_day, last)
    return history.history(folder, query, line.has("--all"), selection, style)


def run_field(line, folder):
    return changes.add_field(folder, arguments.field_definition(line.arguments[0], line.arguments[1]))


def run_steps(line, folder):
    return changes.set_steps(folder, arguments.steps_value(line.arguments[0]))


def run_work(line, folder):
    number = arguments.number_value(line.arguments[0])
    minutes = arguments.time_value(line.arguments[1])
    text = ""
    if len(line.arguments) > 2:
        text = arguments.text_value(line.arguments[2])
    person = arguments.person_value(line.option("--by", ""))
    day = arguments.date_value(line.option("--on", ""))
    return changes.add_work(folder, number, minutes, text, person, day)


def run_hours(line, folder):
    query = query_of(line)
    first_day, last_day = period_of(line)
    by = line.option("--by", "person")
    style = line.option("--format", "table")
    if by not in hours.GROUPINGS or style not in HOURS_STYLES:
        raise usage_error()
    selection = history.Selection("", first_day, last_day, 0)
    return hours.hours(folder, query, line.has("--all"), selection, by, style)


def run_archive(line, folder):
    before = arguments.date_value(line.option("--before", ""))
    return archive.archive(folder, before, line.has("--dry-run"))


def run_restore(line, folder):
    return archive.restore(folder, arguments.issues_value(line.arguments[0]))


def execute(line, folder):
    """Run a command other than batch and return the lines to print."""
    command = line.command
    if command == "init":
        return run_init(line, folder)
    if command == "new":
        return run_new(line, folder)
    if command == "set":
        return run_set(line, folder)
    if command == "say":
        return run_say(line, folder)
    if command == "show":
        return run_show(line, folder)
    if command == "list":
        return run_list(line, folder)
    if command == "agenda":
        return run_agenda(line, folder)
    if command == "history":
        return run_history(line, folder)
    if command == "field":
        return run_field(line, folder)
    if command == "steps":
        return run_steps(line, folder)
    if command == "archive":
        return run_archive(line, folder)
    if command == "restore":
        return run_restore(line, folder)
    if command == "work":
        return run_work(line, folder)
    if command == "hours":
        return run_hours(line, folder)
    return run_board(line, folder)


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
