"""Values: Fraction, str, bool, None for empty, and ErrorValue."""

import re
from dataclasses import dataclass
from fractions import Fraction

NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
SHOWN_DECIMALS = 6

SYNTAX = "#SYNTAX!"
REF = "#REF!"
NAME = "#NAME!"
CYCLE = "#CYCLE!"
VALUE = "#VALUE!"
DIVISION = "#DIV/0!"
NOT_FOUND = "#N/A!"


@dataclass(frozen=True)
class ErrorValue:
    """The value of a cell with an error."""

    code: str


class FormulaError(Exception):
    """Ends the work on a formula, whose value is then the error."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def constant_value(content):
    """The value of a content that is not a formula."""
    if NUMBER.fullmatch(content):
        return Fraction(content)
    if content in ("TRUE", "FALSE"):
        return content == "TRUE"
    return content.removeprefix("'")


def is_number(value):
    return isinstance(value, Fraction)


def to_number(value):
    """A number, empty being 0; anything else is an error."""
    if value is None:
        return Fraction(0)
    if not is_number(value):
        raise FormulaError(VALUE)
    return value


def to_truth(value):
    if not isinstance(value, bool):
        raise FormulaError(VALUE)
    return value


def round_number(number, decimals):
    """Rounds halves away from zero."""
    scale = 10**decimals
    rounded = Fraction((abs(number) * scale + Fraction(1, 2)).__floor__(), scale)
    return -rounded if number < 0 else rounded


def _format_number(number, decimals):
    """All decimals are shown."""
    scaled = int(round_number(number, decimals) * 10**decimals)
    digits = str(abs(scaled)).rjust(decimals + 1, "0")
    sign = "-" if scaled < 0 else ""
    if not decimals:
        return sign + digits
    return f"{sign}{digits[:-decimals]}.{digits[-decimals:]}"


def show(value, decimals=None):
    """The value as text; decimals is the number of the column, if any."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, ErrorValue):
        return value.code
    if isinstance(value, str):
        return value
    if decimals is None:
        return _format_number(value, SHOWN_DECIMALS).rstrip("0").rstrip(".")
    return _format_number(value, decimals)
