import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin.read().splitlines()) if f]
    default = rows[0][0]
    rules = {}
    out = []
    count = {"allow": 0, "deny": 0}
    for f in rows[1:]:
        if f[0] == "rule":
            rules[(f[1], f[2])] = f[3]
            continue
        who, path = f[1], f[2]
        decision, source = default, "default"
        while True:
            key = (who, path)
            if key not in rules:
                key = ("*", path)
            if key in rules:
                decision, source = rules[key], f"{key[0]}:{path}"
                break
            if path == "/":
                break
            path = path[:path.rfind("/")] or "/"
        count[decision] += 1
        out.append(f"{decision} {source}")
    out.append(f"allowed {count['allow']} denied {count['deny']}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
