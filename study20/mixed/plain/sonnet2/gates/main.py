#!/usr/bin/env python3
"""gates - check, tabulate and simulate digital circuits (see gates.txt)."""
import sys
import threading

import cli


def main():
    # Expressions may be nested very deeply, and they are handled recursively.
    sys.setrecursionlimit(200000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    threading.stack_size(256 * 1024 * 1024)
    status = [70]
    worker = threading.Thread(
        target=lambda: status.__setitem__(0, cli.run(sys.argv[1:])))
    worker.start()
    worker.join()
    return status[0]


if __name__ == "__main__":
    sys.exit(main())
