"""Values of cells, and how they are shown."""

from fractions import Fraction

NUMBER = "number"
TEXT = "text"
TRUTH = "truth"
EMPTY = "empty"
ERROR = "error"

SYNTAX_ERROR = "#SYNTAX!"
VALUE_ERROR = "#VALUE!"
REF_ERROR = "#REF!"
DIVISION_ERROR = "#DIV/0!"
NAME_ERROR = "#NAME!"
NOT_FOUND_ERROR = "#N/A!"
CYCLE_ERROR = "#CYCLE!"

GENERAL_DECIMALS = 6


class Value:
    """A value of one of the five kinds; only the member of its kind counts."""

    def __init__(self, kind: str, number: Fraction, text: str, truth: bool) -> None:
        self.kind = kind
        self.number = number
        self.text = text
        self.truth = truth


def number_value(number: Fraction) -> Value:
    return Value(NUMBER, number, "", False)


def text_value(text: str) -> Value:
    return Value(TEXT, Fraction(0), text, False)


def truth_value(truth: bool) -> Value:
    return Value(TRUTH, Fraction(0), "", truth)


def error_value(code: str) -> Value:
    return Value(ERROR, Fraction(0), code, False)


def empty_value() -> Value:
    return Value(EMPTY, Fraction(0), "", False)


def scaled_and_rounded(number: Fraction, decimals: int) -> int:
    """The size of number * 10**decimals, rounded with halves away from zero."""
    numerator = abs(number.numerator) * 10**decimals
    denominator = number.denominator
    return (2 * numerator + denominator) // (2 * denominator)


def round_number(number: Fraction, decimals: int) -> Fraction:
    rounded = Fraction(scaled_and_rounded(number, decimals), 10**decimals)
    return -rounded if number < 0 else rounded


def show_fixed(number: Fraction, decimals: int) -> str:
    """The number with exactly this many decimals."""
    scaled = scaled_and_rounded(number, decimals)
    sign = "-" if number < 0 and scaled > 0 else ""
    if decimals == 0:
        return f"{sign}{scaled}"
    digits = str(scaled).rjust(decimals + 1, "0")
    return f"{sign}{digits[:-decimals]}.{digits[-decimals:]}"


def show_general(number: Fraction) -> str:
    """The number as shown in a column without a decimals line."""
    return show_fixed(number, GENERAL_DECIMALS).rstrip("0").rstrip(".")


def show_value(value: Value) -> str:
    """The value as shown in a column without a decimals line."""
    if value.kind == NUMBER:
        return show_general(value.number)
    if value.kind == TRUTH:
        return "TRUE" if value.truth else "FALSE"
    return value.text
