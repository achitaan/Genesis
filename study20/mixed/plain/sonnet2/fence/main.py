#!/usr/bin/env python3
"""fence - check and test firewall policies (see fence.txt)."""
import sys

import cli

if __name__ == "__main__":
    sys.setrecursionlimit(20000)   # long chains of includes
    sys.exit(cli.run(sys.argv[1:]))
