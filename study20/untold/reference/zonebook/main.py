"""Zonebook: check, query and change the DNS zones in the current folder."""
import sys

from commands import COMMANDS, FLAG, LIST, InputError
from model import FormError


def parse_arguments(words):
    """Return (command function, arguments, options)."""
    if not words or words[0] not in COMMANDS:
        raise InputError("unknown or missing command")
    function, fewest, most, kinds = COMMANDS[words[0]]
    options = {name: [] if kind == LIST else None for name, kind in kinds.items()}
    arguments = []
    rest = iter(words[1:])
    for word in rest:
        if not word.startswith("--"):
            arguments.append(word)
            continue
        if word not in kinds or options[word] is not None and kinds[word] != LIST:
            raise InputError("unknown or repeated option " + word)
        value = True if kinds[word] == FLAG else next(rest, None)
        if value is None:
            raise InputError("value missing for " + word)
        if kinds[word] == LIST:
            options[word].append(value)
        else:
            options[word] = value
    if len(arguments) < fewest or most is not None and len(arguments) > most:
        raise InputError("wrong number of arguments")
    return function, arguments, options


def main():
    try:
        function, arguments, options = parse_arguments(sys.argv[1:])
        status, text = function(arguments, options)
    except (InputError, FormError, OSError, ValueError) as error:
        print("zonebook: %s" % error, file=sys.stderr)
        return 2
    sys.stdout.write(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
