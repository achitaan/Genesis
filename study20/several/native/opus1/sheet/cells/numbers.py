"""Reading, rounding and showing exact numbers."""

from fractions import Fraction

from cells.positions import is_digits

SHOWN_DECIMALS = 6


def parse_unsigned(text: str) -> Fraction | None:
    """Reads digits, optionally with a point and more digits."""
    point = text.find(".")
    if point < 0:
        return Fraction(int(text), 1) if is_digits(text) else None
    decimals = text[point + 1:]
    if not is_digits(text[:point]) or not is_digits(decimals):
        return None
    return Fraction(int(text[:point] + decimals), 10 ** len(decimals))


def parse_number(text: str) -> Fraction | None:
    if not text.startswith("-"):
        return parse_unsigned(text)
    number = parse_unsigned(text[1:])
    return -number if number is not None else None


def scaled(number: Fraction, decimals: int) -> int:
    """number * 10**decimals as a whole number, halves away from zero."""
    above = abs(number.numerator) * 10 ** decimals
    result = (2 * above + number.denominator) // (2 * number.denominator)
    return -result if number < 0 else result


def round_number(number: Fraction, decimals: int) -> Fraction:
    return Fraction(scaled(number, decimals), 10 ** decimals)


def format_fixed(number: Fraction, decimals: int) -> str:
    """The rounded number with exactly so many decimals."""
    units = scaled(number, decimals)
    sign = "-" if units < 0 else ""
    digits = str(abs(units)).zfill(decimals + 1)
    if decimals == 0:
        return sign + digits
    split = len(digits) - decimals
    return sign + digits[:split] + "." + digits[split:]


def format_number(number: Fraction) -> str:
    """The number as it is shown in a column without a decimals line."""
    return format_fixed(number, SHOWN_DECIMALS).rstrip("0").rstrip(".")
