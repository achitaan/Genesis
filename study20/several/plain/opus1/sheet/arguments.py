"""Splits a command line into a command, its arguments and its options."""

from dataclasses import dataclass, field

from errors import UsageError


@dataclass(frozen=True)
class Command:
    """What a command accepts. `most` is None if there is no upper limit."""

    run: object
    least: int = 0
    most: int | None = 0
    options: tuple = ()
    switches: tuple = ()


@dataclass
class Invocation:
    command: Command
    arguments: list = field(default_factory=list)
    options: dict = field(default_factory=dict)


def parse(argv, commands):
    """Returns the Invocation described by argv; raises UsageError."""
    if not argv:
        raise UsageError("a command is missing")
    if argv[0] not in commands:
        raise UsageError(f"unknown command {argv[0]}")
    command = commands[argv[0]]
    invocation = Invocation(command)
    words = iter(argv[1:])
    for word in words:
        if not word.startswith("-"):
            invocation.arguments.append(word)
        elif word in command.switches:
            invocation.options[word] = True
        elif word in command.options:
            value = next(words, None)
            if value is None:
                raise UsageError(f"{word} needs a value")
            invocation.options[word] = value
        else:
            raise UsageError(f"unknown option {word}")
    count = len(invocation.arguments)
    if count < command.least:
        raise UsageError("an argument is missing")
    if command.most is not None and count > command.most:
        raise UsageError("too many arguments")
    return invocation
