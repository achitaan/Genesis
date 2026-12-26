"""Values of cells and how they are shown."""
from fractions import Fraction

NUMBER = 0
TEXT = 1
TRUTH = 2
EMPTY = 3
ERROR = 4

ZERO = Fraction(0)


class Value:
    """`number` is set for numbers and truth values (0 or 1), `text` for texts
    and errors (the code)."""

    def __init__(self, kind, number, text):
        self.kind = kind
        self.number = number
        self.text = text


def number_value(number):
    return Value(NUMBER, number, "")


def text_value(text):
    return Value(TEXT, ZERO, text)


def truth_value(truth):
    return Value(TRUTH, Fraction(1 if truth else 0), "")


def empty_value():
    return Value(EMPTY, ZERO, "")


def error_value(code):
    return Value(ERROR, ZERO, code)


def rounded(number, decimals):
    """`number` in units of 10 ** -decimals, halves away from zero."""
    top = abs(number.numerator)
    bottom = number.denominator
    units = (top * 10 ** decimals * 2 + bottom) // (2 * bottom)
    return -units if number < 0 else units


def format_number(number, decimals):
    """With `decimals` of -1: at most 6, without needless zeros."""
    places = 6 if decimals < 0 else decimals
    units = rounded(number, places)
    digits = str(abs(units)).zfill(places + 1)
    sign = "-" if units < 0 else ""
    if places == 0:
        return sign + digits
    whole = digits[:-places]
    rest = digits[-places:]
    if decimals < 0:
        rest = rest.rstrip("0")
        if rest == "":
            return sign + whole
    return sign + whole + "." + rest


def shown(value, decimals):
    """The text of a value in a column with `decimals` (-1: no such line)."""
    if value.kind == NUMBER:
        return format_number(value.number, decimals)
    if value.kind == TRUTH:
        return "TRUE" if value.number == 1 else "FALSE"
    if value.kind == EMPTY:
        return ""
    return value.text
