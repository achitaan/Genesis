import sys, heapq

def main():
    lines = [l.split() for l in sys.stdin.read().split('\n') if l.split()]
    cap, hold = map(int, lines[0])
    free = cap
    state = {}  # user -> (kind, n, grant seq)
    queue = {}  # user -> n, insertion ordered
    heap = []
    seq = 0

    def grant(t, u, n):
        nonlocal free, seq
        seq += 1
        free -= n
        state[u] = ('holding', n, seq)
        heapq.heappush(heap, (t + hold, seq, u))
        print(t, u, 'held', n)

    def serve(t):
        while queue:
            u = next(iter(queue))
            n = queue[u]
            if n > free:
                break
            del queue[u]
            grant(t, u, n)

    for f in lines[1:]:
        t, cmd, u = int(f[0]), f[1], f[2]
        while heap and heap[0][0] <= t:
            e, s, v = heapq.heappop(heap)
            st = state.get(v)
            if st and st[0] == 'holding' and st[2] == s:
                del state[v]
                free += st[1]
                print(e, v, 'expired')
                serve(e)
        st = state.get(u)
        if cmd == 'hold':
            n = int(f[3])
            if st or n > cap:
                print(t, u, 'denied')
            elif not queue and n <= free:
                grant(t, u, n)
            else:
                state[u] = ('waiting', n, 0)
                queue[u] = n
                print(t, u, 'waiting')
        elif cmd == 'pay':
            if st and st[0] == 'holding':
                state[u] = ('paid', st[1], 0)
                print(t, u, 'paid', st[1])
            else:
                print(t, u, 'denied')
        else:
            if not st:
                print(t, u, 'denied')
            else:
                del state[u]
                if st[0] == 'waiting':
                    del queue[u]
                else:
                    free += st[1]
                print(t, u, 'cancelled')
                serve(t)
    held = sum(s[1] for s in state.values() if s[0] == 'holding')
    paid = sum(s[1] for s in state.values() if s[0] == 'paid')
    print(f'free {free} held {held} paid {paid} waiting {len(queue)}')

main()
