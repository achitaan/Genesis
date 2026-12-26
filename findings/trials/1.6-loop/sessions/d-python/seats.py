import sys, heapq

def main():
    lines = [l.split() for l in sys.stdin.read().split('\n')]
    lines = [l for l in lines if l]
    if not lines:
        return
    cap, hold = int(lines[0][0]), int(lines[0][1])
    free = cap
    state = {}  # user -> [status, seats, grant seq]
    waiting = {}  # insertion ordered: user -> n
    heap = []
    seq = 0

    def grant(t, u, n):
        nonlocal free, seq
        seq += 1
        free -= n
        state[u] = ['holding', n, seq]
        heapq.heappush(heap, (t + hold, seq, u))
        print(t, u, 'held', n)

    def serve(t):
        while waiting:
            u = next(iter(waiting))
            n = waiting[u]
            if n > free:
                break
            del waiting[u]
            grant(t, u, n)

    for f in lines[1:]:
        t, cmd, u = int(f[0]), f[1], f[2]
        while heap and heap[0][0] <= t:
            e, s, w = heapq.heappop(heap)
            x = state.get(w)
            if x and x[0] == 'holding' and x[2] == s:
                del state[w]
                free += x[1]
                print(e, w, 'expired')
                serve(e)
        x = state.get(u)
        if cmd == 'hold':
            n = int(f[3])
            if x or n > cap:
                print(t, u, 'denied')
            elif not waiting and n <= free:
                grant(t, u, n)
            else:
                waiting[u] = n
                state[u] = ['waiting', 0, 0]
                print(t, u, 'waiting')
        elif cmd == 'pay':
            if x and x[0] == 'holding':
                x[0] = 'paid'
                print(t, u, 'paid', x[1])
            else:
                print(t, u, 'denied')
        elif cmd == 'cancel':
            if not x:
                print(t, u, 'denied')
            else:
                del state[u]
                free += x[1]
                waiting.pop(u, None)
                print(t, u, 'cancelled')
                serve(t)
    held = sum(x[1] for x in state.values() if x[0] == 'holding')
    paid = sum(x[1] for x in state.values() if x[0] == 'paid')
    print('free %d held %d paid %d waiting %d' % (free, held, paid, len(waiting)))

main()
