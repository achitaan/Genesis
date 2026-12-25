"""Reads values from the command line; a wrong form is wrong usage."""

from dates import is_date
from errors import UsageError
from fields import SIMPLE_KINDS, WORDS, OwnField, are_words, is_field_name
from forms import PRIORITIES, is_id, is_name, normalize, split_list
from workflow import is_step_list
from worktime import parse_time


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


def read_field(name: str, kind: str) -> OwnField:
    """The definition of an own field."""
    if not is_field_name(name):
        raise UsageError(f"{name!r} cannot name a field")
    words = split_list(kind)
    if len(words) == 1 and words[0] in SIMPLE_KINDS:
        return OwnField(name, words[0], [])
    if not are_words(words):
        raise UsageError(f"{kind!r} is not a kind")
    return OwnField(name, WORDS, words)


def read_assignment(text: str) -> tuple[str, str]:
    """An argument NAME=VALUE of `new`."""
    name, sign, value = text.partition("=")
    if not sign or not is_field_name(name):
        raise UsageError(f"{text!r} does not give a field a value")
    return (name, value.strip())


def read_date(text: str) -> str:
    if not is_date(text):
        raise UsageError(f"{text!r} is not a date")
    return text


def read_priority(text: str) -> int:
    if text not in PRIORITIES:
        raise UsageError(f"{text!r} is not a priority")
    return int(text)


def read_status(text: str) -> str:
    """A text that may be a status; which there are, only the store tells."""
    if not is_name(text):
        raise UsageError(f"{text!r} is not a status")
    return text


def read_steps(text: str) -> list[str]:
    steps = read_names(text)
    if not is_step_list(steps):
        raise UsageError(f"{text!r} cannot be the steps")
    return steps


def read_id(text: str) -> int:
    if not is_id(text):
        raise UsageError(f"{text!r} is not an ID")
    return int(text)


def read_count(text: str) -> int:
    """A number of things, with the form of an ID."""
    if not is_id(text):
        raise UsageError(f"{text!r} is not a count")
    return int(text)


def read_ids(text: str) -> list[int]:
    numbers = [read_id(part) for part in split_list(text)]
    return sorted(set(numbers))


def read_id_list(text: str) -> list[int]:
    """IDs and ranges `A-B` separated by commas; sorted, each ID once."""
    numbers: set[int] = set()
    for part in split_list(text):
        first, dash, last = part.partition("-")
        low = read_id(first)
        high = read_id(last) if dash else low
        if low > high:
            raise UsageError(f"{part!r} is not a range")
        numbers.update(range(low, high + 1))
    if not numbers:
        raise UsageError("no IDs")
    return sorted(numbers)


def read_time(text: str) -> str:
    if not parse_time(text):
        raise UsageError(f"{text!r} is not a time")
    return text


def read_choice(text: str, choices: list[str]) -> str:
    if text not in choices:
        raise UsageError(f"{text!r} is not one of {', '.join(choices)}")
    return text
