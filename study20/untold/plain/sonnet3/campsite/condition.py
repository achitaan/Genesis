"""The conditions of discounts.

A parsed condition is a function of a Stay that says whether it holds.
"""
import operator
import re

import forms

TOKEN = re.compile(r"\(|\)|<=|>=|<|=|>|[^\s()<>=]+")
OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
             ">=": operator.ge, ">": operator.gt}


def tokens(text):
    return TOKEN.findall(text)


def parse(words, site):
    """Parses a list of tokens; raises ValueError if it is faulty."""
    condition, rest = _either(words, site)
    if rest:
        raise ValueError("words after the condition")
    return condition


def _either(words, site):
    parts = []
    while True:
        part, words = _both(words, site)
        parts.append(part)
        if not words or words[0] != "or":
            return (lambda stay: any(p(stay) for p in parts)), words
        words = words[1:]


def _both(words, site):
    parts = []
    while True:
        part, words = _test(words, site)
        parts.append(part)
        if not words or words[0] != "and":
            return (lambda stay: all(p(stay) for p in parts)), words
        words = words[1:]


def _test(words, site):
    if words and words[0] == "(":
        condition, rest = _either(words[1:], site)
        if not rest or rest[0] != ")":
            raise ValueError("missing )")
        return condition, rest[1:]
    if len(words) < 3:
        raise ValueError("incomplete test")
    subject, relation, value = words[:3]
    rest = words[3:]
    if subject in ("nights", "guests"):
        if relation not in OPERATORS:
            raise ValueError("no operator")
        compare, number = OPERATORS[relation], forms.integer(value)
        return (lambda stay: compare(getattr(stay, subject), number)), rest
    known = {"category": site.categories, "season": site.season_names,
             "extra": site.extras}
    if subject not in known or relation != "is" or value not in known[subject]:
        raise ValueError("unknown test")
    if subject == "category":
        return (lambda stay: stay.category == value), rest
    if subject == "season":
        return (lambda stay: stay.first_season == value), rest
    return (lambda stay: value in stay.extra_names), rest
