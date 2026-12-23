import sys
from collections import OrderedDict


def main():
    capacity = int(sys.stdin.readline())
    cache = OrderedDict()  # least recently used first
    hits = misses = evictions = 0

    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        command, key = parts[0], parts[1]
        if command == "put":
            cache[key] = parts[2]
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
