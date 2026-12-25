"""The conditions of discounts.

A condition is turned into a function of a stay (see pricing.Stay).
"""
import operator
import re

import forms

OPERATORS = {'<': operator.lt, '<=': operator.le, '=': operator.eq,
             '>=': operator.ge, '>': operator.gt}


class Faulty(Exception):
    pass


def tokens(text):
    return re.findall(r'<=|>=|[<>=()]|[^ \t\r<>=()]+', text)


def parse(words, defined):
    """Parse a list of tokens; `defined` maps 'category', 'season', 'extra'
    to the names known so far."""
    remaining = list(reversed(words))

    def peek():
        return remaining[-1] if remaining else None

    def take():
        if not remaining:
            raise Faulty()
        return remaining.pop()

    def chain(word, part, combine):
        parts = [part()]
        while peek() == word:
            take()
            parts.append(part())
        if len(parts) == 1:
            return parts[0]
        return lambda stay: combine(p(stay) for p in parts)

    def either():
        return chain('or', both, any)

    def both():
        return chain('and', atom, all)

    def atom():
        word = take()
        if word == '(':
            inner = either()
            if take() != ')':
                raise Faulty()
            return inner
        if word in ('nights', 'guests'):
            compare = OPERATORS.get(take())
            number = forms.integer(take())
            if compare is None or number is None:
                raise Faulty()
            return lambda stay: compare(getattr(stay, word), number)
        if word in defined:
            if take() != 'is':
                raise Faulty()
            name = take()
            if name not in defined[word]:
                raise Faulty()
            if word == 'category':
                return lambda stay: stay.category.name == name
            if word == 'season':
                return lambda stay: stay.first_season == name
            return lambda stay: any(extra == name for extra, _ in stay.extras)
        raise Faulty()

    result = either()
    if remaining:
        raise Faulty()
    return result
