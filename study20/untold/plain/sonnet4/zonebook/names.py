"""Domain names, kept in lower case with the final dot."""
import re

from errors import require

LABEL = r'[A-Za-z0-9_-]{1,63}'


def complete(word, origin, wildcard=False):
    """The full name for a word; origin None allows complete names only."""
    if word == '@':
        require(origin is not None)
        return origin
    if not word.endswith('.'):
        require(origin is not None)
        word = word + '.' + origin
    labels = word[:-1].split('.')
    if wildcard and labels[0] == '*':
        labels = labels[1:]
    require(all(re.fullmatch(LABEL, label) for label in labels))
    require(len(word) - 1 <= 253)
    return word.lower()


def within(name, apex):
    """Is name equal to apex or below it?"""
    return name == apex or name.endswith('.' + apex)


def parent(name):
    return name.split('.', 1)[1]


def order(name):
    return tuple(reversed(name[:-1].split('.')))
