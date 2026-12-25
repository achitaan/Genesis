"""Reads values from the command line; a wrong form is wrong usage."""

from errors import UsageError
from forms import PRIORITIES, is_date, is_id, is_name, normalize, split_list
from times import parse_time
from workflow import are_steps


def read_text(text: str) -> str:
    result = normalize(text)
    if not result:
        raise UsageError("a text is empty")
    return result


def read_name(text: str) -> str:
    """A person or a label."""
    if not is_name(text):
        raise UsageError(f"{text!r} is not a name")
    return text


def read_names(text: str) -> list[str]:
    """A list of names in the order given."""
    return [read_name(part) for part in split_list(text)]


def read_different_names(text: str) -> list[str]:
    names = read_names(text)
    if len(set(names)) != len(names):
        raise UsageError(f"{text!r} names something twice")
    return names


def read_sorted_names(text: str) -> list[str]:
    return sorted(set(read_names(text)))


def read_date(text: str) -> str:
    if not is_date(text):
        raise UsageError(f"{text!r} is not a date")
    return text


def read_priority(text: str) -> int:
    if text not in PRIORITIES:
        raise UsageError(f"{text!r} is not a priority")
    return int(text)


def read_id(text: str) -> int:
    if not is_id(text):
        raise UsageError(f"{text!r} is not an ID")
    return int(text)


def read_ids(text: str) -> list[int]:
    numbers = [read_id(part) for part in split_list(text)]
    return sorted(set(numbers))


def read_choice(text: str, choices: list[str]) -> str:
    if text not in choices:
        raise UsageError(f"{text!r} is not one of {', '.join(choices)}")
    return text


def read_count(text: str) -> int:
    """A number from 1 to 9999, of the same form as an ID."""
    if not is_id(text):
        raise UsageError(f"{text!r} is not a number from 1 to 9999")
    return int(text)


def read_id_ranges(text: str) -> list[int]:
    """A list of IDs and ranges `A-B`, as sorted numbers; it must not be empty."""
    numbers: set[int] = set()
    for part in split_list(text):
        first, dash, last = part.partition("-")
        start = read_id(first)
        end = read_id(last) if dash else start
        if start > end:
            raise UsageError(f"{part!r} is not a range")
        numbers.update(range(start, end + 1))
    if not numbers:
        raise UsageError("no ID is given")
    return sorted(numbers)


def read_time(text: str) -> str:
    """A TIME, returned as written."""
    if parse_time(text) is None:
        raise UsageError(f"{text!r} is not a time")
    return text


def read_steps(text: str) -> list[str]:
    steps = split_list(text)
    if not are_steps(steps):
        raise UsageError(f"{text!r} cannot be the steps of a project")
    return steps
