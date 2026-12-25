"""Splits a command line into arguments, options with a value and flags."""

from errors import UsageError


class Arguments:
    def __init__(self) -> None:
        self.positional: list[str] = []
        self.options: dict[str, str] = {}
        self.flags: set[str] = set()


def split_arguments(words: list[str], options: list[str], flags: list[str]) -> Arguments:
    """Sorts the words after the command; `options` take a value, `flags` do not."""
    result = Arguments()
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if word in flags:
            result.flags.add(word)
        elif word in options:
            if index == len(words):
                raise UsageError(f"{word} needs a value")
            result.options[word] = words[index]
            index += 1
        elif word.startswith("-"):
            raise UsageError(f"unknown option {word}")
        else:
            result.positional.append(word)
    return result
