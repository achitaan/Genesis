import sys


def main():
    lines = sys.stdin.read().split("\n")
    gap = int(lines[0])
    rooms = {}
    for line in lines[1:]:
        p = line.split()
        if p:
            rooms.setdefault(p[0], []).append((int(p[1]), int(p[2])))
    for room in sorted(rooms):
        blocks = []
        for s, e in sorted(rooms[room]):
            if blocks and s <= blocks[-1][1] + gap:
                blocks[-1][1] = max(blocks[-1][1], e)
            else:
                blocks.append([s, e])
        lens = [e - s for s, e in blocks]
        print(room, len(lens), sum(lens), max(lens), len(rooms[room]))


main()
