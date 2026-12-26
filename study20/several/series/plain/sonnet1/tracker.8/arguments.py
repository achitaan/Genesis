"""Splits a command line into arguments and options."""

from errors import UsageError


class Arguments:
    def __init__(self) -> None:
        self.positional: list[str] = []
        self.options: dict[str, str] = {}
        self.flags: set[str] = set()

    def required(self, option: str) -> str:
        if option not in self.options:
            raise UsageError(f"{option} is missing")
        return self.options[option]

    def optional(self, option: str, default: str) -> str:
        return self.options.get(option, default)


def split_arguments(words: list[str], options: list[str], flags: list[str]) -> Arguments:
    """Sorts the words after the command.

    Every one of the options takes a value, the flags take none.
    """
    result = Arguments()
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if word in options:
            if index == len(words):
                raise UsageError(f"{word} needs a value")
            result.options[word] = words[index]
            index += 1
        elif word in flags:
            result.flags.add(word)
        elif word.startswith("-"):
            raise UsageError(f"unknown option {word}")
        else:
            result.positional.append(word)
    return result


def split_line(line: str) -> list[str]:
    """The words of a batch line, with quotes as in a shell."""
    words: list[str] = []
    word = ""
    in_word = False
    quote = ""
    for char in line:
        if quote:
            if char == quote:
                quote = ""
            else:
                word += char
        elif char in "'\"":
            quote = char
            in_word = True
        elif char.isspace():
            if in_word:
                words.append(word)
            word = ""
            in_word = False
        else:
            word += char
            in_word = True
    if quote:
        raise UsageError("a quote is not closed")
    if in_word:
        words.append(word)
    return words
