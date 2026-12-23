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
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise SyntaxError(f"unexpected character at {position}")
        tokens.append(match[1])
        position = match.end()
    return tokens


def to_postfix(tokens):
    """Convert infix tokens to postfix, raising SyntaxError if malformed."""
    output = []
    pending = []
    expect_operand = True
    for token in tokens:
        if expect_operand != (token == "(" or token.isdigit()):
            raise SyntaxError(f"unexpected {token}")
        if token.isdigit():
            output.append(int(token))
            expect_operand = False
        elif token == "(":
            pending.append(token)
        elif token == ")":
            while pending and pending[-1] != "(":
                output.append(pending.pop())
            if not pending:
                raise SyntaxError("unmatched )")
            pending.pop()
        else:
            precedence = OPERATORS[token][0]
            while (
                pending
                and pending[-1] != "("
                and OPERATORS[pending[-1]][0] >= precedence
            ):
                output.append(pending.pop())
            pending.append(token)
            expect_operand = True
    if expect_operand or "(" in pending:
        raise SyntaxError("unexpected end of expression")
    output.extend(reversed(pending))
    return output


def evaluate(text):
    # The whole expression is parsed first, so a malformed one is always
    # an error even if it also contains a division by zero.
    stack = []
    for item in to_postfix(tokenize(text)):
        if isinstance(item, int):
            stack.append(item)
        else:
            right = stack.pop()
            left = stack.pop()
            stack.append(OPERATORS[item][1](left, right))
    return stack.pop()


def main():
    sys.set_int_max_str_digits(0)
    for line in sys.stdin:
        try:
            print(evaluate(line))
        except SyntaxError:
            print("error")
        except ZeroDivisionError:
            print("zero")


if __name__ == "__main__":
    main()
