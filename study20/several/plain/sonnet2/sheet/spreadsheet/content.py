"""What the content of a cell means."""
import re
from fractions import Fraction

_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


def formula_source(content):
    """The text after `=`, or None if the content is not a formula."""
    return content[1:] if content.startswith("=") else None


def constant_value(content):
    if _NUMBER.fullmatch(content):
        return Fraction(content)
    if content in ("TRUE", "FALSE"):
        return content == "TRUE"
    return content[1:] if content.startswith("'") else content
