import sys


def main():
    rows = [f for f in map(str.split, sys.stdin) if f]
    cap, rate = int(rows[0][0]), int(rows[0][1])
    clients = {}  # client -> [accepted, rejected, tokens, spent, last]
    for n, (time, name, cost) in enumerate(rows[1:], 1):
        time, cost = int(time), int(cost)
        c = clients.get(name)
        if c is None:
            c = clients[name] = [0, 0, cap, 0, time]
        c[2] = min(cap, c[2] + (time - c[4]) * rate)
        c[4] = time
        if cost <= c[2]:
            c[0] += 1
            c[2] -= cost
            c[3] += cost
        else:
            c[1] += 1
            if cost > cap or rate == 0:
                wait = "never"
            else:
                wait = (cost - c[2] + rate - 1) // rate
            print(n, name, "need", wait)
    for name in sorted(clients):
        print(name, *clients[name][:4])


main()
