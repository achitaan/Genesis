"""Values: Fraction, str, bool, None for empty, and errors."""
import math
from fractions import Fraction


class CellError(Exception):
    """An error value; raised while working out, stored as a cell's value."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


SYNTAX = "#SYNTAX!"
VALUE = "#VALUE!"
REF = "#REF!"
DIV = "#DIV/0!"
NAME = "#NAME!"
NA = "#N/A!"
CYCLE = "#CYCLE!"


def is_number(value):
    return isinstance(value, Fraction)


def _scaled(value, places):
    """abs(value) in units of 10**-places, halves away from zero."""
    return math.floor(abs(value) * 10 ** places + Fraction(1, 2))


def round_number(value, places):
    result = Fraction(_scaled(value, places), 10 ** places)
    return -result if value < 0 else result


def show(value, places=None):
    """The text shown for a value; places is from a decimals line."""
    if value is None:
        return ""
    if isinstance(value, CellError):
        return value.code
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    digits = 6 if places is None else places
    units = _scaled(value, digits)
    whole, part = divmod(units, 10 ** digits)
    text = str(whole)
    if digits:
        text += "." + str(part).zfill(digits)
        if places is None:
            text = text.rstrip("0").rstrip(".")
    return "-" + text if value < 0 and units else text


def number(value):
    """value as an argument of arithmetic: empty counts as 0."""
    if value is None:
        return Fraction(0)
    if is_number(value):
        return value
    raise CellError(VALUE)


def truth(value):
    if isinstance(value, bool):
        return value
    raise CellError(VALUE)


def compare(op, left, right):
    if left is None and right is None:
        left = right = Fraction(0)
    elif left is None:
        left = "" if isinstance(right, str) else Fraction(0)
    elif right is None:
        right = "" if isinstance(left, str) else Fraction(0)
    if type(left) is not type(right):
        if op in ("=", "<>"):
            return op == "<>"
        raise CellError(VALUE)
    return {"=": left == right, "<>": left != right,
            "<": left < right, "<=": left <= right,
            ">": left > right, ">=": left >= right}[op]
