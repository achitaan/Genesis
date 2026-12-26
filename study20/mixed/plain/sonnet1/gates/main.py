"""Entry point: python3 gates/main.py COMMAND ..."""

import sys
import threading

from cli import main

if __name__ == "__main__":
    # Expressions and part hierarchies are walked recursively and may be deep.
    sys.setrecursionlimit(100000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    threading.stack_size(256 * 1024 * 1024)
    status = []
    worker = threading.Thread(target=lambda: status.append(main(sys.argv[1:])))
    worker.start()
    worker.join()
    sys.exit(status[0] if status else 70)
