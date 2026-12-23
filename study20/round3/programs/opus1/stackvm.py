"""Interpret a program for a small stack machine."""

import sys

# Number of stack values each instruction needs; those not listed need none.
NEEDS = {
    "dup": 1,
    "swap": 2,
    "drop": 1,
    "add": 2,
    "sub": 2,
    "mul": 2,
    "print": 1,
    "jzero": 1,
}


def run(program):
    labels = {
        parts[1]: index
        for index, parts in enumerate(program)
        if parts[0] == "label"
    }
    stack = []
    position = 0

    while position < len(program):
        op, *args = program[position]
        position += 1  # now also the 1-based number of this instruction

        if len(stack) < NEEDS.get(op, 0):
            print(f"error at {position}: stack underflow")
            return

        if op == "push":
            stack.append(int(args[0]))
        elif op == "dup":
            stack.append(stack[-1])
        elif op == "swap":
            stack[-1], stack[-2] = stack[-2], stack[-1]
        elif op == "drop":
            stack.pop()
        elif op in ("add", "sub", "mul"):
            right = stack.pop()
            left = stack.pop()
            if op == "add":
                stack.append(left + right)
            elif op == "sub":
                stack.append(left - right)
            else:
                stack.append(left * right)
        elif op == "print":
            print(stack.pop())
        elif op == "jump":
            position = labels[args[0]]
        elif op == "jzero":
            if stack.pop() == 0:
                position = labels[args[0]]
        elif op == "halt":
            break

    print("stack:" + "".join(f" {value}" for value in stack))


def main():
    # Repeated multiplication can exceed Python's default digit limit.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)

    program = []
    for line in sys.stdin:
        if line.strip() and not line.startswith(";"):
            program.append(line.split())
    run(program)


if __name__ == "__main__":
    main()
