import sys


def main():
    rows = [f for f in map(str.split, sys.stdin) if f]
    default = rows[0][0]
    rules = {}
    counts = {"allow": 0, "deny": 0}
    for f in rows[1:]:
        who, path = f[1], f[2]
        if f[0] == "rule":
            rules[who, path] = f[3]
            continue
        decision, source = default, "default"
        p = path
        while True:
            hit = next((w for w in (who, "*") if (w, p) in rules), None)
            if hit is not None:
                decision, source = rules[hit, p], hit + ":" + p
                break
            if p == "/":
                break
            p = p[:p.rindex("/")] or "/"
        counts[decision] += 1
        print(decision, source)
    print("allowed", counts["allow"], "denied", counts["deny"])


main()
