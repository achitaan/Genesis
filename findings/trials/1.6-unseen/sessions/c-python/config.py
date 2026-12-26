import sys


def main():
    layer = "base"
    keys = {}
    bad = 0
    for raw in sys.stdin.read().split("\n"):
        line = raw.strip()
        words = line.split()
        if not words or words[0] == "#":
            continue
        if len(words) == 2 and words[0] == "layer":
            layer = words[1]
        elif len(words) == 2 and words[0] == "unset":
            if words[1] in keys:
                del keys[words[1]]
            else:
                bad += 1
        elif line.count("=") == 1:
            key, value = line.split("=")
            key = key.strip()
            if len(key.split()) != 1:
                bad += 1
                continue
            replaced = keys[key][1] + 1 if key in keys else 0
            keys[key] = (layer, replaced, value.strip())
        else:
            bad += 1
    for key in sorted(keys):
        name, replaced, value = keys[key]
        out = f"{key} {name} {replaced}"
        if value:
            out += " " + value
        print(out)
    print("bad", bad)


main()
