tree = {"root": ["a", "b"], "a": ["c"]}
def build(n):
    return {"name": n, "kids": [build(k) for k in tree.get(n, [])]}
def show(t, d=0):
    print("  " * d + t["name"])
    for k in t["kids"]:
        show(k, d + 1)
show(build("root"))
