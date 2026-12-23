import json
for t in ['{"a": [1, 2.5, "x\\u00e9\\n\\ud83d\\ude00"], "b": null, "c": {"d": true}}', '[]', '{}', '[1,]', '{"a":1,}', '{"a" 1}', '[1 2]', '"abc', 'nul', '01', '-', '1.5e3', '-0', '1e400', '  [1]  x', '{a:1}', '"\\x"', '"\t"', '', '[1', '{"k": 12345678901234567890}', 'NaN', '{"a":1,"a":2}']:
    try:
        d = json.loads(t)
        print(d, json.dumps(d), json.dumps(d, indent=2, sort_keys=True), json.dumps(d, separators=(",", ":"), ensure_ascii=False))
    except json.JSONDecodeError as e:
        print("bad", e)
d = json.loads('{"items": [{"name": "a", "qty": 2, "price": 1.5}, {"name": "b", "qty": 1, "price": 4}]}')
total = 0
for it in d["items"]:
    total += it["qty"] * it["price"]
    print(f"{it['name']:<5}{it['price']:>8.2f}")
print(total, sorted(d["items"], key=lambda x: -x["price"])[0]["name"], len(d["items"]), "x" in d, d.get("zz", 3))
print(json.dumps({"k": (1, 2), 3: None, "s": 'q"\\/'}), json.dumps([]), json.dumps({"a": [], "b": {}, "c": [1, [2]]}, indent=4))
try:
    print(d["nope"])
except KeyError as e:
    print("key", e)
def walk(x, d=0):
    if isinstance(x, dict):
        for k, v in x.items():
            print(" " * d + k)
            walk(v, d + 1)
    elif isinstance(x, list):
        for v in x:
            walk(v, d + 1)
    else:
        print(" " * d + str(x))
walk(d)
