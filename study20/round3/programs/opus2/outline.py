"""Print a numbered outline of a document with word counts per heading."""
import re
import sys

HEADING = re.compile(r"(#{1,6}) (\S.*)")


def main():
    counters = [0] * 6
    headings = []  # [prefix, word count]
    total = 0

    for line in sys.stdin:
        line = line.rstrip("\n")
        match = HEADING.fullmatch(line)
        if match:
            level = len(match.group(1))
            counters[level - 1] += 1
            counters[level:] = [0] * (6 - level)
            number = ".".join(map(str, counters[:level]))
            indent = "  " * (level - 1)
            headings.append([f"{indent}{number} {match.group(2)}", 0])
        else:
            words = len(line.split())
            total += words
            if headings:
                headings[-1][1] += words

    for prefix, words in headings:
        print(f"{prefix} ({words} words)")
    print(f"total: {total}")


if __name__ == "__main__":
    main()
