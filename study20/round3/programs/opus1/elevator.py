"""Simulate a single-passenger elevator that serves the nearest request first."""

import sys

BOARD_SECONDS = 2
LEAVE_SECONDS = 2


def main():
    waiting = []  # unserved requests, in input order
    for line in sys.stdin:
        if line.strip():
            time, name, start, end = line.split()
            waiting.append((int(time), name, int(start), int(end)))

    now = 0
    floor = 1
    travelled = 0

    while waiting:
        # Request times are non-decreasing, so the first one is the earliest.
        now = max(now, waiting[0][0])
        arrived = [request for request in waiting if request[0] <= now]
        # min() keeps the first of equals, so ties go to the earlier line.
        request = min(arrived, key=lambda r: abs(r[2] - floor))
        waiting.remove(request)
        requested, name, start, end = request

        boarding = now + abs(start - floor)
        ride = abs(end - start)
        travelled += abs(start - floor) + ride
        now = boarding + BOARD_SECONDS + ride + LEAVE_SECONDS
        floor = end
        print(f"{name} waited {boarding - requested} arrived {now}")

    print(f"floors travelled: {travelled}")


if __name__ == "__main__":
    main()
