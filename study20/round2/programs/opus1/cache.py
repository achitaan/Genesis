import sys
from collections import OrderedDict


def main():
    lines = sys.stdin.read().splitlines()
    capacity = int(lines[0])
    cache = OrderedDict()  # least recently used first
    hits = misses = evictions = 0

    for line in lines[1:]:
        if not line.strip():
            continue
        command, key, *rest = line.split(" ", 2)
        if command == "put":
            cache[key] = rest[0]
            cache.move_to_end(key)
            if len(cache) > capacity:
                cache.popitem(last=False)
                evictions += 1
        elif command == "get":
            if key in cache:
                cache.move_to_end(key)
                hits += 1
                print(cache[key])
            else:
                misses += 1
                print("miss")
        elif command == "del":
            cache.pop(key, None)

    print(" ".join(["keys", *cache]))
    print(f"hits {hits} misses {misses} evictions {evictions}")
    gets = hits + misses
    if gets:
        print(f"rate {100 * hits / gets:.1f}%")
    else:
        print("rate -")


if __name__ == "__main__":
    main()
