import os
import sys
from collections import defaultdict


def find(weights, prefix, limit):
    matches = [word for word in weights if word.startswith(prefix)]
    matches.sort(key=lambda word: (-weights[word], word))
    return " ".join(matches[:limit]) or "-"


def longest_common_prefix(weights):
    # In sorted order the longest shared prefix is between neighbours.
    words = sorted(weights)
    best = ""
    for pair in zip(words, words[1:]):
        prefix = os.path.commonprefix(pair)
        if len(prefix) > len(best):
            best = prefix
    return best or "-"


def main():
    weights = defaultdict(int)
    for line in sys.stdin:
        fields = line.rstrip("\n").split(" ")
        if fields[0] == "add":
            weights[fields[1]] += int(fields[2])
        elif fields[0] == "find":
            print(find(weights, fields[1], int(fields[2])))
        elif fields[0] == "common":
            print(longest_common_prefix(weights))


if __name__ == "__main__":
    main()
