# Phylogenetic tree toolkit: reads Newick records and answers queries on them.
#
#   tree NAME <newick, possibly over several lines ending in ';'>
#   show NAME | stats NAME | leaves NAME
#   mrca NAME A B ... | dist NAME A B | matrix NAME
#   reroot NEW NAME LEAF | prune NEW NAME LEAF... | rf A B
#   upgma NEW followed by a distance table and 'end'

import sys
from inspect import signature
from itertools import combinations


class NewickError(Exception):
    pass


class Node:
    def __init__(self, name="", length=None):
        self.name = name
        self.length = length
        self.children = []
        self.parent = None

    def adopt(self, child):
        child.parent = self
        self.children.append(child)
        return child

    @property
    def is_leaf(self):
        return not self.children

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()

    def leaves(self):
        return (n for n in self.walk() if n.is_leaf)

    def path_to_root(self):
        node = self
        while node is not None:
            yield node
            node = node.parent

    def depth_length(self):
        return sum(n.length or 0.0 for n in self.path_to_root() if n.parent)

    def __len__(self):
        return sum(1 for _ in self.leaves())


class Scanner:
    """Character-level recursive descent over one Newick string."""

    SPECIAL = "(),:;[]'"

    def __init__(self, text):
        self.text = text
        self.i = 0

    def peek(self):
        self.skip()
        return self.text[self.i] if self.i < len(self.text) else ""

    def skip(self):
        while self.i < len(self.text):
            if self.text[self.i].isspace():
                self.i += 1
            elif self.text[self.i] == "[":
                end = self.text.find("]", self.i)
                if end < 0:
                    self.fail("unterminated comment")
                self.i = end + 1
            else:
                break

    def fail(self, why):
        raise NewickError(f"{why} at column {self.i + 1}")

    def accept(self, char):
        if self.peek() == char:
            self.i += 1
            return True
        return False

    def label(self):
        if self.accept("'"):
            parts = []
            while True:
                end = self.text.find("'", self.i)
                if end < 0:
                    self.fail("unterminated quote")
                parts.append(self.text[self.i:end])
                self.i = end + 1
                if not self.text.startswith("'", self.i):
                    return "".join(parts)
                parts.append("'")
                self.i += 1
        self.skip()
        start = self.i
        while (self.i < len(self.text) and self.text[self.i] not in self.SPECIAL
               and not self.text[self.i].isspace()):
            self.i += 1
        return self.text[start:self.i].replace("_", " ")

    def subtree(self):
        node = Node()
        if self.accept("("):
            node.adopt(self.subtree())
            while self.accept(","):
                node.adopt(self.subtree())
            if not self.accept(")"):
                self.fail("expected ')'")
        node.name = self.label()
        if self.accept(":"):
            raw = self.label()
            try:
                node.length = float(raw)
            except ValueError:
                self.fail(f"bad branch length {raw!r}")
            if not 0 <= node.length < float("inf"):
                self.fail("branch length out of range")
        if node.is_leaf and not node.name:
            self.fail("unnamed leaf")
        return node


def parse_newick(text):
    scanner = Scanner(text)
    root = scanner.subtree()
    if not scanner.accept(";"):
        scanner.fail("expected ';'")
    if scanner.peek():
        scanner.fail("text after ';'")
    seen = set()
    for leaf in root.leaves():
        if leaf.name in seen:
            raise NewickError(f"duplicate leaf {leaf.name!r}")
        seen.add(leaf.name)
    return root


def quote(name):
    if any(c in Scanner.SPECIAL or c == "_" for c in name):
        return "'" + name.replace("'", "''") + "'"
    return name.replace(" ", "_")


def to_newick(node):
    inner = ""
    if node.children:
        inner = "(" + ",".join(map(to_newick, node.children)) + ")"
    suffix = "" if node.length is None else f":{node.length:g}"
    return inner + quote(node.name) + suffix


def draw(node, prefix="", tail=True, top=True):
    label = node.name or "+"
    if node.length is not None and not top:
        label += f" ({node.length:g})"
    connector = "" if top else ("`-- " if tail else "|-- ")
    yield prefix + connector + label
    if not top:
        prefix += "    " if tail else "|   "
    for i, child in enumerate(node.children):
        yield from draw(child, prefix, i == len(node.children) - 1, False)


def find_leaf(root, name):
    wanted = name.replace("_", " ")
    for leaf in root.leaves():
        if leaf.name == wanted:
            return leaf
    raise NewickError(f"no leaf named {wanted!r}")


def common_ancestor(nodes):
    first, *others = nodes
    chain = list(first.path_to_root())
    for other in others:
        lineage = set(map(id, other.path_to_root()))
        chain = [n for n in chain if id(n) in lineage]
    return chain[0]


def distance(a, b):
    meet = common_ancestor([a, b])
    return a.depth_length() + b.depth_length() - 2 * meet.depth_length()


def clades(root):
    """Non-trivial bipartitions, normalised to the side without a pivot leaf."""
    everyone = frozenset(n.name for n in root.leaves())
    pivot = min(everyone)
    found = set()
    for node in root.walk():
        side = frozenset(n.name for n in node.leaves())
        if pivot in side:
            side = everyone - side
        if 1 < len(side) < len(everyone) - 1:
            found.add(side)
    return found


def copy_tree(node):
    clone = Node(node.name, node.length)
    for child in node.children:
        clone.adopt(copy_tree(child))
    return clone


def collapse(node):
    """Remove internal nodes with a single child, adding branch lengths."""
    node.children = [collapse(c) for c in node.children]
    for child in node.children:
        child.parent = node
    if len(node.children) != 1:
        return node
    only = node.children[0]
    if node.length is not None or only.length is not None:
        only.length = (node.length or 0) + (only.length or 0)
    only.parent = node.parent
    return only


def prune(root, names):
    tree = copy_tree(root)
    doomed = [find_leaf(tree, n) for n in names]
    if len(tree) - len(set(map(id, doomed))) < 2:
        raise NewickError("pruning would leave fewer than two leaves")
    for leaf in doomed:
        node = leaf
        while node.parent is not None and not node.children:
            parent = node.parent
            if node in parent.children:
                parent.children.remove(node)
            node = parent
    tree = collapse(tree)
    tree.parent = None
    tree.length = None
    return tree


def reroot(root, name):
    """Root the tree halfway along the branch leading to the named leaf."""
    tree = copy_tree(root)
    leaf = find_leaf(tree, name)
    if leaf.parent is None:
        raise NewickError("cannot reroot a single node")
    half = None if leaf.length is None else leaf.length / 2
    above, carried = leaf.parent, half
    new_root = Node()
    above.children.remove(leaf)
    leaf.length = half
    new_root.adopt(leaf)
    attach = new_root
    while above is not None:
        upward, old_length = above.parent, above.length
        if upward is not None:
            upward.children.remove(above)
        above.length = carried
        attach.adopt(above)
        attach, above, carried = above, upward, old_length
    new_root = collapse(new_root)
    new_root.parent = None
    return new_root


def upgma(labels, table):
    """Average-linkage clustering of a symmetric distance table."""
    clusters = {i: (Node(label), 1, 0.0) for i, label in enumerate(labels)}
    dist = {frozenset((i, j)): table[i][j] for i, j in combinations(range(len(labels)), 2)}
    next_id = len(labels)
    while len(clusters) > 1:
        pair = min(dist, key=lambda p: (dist[p], sorted(p)))
        i, j = sorted(pair)
        height = dist.pop(pair) / 2
        (a, na, ha), (b, nb, hb) = clusters.pop(i), clusters.pop(j)
        a.length, b.length = height - ha, height - hb
        parent = Node()
        parent.adopt(a)
        parent.adopt(b)
        for k in clusters:
            merged = dist.pop(frozenset((i, k))) * na + dist.pop(frozenset((j, k))) * nb
            dist[frozenset((next_id, k))] = merged / (na + nb)
        clusters[next_id] = (parent, na + nb, height)
        next_id += 1
    return next(iter(clusters.values()))[0]


def read_table(rows):
    labels, values = [], []
    for row in rows:
        name, *cells = row.split()
        labels.append(name)
        try:
            values.append([float(c) for c in cells])
        except ValueError:
            raise NewickError(f"non-numeric distance in row {name}") from None
    n = len(labels)
    if n < 2 or len(set(labels)) != n or any(len(v) != n for v in values):
        raise NewickError("distance table must be square with unique names")
    for i in range(n):
        if values[i][i] != 0 or any(values[i][j] != values[j][i] or values[i][j] < 0
                                    for j in range(n)):
            raise NewickError("distances must be symmetric, non-negative, zero on diagonal")
    return labels, values


class Toolkit:
    def __init__(self, stream):
        self.stream = enumerate(stream, 1)
        self.trees = {}

    def get(self, name):
        if name not in self.trees:
            raise NewickError(f"no tree {name!r}")
        return self.trees[name]

    def do_show(self, name):
        print("\n".join(draw(self.get(name))))

    def do_stats(self, name):
        tree = self.get(name)
        nodes = list(tree.walk())
        tips = [n for n in nodes if n.is_leaf]
        height = max(sum(1 for _ in n.path_to_root()) - 1 for n in tips)
        total = sum(n.length or 0 for n in nodes if n.parent)
        binary = all(len(n.children) in (0, 2) for n in nodes)
        far = max(tips, key=Node.depth_length)
        print(f"{name}: {len(tips)} leaves, {len(nodes) - len(tips)} internal, "
              f"height {height}, {'binary' if binary else 'multifurcating'}")
        print(f"  total length {total:g}; farthest leaf {far.name} at {far.depth_length():g}")

    def do_leaves(self, name):
        print(", ".join(sorted(n.name for n in self.get(name).leaves())))

    def do_mrca(self, name, first, second, *more):
        tree = self.get(name)
        node = common_ancestor([find_leaf(tree, x) for x in (first, second, *more)])
        members = sorted(n.name for n in node.leaves())
        print(f"mrca {node.name or '(unnamed)'}: {len(members)} leaves [{', '.join(members)}]")

    def do_dist(self, name, a, b):
        tree = self.get(name)
        x, y = find_leaf(tree, a), find_leaf(tree, b)
        print(f"d({x.name}, {y.name}) = {distance(x, y):.3f}")

    def do_matrix(self, name):
        tips = sorted(self.get(name).leaves(), key=lambda n: n.name)
        if len(tips) > 8:
            raise NewickError("matrix is limited to 8 leaves")
        print(" " * 8 + "".join(f"{t.name[:7]:>8}" for t in tips))
        for a in tips:
            print(f"{a.name[:7]:<8}" + "".join(f"{distance(a, b):8.2f}" for b in tips))

    def do_reroot(self, new, name, leaf):
        self.trees[new] = reroot(self.get(name), leaf)
        print(f"{new} = {to_newick(self.trees[new])};")

    def do_prune(self, new, name, first, *more):
        self.trees[new] = prune(self.get(name), (first, *more))
        print(f"{new} = {to_newick(self.trees[new])};")

    def do_rf(self, a, b):
        one, two = self.get(a), self.get(b)
        if {n.name for n in one.leaves()} != {n.name for n in two.leaves()}:
            raise NewickError("trees have different leaf sets")
        left, right = clades(one), clades(two)
        print(f"rf({a}, {b}) = {len(left ^ right)} ({len(left & right)} shared splits)")

    def do_upgma(self, new):
        rows = []
        for _, line in self.stream:
            if line.strip() == "end":
                break
            if line.strip():
                rows.append(line)
        else:
            raise NewickError("table not closed with 'end'")
        self.trees[new] = upgma(*read_table(rows))
        print(f"{new} = {to_newick(self.trees[new])};")

    def do_tree(self, name, first):
        chunks = [first]
        while ";" not in chunks[-1]:
            following = next(self.stream, None)
            if following is None:
                raise NewickError("tree not terminated by ';'")
            chunks.append(following[1].strip())
        self.trees.pop(name, None)
        self.trees[name] = parse_newick(" ".join(chunks))
        print(f"read {name} ({len(self.trees[name])} leaves)")

    def run(self):
        for number, line in self.stream:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            verb, *args = line.split()
            if verb == "tree":
                args = line.split(maxsplit=2)[1:]
            handler = getattr(self, "do_" + verb, None)
            try:
                if handler is None:
                    raise NewickError(f"unknown command {verb!r}")
                try:
                    signature(handler).bind(*args)
                except TypeError:
                    raise NewickError(f"wrong number of arguments for {verb}") from None
                handler(*args)
            except NewickError as exc:
                print(f"line {number}: {exc}")


if __name__ == "__main__":
    Toolkit(sys.stdin).run()
