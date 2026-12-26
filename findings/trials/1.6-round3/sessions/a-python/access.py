import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin) if f]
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
            key = (who, p)
            if key not in rules:
                key = ("*", p)
            if key in rules:
                decision, source = rules[key], key[0] + ":" + p
                break
            if p == "/":
                break
            p = p[:p.rindex("/")] or "/"
        counts[decision] += 1
        print(decision, source)
    print("allowed", counts["allow"], "denied", counts["deny"])


main()
