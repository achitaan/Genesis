import sys


def main():
    lines = sys.stdin.read().splitlines()
    gap = int(lines[0])
    rooms = {}
    for line in lines[1:]:
        p = line.split()
        if p:
            rooms.setdefault(p[0], []).append((int(p[1]), int(p[2])))
    for room in sorted(rooms):
        items = sorted(rooms[room])
        lengths = []
        start, end = items[0]
        for s, e in items[1:]:
            if s <= end + gap:
                end = max(end, e)
            else:
                lengths.append(end - start)
                start, end = s, e
        lengths.append(end - start)
        print(room, len(lengths), sum(lengths), max(lengths), len(items))


main()
