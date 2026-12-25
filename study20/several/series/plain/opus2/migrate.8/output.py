"""Writes what the commands print."""
import sys


def emit(text: str) -> None:
    sys.stdout.write(text)
