#!/usr/bin/env python3
"""Evaluate one integer arithmetic expression per input line."""
import re
import sys

TOKEN = re.compile(r" *([0-9]+|[-+*/()])")
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}


class Malformed(Exception):
    pass


def tokenize(text):
    text = text.rstrip(" ")
    tokens = []
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise Malformed
        tokens.append(match.group(1))
        pos = match.end()
    return tokens


def to_postfix(tokens):
    """Shunting-yard conversion; iterative so that deep nesting is safe."""
    output = []
    operators = []
    expect_operand = True
    for token in tokens:
        if token.isdigit():
            if not expect_operand:
                raise Malformed
            output.append(int(token))
            expect_operand = False
        elif token == "(":
            if not expect_operand:
                raise Malformed
            operators.append(token)
        elif expect_operand:
            raise Malformed
        elif token == ")":
            while operators and operators[-1] != "(":
                output.append(operators.pop())
            if not operators:
                raise Malformed
            operators.pop()
        else:
            while (operators and operators[-1] != "("
                   and PRECEDENCE[operators[-1]] >= PRECEDENCE[token]):
                output.append(operators.pop())
            operators.append(token)
            expect_operand = True
    if expect_operand or "(" in operators:
        raise Malformed
    output.extend(reversed(operators))
    return output



def evaluate(postfix):
    stack = []
    for item in postfix:
        if isinstance(item, int):
            stack.append(item)
            continue
        right = stack.pop()
        left = stack.pop()
        if item == "+":
            stack.append(left + right)
        elif item == "-":
            stack.append(left - right)
        elif item == "*":
            stack.append(left * right)
        else:
            stack.append(left // right)
    return stack[0]


def main():
    # Lift CPython's limit on the size of int <-> str conversions.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    for line in sys.stdin.read().splitlines():
        try:
            print(evaluate(to_postfix(tokenize(line))))
        except Malformed:
            print("error")
        except ZeroDivisionError:
            print("zero")


if __name__ == "__main__":
    main()
