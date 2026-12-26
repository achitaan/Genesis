"""Fields with the names of what the runtime asks of an object."""
import copy


class Term:
    def __init__(self, name, args=()):
        self.name, self.args = name, args
        self.hash = hash((name, args))
        self.eq, self.lt, self.str, self.repr = 1, 2, "s", "r"
        self.truth, self.deep, self.copy, self.tuple = True, [1], "c", 3

    def __hash__(self):
        return self.hash

    def __eq__(self, other):
        return isinstance(other, Term) and self.name == other.name and self.args == other.args

    def __lt__(self, other):
        return self.name < other.name

    def __repr__(self):
        return f"{self.name}/{len(self.args)}{self.str}{self.repr}"


def main():
    a, b = Term("a"), Term("a")
    f = Term("f", (a, b))
    c = copy.deepcopy(f)
    c.deep.append(2)
    print(a == b, a < f, {a: 1}[b], f, c == f, f.deep, c.deep, f.eq + f.lt + f.tuple, f.truth, f.copy, sorted([f, a]))


main()
