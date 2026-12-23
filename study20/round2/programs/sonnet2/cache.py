import sys
from collections import OrderedDict


def main():
    lines = sys.stdin.read().splitlines()
    capacity = int(lines[0])
    cache = OrderedDict()
    hits = misses = evictions = 0

    for line in lines[1:]:
        if not line.strip():
            continue
        parts = line.split(" ", 2)
        command, key = parts[0], parts[1]
        if command == "put":
            cache[key] = parts[2] if len(parts) > 2 else ""
            cache.move_to_end(key)
            if len(cache) > capacity:
                cache.popitem(last=False)
                evictions += 1
        elif command == "get":
            if key in cache:
                hits += 1
                cache.move_to_end(key)
                print(cache[key])
            else:
                misses += 1
                print("miss")
        elif command == "del":
            cache.pop(key, None)

    print(" ".join(["keys", *cache]))
    print(f"hits {hits} misses {misses} evictions {evictions}")
    gets = hits + misses
    print(f"rate {100 * hits / gets:.1f}%" if gets else "rate -")


if __name__ == "__main__":
    main()
