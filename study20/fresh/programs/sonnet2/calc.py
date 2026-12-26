#!/usr/bin/env python3
"""Evaluate one integer arithmetic expression per line of stdin."""
import operator
import re
import sys

TOKEN = re.compile(r" *([0-9]+|[-+*/()]|[^ ])")
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}
OPERATORS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.floordiv,
}


def to_postfix(expression):
    """Convert to postfix order, raising ValueError if malformed.

    This is the shunting-yard algorithm, so deeply nested parentheses
    cannot exhaust the recursion limit.
    """
    output = []
    pending = []
    want_operand = True
    for token in TOKEN.findall(expression):
        if want_operand:
            if token == "(":
                pending.append(token)
            elif "0" <= token[0] <= "9":
                output.append(int(token))
                want_operand = False
            else:
                raise ValueError("operand expected")
        elif token in PRECEDENCE:
            while pending and PRECEDENCE.get(pending[-1], 0) >= PRECEDENCE[token]:
                output.append(pending.pop())
            pending.append(token)
            want_operand = True
        elif token == ")":
            while pending and pending[-1] != "(":
                output.append(pending.pop())
            if not pending:
                raise ValueError("unmatched )")
            pending.pop()
        else:
            raise ValueError("operator expected")
    if want_operand or "(" in pending:
        raise ValueError("incomplete expression")
    return output + pending[::-1]


def evaluate(postfix):
    stack = []
    for item in postfix:
        if isinstance(item, int):
            stack.append(item)
        else:
            right = stack.pop()
            left = stack.pop()
            stack.append(OPERATORS[item](left, right))
    return stack[0]


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    for line in sys.stdin.read().splitlines():
        try:
            print(evaluate(to_postfix(line)))
        except ValueError:
            print("error")
        except ZeroDivisionError:
            print("zero")


if __name__ == "__main__":
    main()
