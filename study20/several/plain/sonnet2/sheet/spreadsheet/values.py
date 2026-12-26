"""Kinds of values and how they are shown.

A value is a Fraction, a str, a bool, None (empty) or an ErrorValue.
"""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class ErrorValue:
    code: str


SYNTAX = ErrorValue("#SYNTAX!")
REF = ErrorValue("#REF!")
NAME = ErrorValue("#NAME!")
CYCLE = ErrorValue("#CYCLE!")
VALUE = ErrorValue("#VALUE!")
DIV0 = ErrorValue("#DIV/0!")
NA = ErrorValue("#N/A!")


class FormulaError(Exception):
    """Raised while a formula is worked out; carries the resulting error."""

    def __init__(self, error):
        super().__init__(error.code)
        self.error = error


def round_scaled(number, decimals):
    """number * 10**decimals as a whole number, halves away from zero."""
    scaled = abs(number) * 10 ** decimals
    whole = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    return -whole if number < 0 else whole


def format_number(number, decimals=None):
    places = 6 if decimals is None else decimals
    whole = round_scaled(number, places)
    digits = str(abs(whole)).rjust(places + 1, "0")
    point = len(digits) - places
    integer, fraction = digits[:point], digits[point:]
    if decimals is None:
        fraction = fraction.rstrip("0")
    sign = "-" if whole < 0 else ""
    return sign + integer + ("." + fraction if fraction else "")


def show(value, decimals=None):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, Fraction):
        return format_number(value, decimals)
    if isinstance(value, ErrorValue):
        return value.code
    return value
