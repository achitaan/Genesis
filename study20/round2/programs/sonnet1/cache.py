import sys
from collections import OrderedDict


def main():
    lines = sys.stdin.read().splitlines()
    if not lines:
        return
    capacity = int(lines[0])
    cache = OrderedDict()
    hits = misses = evictions = 0

    for line in lines[1:]:
        if not line.strip():
            continue
        command, key, *rest = line.split(" ", 2)
        if command == "put":
            cache[key] = rest[0] if rest else ""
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
    gets = hits + misses
    rate = f"{100 * hits / gets:.1f}%" if gets else "-"
    print(f"hits {hits} misses {misses} evictions {evictions}")
    print(f"rate {rate}")


if __name__ == "__main__":
    main()
