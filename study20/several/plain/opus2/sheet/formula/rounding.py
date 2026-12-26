"""Exact rounding."""

from fractions import Fraction


def round_half_away(number, decimals):
    """`number` rounded to that many decimals, halves away from zero."""
    scale = 10**decimals
    units = (2 * abs(number.numerator) * scale + number.denominator) // (2 * number.denominator)
    return Fraction(units if number >= 0 else -units, scale)
