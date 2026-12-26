"""Lists made by split, findall and others that later hold other types too."""

# Part 1
import re
x = "a b".split(); x.append(None); print(x)
y = re.findall("a", "aba"); y[0] = 3; print(y)
z = "a\nb".splitlines(); z += [1]; print(z)

# Part 2
import re
y = re.findall("(a)(b)", "abab"); y.append((1, None)); print(y)
z = re.split(",", "a,b"); z.append(4); print(z)
z = re.split("(,)|;", "a,b;c"); z.append(4); print(z)

# Part 3
class W:
    def split(self): return [1, 2]
w = W(); q = w.split(); q.append("a"); print(q)
import textwrap
r = textwrap.wrap("aa bb cc", 4); r.append(1); print(r)
r = "a b c d".rsplit(None, 1); r.append(1); print(r, "a b".split(" ", 1) + [3])
