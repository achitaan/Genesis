def value(s, i):
    while s[i] == " ":
        i += 1
    c = s[i]
    if c == "[":
        out, i = [], i + 1
        while s[i] != "]":
            v, i = value(s, i)
            out.append(v)
            if s[i] == ",":
                i += 1
        return out, i + 1
    if c == "{":
        d, i = {}, i + 1
        while s[i] != "}":
            k, i = value(s, i)
            v, i = value(s, i + 1)
            d[k] = v
            if s[i] == ",":
                i += 1
        return d, i + 1
    if c == '"':
        j = s.index('"', i + 1)
        return s[i + 1:j], j + 1
    j = i
    while j < len(s) and s[j] in "-0123456789":
        j += 1
    return int(s[i:j]), j
def total(v):
    if isinstance(v, dict):
        return sum(total(x) for x in v.values())
    if isinstance(v, list):
        return sum(total(x) for x in v)
    return v if isinstance(v, int) else 0
v, _ = value('{"a": [1, 2, {"b": 3}], "c": "x", "d": -4}', 0)
print(v, total(v), v["a"][2]["b"] if isinstance(v, dict) else None)
