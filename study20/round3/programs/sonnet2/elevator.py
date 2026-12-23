#!/usr/bin/env python3
"""Simulate a single one-passenger elevator serving the nearest request first."""
import sys

BOARD_TIME = 2
LEAVE_TIME = 2


def main():
    pending = []  # (time, name, origin, destination), in input order
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        time, name, origin, destination = line.split()
        pending.append((int(time), name, int(origin), int(destination)))

    now = 0
    floor = 1
    travelled = 0
    while pending:
        arrived = [i for i, r in enumerate(pending) if r[0] <= now]
        if not arrived:
            now = min(r[0] for r in pending)
            continue
        # min() keeps the first of equal candidates, i.e. the earlier input line.
        index = min(arrived, key=lambda i: abs(pending[i][2] - floor))
        time, name, origin, destination = pending.pop(index)

        approach = abs(origin - floor)
        ride = abs(destination - origin)
        now += approach
        waited = now - time
        now += BOARD_TIME + ride + LEAVE_TIME
        travelled += approach + ride
        floor = destination
        print(f"{name} waited {waited} arrived {now}")
    print(f"floors travelled: {travelled}")


if __name__ == "__main__":
    main()
