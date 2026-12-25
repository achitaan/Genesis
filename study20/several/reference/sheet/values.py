"""Values of cells: Fraction, str, bool, None for empty, or a CellError."""

import re
from fractions import Fraction

from errors import VALUE, CellError

NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def constant(content):
    """The value of a content that is not a formula."""
    if NUMBER.fullmatch(content):
        return Fraction(content)
    if content in ("TRUE", "FALSE"):
        return content == "TRUE"
    return content[1:] if content.startswith("'") else content


def is_number(value):
    return isinstance(value, Fraction)


def rounded(value, digits):
    """Round to digits decimals, halves away from zero."""
    scaled = int(abs(value) * 10 ** digits + Fraction(1, 2))
    return Fraction(scaled if value >= 0 else -scaled, 10 ** digits)


def fixed(value, digits):
    value = rounded(value, digits)
    scaled = str(abs(int(value * 10 ** digits))).rjust(digits + 1, "0")
    sign = "-" if value < 0 else ""
    return sign + (f"{scaled[:-digits]}.{scaled[-digits:]}" if digits else scaled)


def show(value, digits=None):
    """The text of a value; digits is the column's setting."""
    if value is None:
        return ""
    if isinstance(value, CellError):
        return value.code
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if is_number(value):
        return fixed(value, 6).rstrip("0").rstrip(".") if digits is None else fixed(value, digits)
    return value


def as_number(value):
    if value is None:
        return Fraction(0)
    if not is_number(value):
        raise CellError(VALUE)
    return value


def as_bool(value):
    if not isinstance(value, bool):
        raise CellError(VALUE)
    return value


def compare(sign, left, right):
    if left is None:
        left = "" if isinstance(right, str) else Fraction(0)
    if right is None:
        right = "" if isinstance(left, str) else Fraction(0)
    if type(left) is not type(right):
        if sign in ("=", "<>"):
            return sign == "<>"
        raise CellError(VALUE)
    return {"=": left == right, "<>": left != right, "<": left < right,
            "<=": left <= right, ">": left > right, ">=": left >= right}[sign]
