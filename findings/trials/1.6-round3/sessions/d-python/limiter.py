import sys


def main():
    rows = [p for p in (l.split() for l in sys.stdin.read().split('\n')) if p]
    cap, rate = int(rows[0][0]), int(rows[0][1])
    clients = {}
    for number, (time, name, cost) in enumerate(rows[1:], 1):
        time, cost = int(time), int(cost)
        # last time, tokens, accepted, rejected, spent
        c = clients.get(name)
        if c is None:
            c = clients[name] = [time, cap, 0, 0, 0]
        else:
            c[1] = min(cap, c[1] + rate * (time - c[0]))
            c[0] = time
        if cost <= c[1]:
            c[1] -= cost
            c[2] += 1
            c[4] += cost
        else:
            c[3] += 1
            if cost > cap or rate == 0:
                wait = 'never'
            else:
                wait = (cost - c[1] + rate - 1) // rate
            print(number, name, 'need', wait)
    for name in sorted(clients):
        _, tokens, accepted, rejected, spent = clients[name]
        print(name, accepted, rejected, tokens, spent)


if __name__ == '__main__':
    main()
