"""Splitting a query into tokens."""
import re

from ..errors import UsageError

_TOKEN = re.compile(
    r'\s*(?:(?P<paren>[()])|(?P<op>!=|<=|>=|[=~<>])'
    r'|(?P<word>[\w.\-]+)|"(?P<quoted>[^"]*)")')


def tokens(query):
    """[(kind, text)]; kind is paren, op, word or quoted."""
    result, position = [], 0
    end = len(query.rstrip())
    while position < end:
        match = _TOKEN.match(query, position)
        if not match:
            raise UsageError("bad query")
        kind = match.lastgroup
        result.append((kind, match[kind]))
        position = match.end()
    return result
