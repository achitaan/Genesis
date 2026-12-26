"""Evaluate one integer arithmetic expression per line of stdin."""

import operator
import re
import sys

TOKEN = re.compile(r"\s*([0-9]+|[-+*/()])")
OPERATORS = {
    "+": (1, operator.add),
    "-": (1, operator.sub),
    "*": (2, operator.mul),
    "/": (2, operator.floordiv),
}


def tokenize(text):
    text = text.rstrip()
    tokens = []
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise ValueError("unexpected character")
        tokens.append(match[1])
        pos = match.end()
    return tokens


def to_postfix(tokens):
    """Convert infix tokens to postfix, raising ValueError if malformed."""
    output = []
    stack = []
    expect_operand = True
    for token in tokens:
        if expect_operand != (token == "(" or token.isdigit()):
            raise ValueError("misplaced token")
        if token.isdigit():
            output.append(int(token))
            expect_operand = False
        elif token == "(":
            stack.append(token)
        elif token == ")":
            while stack and stack[-1] != "(":
                output.append(stack.pop())
            if not stack:
                raise ValueError("unbalanced parenthesis")
            stack.pop()
        else:
            precedence = OPERATORS[token][0]
            while stack and stack[-1] != "(" and OPERATORS[stack[-1]][0] >= precedence:
                output.append(stack.pop())
            stack.append(token)
            expect_operand = True
    if expect_operand or "(" in stack:
        raise ValueError("incomplete expression")
    return output + stack[::-1]


def evaluate(text):
    # The whole line is parsed first, so a malformed expression is always
    # reported as such even if it also contains a division by zero.
    values = []
    for item in to_postfix(tokenize(text)):
        if isinstance(item, int):
            values.append(item)
        else:
            right = values.pop()
            left = values.pop()
            values.append(OPERATORS[item][1](left, right))
    return values[0]


def main():
    for line in sys.stdin:
        try:
            print(evaluate(line))
        except ValueError:
            print("error")
        except ZeroDivisionError:
            print("zero")


if __name__ == "__main__":
    main()
