"""Interpret a program for a small stack machine."""
import sys

# How many values each instruction takes from the stack; others need none.
NEEDS = {
    "dup": 1, "swap": 2, "drop": 1, "add": 2, "sub": 2, "mul": 2,
    "print": 1, "jzero": 1,
}


def run(program):
    labels = {ins[1]: i for i, ins in enumerate(program) if ins[0] == "label"}
    stack = []
    pc = 0
    while pc < len(program):
        op, *args = program[pc]
        pc += 1  # now also the 1-based number of the current instruction
        if len(stack) < NEEDS.get(op, 0):
            print(f"error at {pc}: stack underflow")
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
            pc = labels[args[0]]
        elif op == "jzero":
            if stack.pop() == 0:
                pc = labels[args[0]]
        elif op == "halt":
            break

    print("stack:" + "".join(f" {value}" for value in stack))


def main():
    sys.set_int_max_str_digits(0)  # allow printing arbitrarily large results
    program = [
        line.split()
        for line in sys.stdin
        if line.strip() and not line.startswith(";")
    ]
    run(program)


if __name__ == "__main__":
    main()
