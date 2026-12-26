"""Where the output goes."""
import sys


def emit(text: str) -> None:
    sys.stdout.write(text)
