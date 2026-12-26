"""What the commands share in reading their arguments."""

from arguments import Arguments
from errors import UsageError


def expect_count(arguments: Arguments, least: int, most: int) -> None:
    if not least <= len(arguments.positional) <= most:
        raise UsageError("wrong number of arguments")
