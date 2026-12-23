"""Print a numbered outline of a document with body word counts per heading."""

import re
import sys

HEADING = re.compile(r"(#{1,6}) (.+)")


def main():
    counters = [0] * 6
    headings = []  # each entry is [level, number, title, word count]
    total = 0

    for line in sys.stdin:
        match = HEADING.fullmatch(line.rstrip("\n"))
        if match:
            level = len(match.group(1))
            counters[level - 1] += 1
            counters[level:] = [0] * (6 - level)
            number = ".".join(map(str, counters[:level]))
            headings.append([level, number, match.group(2), 0])
        else:
            words = len(line.split())
            total += words
            if headings:
                headings[-1][3] += words

    for level, number, title, words in headings:
        indent = "  " * (level - 1)
        print(f"{indent}{number} {title} ({words} words)")
    print(f"total: {total}")


if __name__ == "__main__":
    main()
