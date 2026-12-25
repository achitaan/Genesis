"""Conditions of discounts: parsed into functions of a stay."""
import operator

import forms

OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
             ">=": operator.ge, ">": operator.gt}


def parse(tokens, defined):
    """tokens -> predicate(stay).

    defined maps "category", "season" and "extra" to the names known so far.
    """
    position = 0

    def take():
        nonlocal position
        if position >= len(tokens):
            raise forms.BadWord("condition ends early")
        position += 1
        return tokens[position - 1]

    def peek():
        return tokens[position] if position < len(tokens) else None

    def either():
        parts = [both()]
        while peek() == "or":
            take()
            parts.append(both())
        return lambda stay: any(part(stay) for part in parts)

    def both():
        parts = [test()]
        while peek() == "and":
            take()
            parts.append(test())
        return lambda stay: all(part(stay) for part in parts)

    def test():
        word = take()
        if word == "(":
            inner = either()
            if take() != ")":
                raise forms.BadWord("missing )")
            return inner
        if word in ("nights", "guests"):
            compare = OPERATORS.get(take())
            if compare is None:
                raise forms.BadWord("operator expected")
            limit = forms.integer(take())
            return lambda stay: compare(getattr(stay, word), limit)
        if word in defined:
            if take() != "is":
                raise forms.BadWord("is expected")
            wanted = take()
            if wanted not in defined[word]:
                raise forms.BadWord(wanted)
            if word == "category":
                return lambda stay: stay.category == wanted
            if word == "season":
                return lambda stay: stay.season == wanted
            return lambda stay: any(extra == wanted for extra, _ in stay.extras)
        raise forms.BadWord(word)

    result = either()
    if position != len(tokens):
        raise forms.BadWord("words after the condition")
    return result
