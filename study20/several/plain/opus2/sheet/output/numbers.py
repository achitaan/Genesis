"""How a single value is shown."""

from formula.rounding import round_half_away
from formula.values import EMPTY, Error

DEFAULT_DECIMALS = 6


def show_value(value, decimals=None):
    """The text for a value, in a column with that many decimals (None: no such line)."""
    if value is EMPTY:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    if isinstance(value, Error):
        return value.code
    if decimals is None:
        text = _show_number(value, DEFAULT_DECIMALS)
        return text.rstrip("0").rstrip(".")
    return _show_number(value, decimals)


def _show_number(number, decimals):
    rounded = round_half_away(number, decimals)
    sign = "-" if rounded < 0 else ""
    digits = str(int(abs(rounded) * 10**decimals)).zfill(decimals + 1)
    split = len(digits) - decimals
    return sign + digits[:split] + ("." + digits[split:] if decimals else "")
