#!/usr/bin/env python3
"""Flatten a JSON document into one "path = value" line per leaf."""
import json
import re
import sys

PLAIN_KEY = re.compile(r"[A-Za-z0-9_]+")


def format_leaf(value):
    if isinstance(value, str):
        return f'"{value}"'
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        return "[]"
    return str(value)


def leaves(document):
    """Yield (path, value, depth) for every leaf, in document order."""
    # An explicit stack avoids the recursion limit on deeply nested input.
    stack = [("$", document, 0)]
    while stack:
        path, value, depth = stack.pop()
        if isinstance(value, dict) and value:
            children = [
                (f"{path}.{key}" if PLAIN_KEY.fullmatch(key) else f'{path}["{key}"]',
                 child, depth + 1)
                for key, child in value.items()
            ]
        elif isinstance(value, list) and value:
            children = [(f"{path}[{i}]", child, depth + 1)
                        for i, child in enumerate(value)]
        else:
            yield path, value, depth
            continue
        stack.extend(reversed(children))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    document = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    count = 0
    deepest = 0
    for path, value, depth in leaves(document):
        print(f"{path} = {format_leaf(value)}")
        count += 1
        deepest = max(deepest, depth)
    print(f"leaves: {count}, depth: {deepest}")


if __name__ == "__main__":
    main()
