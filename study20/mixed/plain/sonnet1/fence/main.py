"""Entry point: python3 fence/main.py COMMAND [options] FILE [PACKETS]"""

import sys

from cli import main

if __name__ == "__main__":
    sys.setrecursionlimit(20000)
    sys.exit(main(sys.argv[1:]))
