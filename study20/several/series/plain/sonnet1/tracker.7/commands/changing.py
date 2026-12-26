"""Reads the arguments of the commands that change the store."""

import changes
from arguments import Arguments
from commands.common import expect_count
from custom import is_field_name, read_kind
from errors import UsageError
from fields import read_change, read_own_value
from values import (
    read_date,
    read_different_names,
    read_id,
    read_id_ranges,
    read_name,
    read_priority,
    read_sorted_names,
    read_steps,
    read_text,
    read_time,
)


def run_init(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 1, 1)
    name = read_text(arguments.positional[0])
    people = read_different_names(arguments.required("--people"))
    if not people:
        raise UsageError("a project needs people")
    labels = read_different_names(arguments.optional("--labels", ""))
    changes.init(folder, name, people, labels)


def run_new(folder: str, arguments: Arguments) -> None:
    if not arguments.positional:
        raise UsageError("the title is missing")
    title = read_text(arguments.positional[0])
    own = [read_own_value(text) for text in arguments.positional[1:]]
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    priority = read_priority(arguments.optional("--priority", "3"))
    owner = ""
    if "--owner" in arguments.options:
        owner = read_name(arguments.options["--owner"])
    labels = read_sorted_names(arguments.optional("--labels", ""))
    due = ""
    if "--due" in arguments.options:
        due = read_date(arguments.options["--due"])
    changes.new(folder, title, person, day, priority, owner, labels, due, own)


def run_set(folder: str, arguments: Arguments) -> None:
    if len(arguments.positional) < 2:
        raise UsageError("too few arguments")
    numbers = read_id_ranges(arguments.positional[0])
    wanted = [read_change(text) for text in arguments.positional[1:]]
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.set_fields(folder, numbers, wanted, person, day)


def run_say(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 2, 2)
    numbers = read_id_ranges(arguments.positional[0])
    text = read_text(arguments.positional[1])
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.say(folder, numbers, text, person, day)


def run_field(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 2, 2)
    name, kind = arguments.positional
    if not is_field_name(name):
        raise UsageError(f"{name!r} cannot be the name of a field")
    own = read_kind(name, kind)
    if own is None:
        raise UsageError(f"{kind!r} is not a kind of field")
    changes.add_field(folder, own)


def run_work(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 2, 3)
    number = read_id(arguments.positional[0])
    time = read_time(arguments.positional[1])
    text = read_text(arguments.positional[2]) if len(arguments.positional) == 3 else ""
    person = read_name(arguments.required("--by"))
    day = read_date(arguments.required("--on"))
    changes.work(folder, number, time, text, person, day)


def run_steps(folder: str, arguments: Arguments) -> None:
    expect_count(arguments, 1, 1)
    changes.set_steps(folder, read_steps(arguments.positional[0]))
