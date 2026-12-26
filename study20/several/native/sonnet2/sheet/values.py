"""The values a cell can have, and how they are shown."""
from fractions import Fraction

NUMBER = "number"
TEXT = "text"
BOOL = "bool"
EMPTY = "empty"
ERROR = "error"


class Value:
    """One value; `kind` says which of the other fields counts."""

    def __init__(self, kind: str, number: Fraction, text: str, flag: bool):
        self.kind = kind
        self.number = number
        self.text = text
        self.flag = flag


def number_value(number: Fraction) -> Value:
    return Value(NUMBER, number, "", False)


def text_value(text: str) -> Value:
    return Value(TEXT, Fraction(0), text, False)


def bool_value(flag: bool) -> Value:
    return Value(BOOL, Fraction(0), "", flag)


def empty_value() -> Value:
    return Value(EMPTY, Fraction(0), "", False)


def error_value(code: str) -> Value:
    """An error; its code, such as #REF!, is kept in `text`."""
    return Value(ERROR, Fraction(0), code, False)


def round_scaled(number: Fraction, decimals: int) -> int:
    """number * 10**decimals rounded to a whole number, halves away from zero."""
    scale = 10 ** decimals
    top = abs(number.numerator) * scale
    bottom = number.denominator
    whole = (2 * top + bottom) // (2 * bottom)
    if number.numerator < 0:
        return -whole
    return whole


def format_fixed(number: Fraction, decimals: int) -> str:
    scaled = round_scaled(number, decimals)
    sign = "-" if scaled < 0 else ""
    digits = str(abs(scaled)).rjust(decimals + 1, "0")
    if decimals == 0:
        return sign + digits
    cut = len(digits) - decimals
    return sign + digits[:cut] + "." + digits[cut:]


def format_short(number: Fraction) -> str:
    text = format_fixed(number, 6)
    return text.rstrip("0").rstrip(".")


def show(value: Value, decimals: int) -> str:
    """The shown form; decimals is -1 where there is no decimals line."""
    if value.kind == NUMBER:
        if decimals < 0:
            return format_short(value.number)
        return format_fixed(value.number, decimals)
    if value.kind == BOOL:
        return "TRUE" if value.flag else "FALSE"
    if value.kind == EMPTY:
        return ""
    return value.text
