"""The object that += or del changes is computed once."""
class N:
    def __init__(self, v):
        self.v = v
        self.xs = []
        self.d = {}
        self.o = None
class Tree:
    def __init__(self):
        self.all = [N(1), N(2), N(3)]
        self.calls = 0
    def find(self, i):
        self.calls += 1
        return self.all[i]
t = Tree()
t.find(1).v += 5
t.find(1).xs.append(3)
t.find(1).d["a"] = 1
t.find(1).d["a"] += 1
t.find(0).o = t.find(2)
t.find(0).o.v *= 3
st = [N(5), N(6), N(7)]
st.pop().v += 1
print(len(st), t.calls, [n.v for n in t.all], t.all[1].d)
k = [0, 1]
st[k.pop()].v -= 2
xs = [10, 20, 30, 40]
xs[k.pop()] += 1
print(k, st[1].v, xs)
q = [[1], [2]]
q.pop()[0] += 5
w = {"a": {"b": 1}}
def key():
    k.append(1)
    return "a"
w[key()]["b"] += 1
w[key()][key()] = 4
print(q, w, k)
s = {1}
def get():
    k.append(2)
    return s
get().add(4)
c = [s]
c[len(k) - len(k)] |= {9}
print(sorted(s), len(k))
