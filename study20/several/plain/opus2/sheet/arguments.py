"""Splitting a command line into arguments and options."""

from errors import UsageError


def split_words(words, valued_options, flags):
    """Return the plain arguments and a dict of the options in `words`.

    `valued_options` take the next word as their value, `flags` stand alone.
    """
    arguments, options = [], {}
    remaining = iter(words)
    for word in remaining:
        if word in flags:
            options[word] = True
        elif word in valued_options:
            value = next(remaining, None)
            if value is None:
                raise UsageError(f"{word} needs a value")
            options[word] = value
        elif word.startswith("-"):
            raise UsageError(f"unknown option {word}")
        else:
            arguments.append(word)
    return arguments, options
