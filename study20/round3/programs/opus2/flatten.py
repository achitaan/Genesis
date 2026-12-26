"""Print every leaf value of a JSON document with its path."""
import json
import re
import sys

PLAIN_KEY = re.compile(r"[A-Za-z0-9_]+")


def leaves(value, path="$", depth=0):
    """Yield (path, depth, value) for each leaf, in document order."""
    if isinstance(value, dict) and value:
        for key, child in value.items():
            step = f".{key}" if PLAIN_KEY.fullmatch(key) else f'["{key}"]'
            yield from leaves(child, path + step, depth + 1)
    elif isinstance(value, list) and value:
        for index, child in enumerate(value):
            yield from leaves(child, f"{path}[{index}]", depth + 1)
    else:
        yield path, depth, value


def main():
    count = 0
    max_depth = 0
    for path, depth, value in leaves(json.load(sys.stdin)):
        # ensure_ascii=False keeps non-ASCII characters as they are.
        print(f"{path} = {json.dumps(value, ensure_ascii=False)}")
        count += 1
        max_depth = max(max_depth, depth)
    print(f"leaves: {count}, depth: {max_depth}")


if __name__ == "__main__":
    main()
