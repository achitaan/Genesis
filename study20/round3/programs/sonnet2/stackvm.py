#!/usr/bin/env python3
"""Interpret a small stack machine program read from stdin."""
import sys

NEEDED = {"dup": 1, "swap": 2, "drop": 1, "add": 2, "sub": 2,
          "mul": 2, "print": 1, "jzero": 1}


def parse(text):
    program = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(";"):
            program.append(stripped.split())
    return program


def run(program):
    labels = {ins[1]: i for i, ins in enumerate(program) if ins[0] == "label"}
    stack = []
    pc = 0
    while pc < len(program):
        op, *args = program[pc]
        if len(stack) < NEEDED.get(op, 0):
            print(f"error at {pc + 1}: stack underflow")
            return
        pc += 1
        if op == "push":
            stack.append(int(args[0]))
        elif op == "dup":
            stack.append(stack[-1])
        elif op == "swap":
            stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op == "drop":
            stack.pop()
        elif op in ("add", "sub", "mul"):
            top = stack.pop()
            second = stack.pop()
            if op == "add":
                stack.append(second + top)
            elif op == "sub":
                stack.append(second - top)
            else:
                stack.append(second * top)
        elif op == "print":
            print(stack.pop())
        elif op == "jump":
            pc = labels[args[0]]
        elif op == "jzero":
            if stack.pop() == 0:
                pc = labels[args[0]]
        elif op == "halt":
            break
        elif op != "label":
            raise ValueError(f"unknown instruction: {op}")
    print("stack:" + "".join(f" {value}" for value in stack))


def main():
    # Allow arbitrarily large integers to be read and printed.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    run(parse(sys.stdin.read()))


if __name__ == "__main__":
    main()
