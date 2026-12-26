import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin.read().splitlines()) if f]
    cap, rate = int(rows[0][0]), int(rows[0][1])
    clients = {}
    # tokens, last time, accepted, rejected, spent
    out = []
    for number, (time, name, cost) in enumerate(rows[1:], 1):
        time, cost = int(time), int(cost)
        s = clients.get(name)
        if s is None:
            s = clients[name] = [cap, time, 0, 0, 0]
        else:
            s[0] = min(cap, s[0] + (time - s[1]) * rate)
            s[1] = time
        if cost <= s[0]:
            s[0] -= cost
            s[2] += 1
            s[4] += cost
        else:
            s[3] += 1
            wait = "never" if cost > cap or rate == 0 else (cost - s[0] + rate - 1) // rate
            out.append(f"{number} {name} need {wait}")
    for name in sorted(clients):
        tokens, _, accepted, rejected, spent = clients[name]
        out.append(f"{name} {accepted} {rejected} {tokens} {spent}")
    if out:
        print("\n".join(out))


if __name__ == "__main__":
    main()
