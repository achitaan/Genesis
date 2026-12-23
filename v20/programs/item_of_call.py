"""Assigning to an item of a dictionary that a call returns, with a key that can fail."""


class Box:
    def __init__(self, name, parent=None):
        self.name, self.parent, self.values = name, parent, {}

    def find(self, key):
        box = self
        while box is not None:
            if key in box.values:
                return box.values
            box = box.parent
        return self.values


def store(box, node, value):
    box.find(node.name)[node.name] = value


def main():
    outer = Box("n")
    inner = Box("k", outer)
    store(outer, outer, "one")
    store(inner, outer, "two")
    store(inner, inner, "three")
    print(outer.values, inner.values)
    rows = {"a": {}}
    keys = ["x", "y"]
    rows.get("a", {})[keys[1]] = "text"
    rows.setdefault("b", {})[keys[0].upper()] = "more"
    print(rows)


main()
