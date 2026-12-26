"""Print word frequency statistics for the text on stdin."""

import re
import sys
from collections import Counter


def main():
    sys.stdin.reconfigure(errors="replace")
    counts = Counter(re.findall(r"[a-z]+", sys.stdin.read().lower()))
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for word, count in ranked[:10]:
        print(count, word)
    print("distinct", len(counts))
    print("longest", min(counts, key=lambda word: (-len(word), word), default="-"))


if __name__ == "__main__":
    main()
