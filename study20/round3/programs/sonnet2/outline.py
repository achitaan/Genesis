#!/usr/bin/env python3
"""Print a numbered outline of a document with per-section word counts."""
import re
import sys

HEADING = re.compile(r"(#{1,6}) (.+)")


def main():
    counters = [0] * 6
    sections = []  # [level, number, title, word_count]
    total = 0
    for line in sys.stdin.read().splitlines():
        match = HEADING.fullmatch(line)
        if match:
            level = len(match.group(1))
            counters[level - 1] += 1
            counters[level:] = [0] * (6 - level)
            number = ".".join(str(c) for c in counters[:level])
            sections.append([level, number, match.group(2), 0])
        else:
            words = len(line.split())
            total += words
            if sections:
                sections[-1][3] += words
    for level, number, title, words in sections:
        print(f"{'  ' * (level - 1)}{number} {title} ({words} words)")
    print(f"total: {total}")


if __name__ == "__main__":
    main()
