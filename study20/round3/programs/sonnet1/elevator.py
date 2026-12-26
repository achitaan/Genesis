#!/usr/bin/env python3
"""Simulate a single one-passenger elevator serving the nearest request first."""
import sys

BOARD_TIME = 2
LEAVE_TIME = 2


def main():
    pending = []  # (time, name, origin, destination), in input order
    for line in sys.stdin.read().splitlines():
        if line.strip():
            time, name, origin, destination = line.split()
            pending.append((int(time), name, int(origin), int(destination)))

    now = 0
    floor = 1
    travelled = 0
    while pending:
        arrived = [i for i, request in enumerate(pending) if request[0] <= now]
        if not arrived:
            now = min(request[0] for request in pending)
            continue
        # min() keeps the first of equal keys, so ties go to the earlier line.
        chosen = min(arrived, key=lambda i: abs(pending[i][2] - floor))
        time, name, origin, destination = pending.pop(chosen)

        approach = abs(origin - floor)
        now += approach
        waited = now - time
        ride = abs(destination - origin)
        now += BOARD_TIME + ride + LEAVE_TIME
        travelled += approach + ride
        floor = destination
        print(f"{name} waited {waited} arrived {now}")

    print(f"floors travelled: {travelled}")


if __name__ == "__main__":
    main()
