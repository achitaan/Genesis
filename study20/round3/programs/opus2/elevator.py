"""Simulate a single-passenger elevator that serves the nearest request first."""
import sys

DOOR_TIME = 2  # seconds to board, and again to leave


def main():
    pending = []  # (request time, name, from floor, to floor), in input order
    for line in sys.stdin:
        if line.strip():
            time, name, start, end = line.split()
            pending.append((int(time), name, int(start), int(end)))

    now = 0
    floor = 1
    travelled = 0
    while pending:
        # Requests are in time order, so the first one is the next to arrive.
        now = max(now, pending[0][0])
        arrived = [request for request in pending if request[0] <= now]
        # min() keeps the first of equals, so ties go to the earlier line.
        request = min(arrived, key=lambda r: abs(r[2] - floor))
        pending.remove(request)

        requested, name, start, end = request
        boarding = now + abs(start - floor)
        ride = abs(end - start)
        travelled += abs(start - floor) + ride
        now = boarding + DOOR_TIME + ride + DOOR_TIME
        floor = end
        print(f"{name} waited {boarding - requested} arrived {now}")

    print(f"floors travelled: {travelled}")


if __name__ == "__main__":
    main()
