"""The value given to sys.exit may be a number, a text or None in one variable."""
import sys


def pick(n):
    return "bye" if n == 0 else None if n == 1 else n


def main():
    words = sys.stdin.read().split()
    print(len(words))
    sys.exit(pick(len(words) + 3))


main()
