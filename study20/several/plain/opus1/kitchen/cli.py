"""The command line: checks its values and runs the command."""

import sys

import commands
from amounts import parse_amount
from arguments import Command, parse
from errors import KitchenError, UsageError
from reports import FORMATS
from words import parse_name, parse_tag, parse_whole, squeeze

COMMANDS = {
    "list": Command(commands.list_recipes, options=("--book", "--tag")),
    "show": Command(commands.show, 1, 1, ("--book", "--format")),
    "shop": Command(
        commands.shop, 1, None,
        ("--book", "--pantry", "--format", "--aisles", "--out"), ("--all",),
    ),
    "cook": Command(commands.cook, 1, None, ("--book", "--pantry")),
    "ready": Command(commands.ready, options=("--book", "--pantry")),
    "add": Command(commands.add, 2, 2, ("--pantry",)),
    "pantry": Command(commands.show_pantry, options=("--pantry", "--format")),
    "check": Command(commands.check, options=("--book",)),
}


def _parse_recipe(text):
    """Reads NAME or NAME:N; returns the name and the servings or None."""
    name, colon, servings = squeeze(text).partition(":")
    return parse_name(name), parse_whole(servings) if colon else None


def _make_request(invocation):
    """Checks the values of the command line; raises ValueError."""
    request = commands.Request()
    for option, value in invocation.options.items():
        setattr(request, option.removeprefix("--"), value)
    if request.format not in FORMATS:
        raise ValueError(f"unknown format {request.format}")
    if request.tag is not None:
        parse_tag(request.tag)
    if invocation.command.run is commands.add:
        amount, item = invocation.arguments
        request.amount = parse_amount(squeeze(amount))
        request.item = parse_name(squeeze(item)).lower()
    else:
        request.recipes = tuple(_parse_recipe(text) for text in invocation.arguments)
    return request


def _run(argv):
    invocation = parse(argv, COMMANDS)
    try:
        request = _make_request(invocation)
    except ValueError as error:
        raise UsageError(str(error)) from None
    return invocation.command.run(request)


def main(argv):
    """Runs one command line and returns the exit status."""
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        result = _run(argv)
    except KitchenError as error:
        if error.output is None:
            print(f"kitchen: {error}", file=sys.stderr)
        else:
            print(error.output)
        return error.status
    for line in result.lines:
        print(line)
    return result.status
