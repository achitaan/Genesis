#!/usr/bin/env python3
"""Print every leaf of a JSON document with its path."""
import json
import re
import sys

PLAIN_KEY = re.compile(r"[A-Za-z0-9_]+")


def step(key):
    return f".{key}" if PLAIN_KEY.fullmatch(key) else f'["{key}"]'


def format_leaf(value):
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        return "[]"
    return json.dumps(value)


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.setrecursionlimit(100000)
    document = json.loads(sys.stdin.read())

    leaves = 0
    max_depth = 0
    # Explicit stack; children are pushed reversed to keep document order.
    stack = [("$", document, 0)]
    while stack:
        path, value, depth = stack.pop()
        if isinstance(value, dict) and value:
            children = [(path + step(k), v, depth + 1) for k, v in value.items()]
            stack.extend(reversed(children))
        elif isinstance(value, list) and value:
            children = [(f"{path}[{i}]", v, depth + 1) for i, v in enumerate(value)]
            stack.extend(reversed(children))
        else:
            print(f"{path} = {format_leaf(value)}")
            leaves += 1
            max_depth = max(max_depth, depth)
    print(f"leaves: {leaves}, depth: {max_depth}")


if __name__ == "__main__":
    main()
