import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin) if f]
    cap, rate = int(rows[0][0]), int(rows[0][1])
    clients = {}  # client -> [last, accepted, rejected, tokens, spent]
    for n, (time, name, cost) in enumerate(rows[1:], 1):
        time, cost = int(time), int(cost)
        c = clients.get(name)
        if c is None:
            c = clients[name] = [time, 0, 0, cap, 0]
        else:
            c[3] = min(cap, c[3] + (time - c[0]) * rate)
            c[0] = time
        if cost <= c[3]:
            c[1] += 1
            c[3] -= cost
            c[4] += cost
        else:
            c[2] += 1
            if cost > cap or rate == 0:
                wait = "never"
            else:
                wait = (cost - c[3] + rate - 1) // rate
            print(n, name, "need", wait)
    for name in sorted(clients):
        print(name, *clients[name][1:])


main()
