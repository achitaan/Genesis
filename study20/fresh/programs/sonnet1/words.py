#!/usr/bin/env python3
"""Report word frequencies for the text on stdin."""
import re
import sys
from collections import Counter


def main():
    text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    counts = Counter(re.findall(r"[a-z]+", text.lower()))
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for word, count in ranked[:10]:
        print(count, word)
    print("distinct", len(counts))
    longest = min(counts, key=lambda word: (-len(word), word), default="-")
    print("longest", longest)


if __name__ == "__main__":
    main()
