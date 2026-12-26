"""Inputs for the third round of fresh tasks. compare.py runs each program on these and on damaged copies."""
import json
import random


def cases():
    r = random.Random(13)
    out = []
    word = lambda: r.choice(["flour", "egg", "milk", "salt", "caf\u00e9", "oil", "beet", "yam"])
    for k in range(6):
        n = [1, 3, 12, 40, 200, 1000][k]
        lines = [r.choice([f"{'#' * r.randrange(1, 8)} {word()} {word()}", " ".join(word() for _ in range(r.randrange(9))), "", "#x", "  " + word()]) for _ in range(n)]
        out.append(("outline", "\n".join(lines) + "\n"))
        t, reqs = 0, []
        for i in range(n):
            t += r.choice([0, 0, 1, 5, 40])
            a, b = r.sample(range(1, 15), 2)
            reqs.append(f"{t} p{i} {a} {b}\n")
        out.append(("elevator", "".join(reqs)))
        code = ["push 3", "push 4"] + [r.choice([f"push {r.randrange(-9, 10**r.randrange(1, 25))}", "dup", "swap", "drop", "add", "sub", "mul", "print", "", "; note", "push 2"]) for _ in range(n)]
        loop = [f"push {n}", "label top", "dup", "jzero end", "dup", "print", "push 1", "sub", "jump top", "label end", "drop"]
        out.append(("stackvm", "\n".join(code + loop + (["halt", "print"] if k % 2 else [])) + "\n"))
        out.append(("stackvm", "\n".join(loop + code) + "\n"))
        amount = lambda: r.choice([str(r.randrange(1, 9)), f"{r.randrange(1, 9)}/{r.randrange(1, 9)}"])
        names = [f"dish{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(n // 2 + 1)]
        blocks = [f"{x} serves {r.randrange(1, 9)}\n" + "".join(f"{amount()} {r.choice(['cup', 'gram', 'spoon'])} {word()}\n" for _ in range(r.randrange(1, 6))) for x in names]
        out.append(("recipes", "\n".join(blocks) + r.choice(["", "\n"]) + "---\n" + "".join(f"{r.choice(names + ['nothing'])} {r.randrange(1, 30)}\n" for _ in range(n))))

        def node(d):
            c = r.randrange(9) if d < 6 else r.randrange(6)
            if c < 6:
                return r.choice([None, True, False, r.randrange(-99, 10**20), "", "a b", "caf\u00e9", [], {}, 0])
            kids = range(r.randrange(1, n // 10 + 4) if d < 2 else r.randrange(4))
            return [node(d + 1) for _ in kids] if c == 6 else {r.choice(["a", "b_1", "x y", "", "\u00e9", "Z", "d.e", "0"]): node(d + 1) for _ in kids}
        out.append(("flatten", json.dumps(node(0) if k % 2 else {"top": [node(1) for _ in range(n)]}, indent=r.choice([None, 2]), ensure_ascii=False) + "\n"))
        teams = ["Red Star", "Ajax", "Real Union Club", "FC-B", "St. Pauli", "\u00d6rebro SK", "Inter"][:k + 2]
        out.append(("league", "".join("{} {}-{} {}\n".format(*(lambda p: (p[0], r.randrange(5), r.randrange(5), p[1]))(r.sample(teams, 2))) for _ in range(n))))
        w = r.randrange(1, 30)
        out.append(("nonogram", "".join("".join(r.choice("##.") for _ in range(w)) + "\n" for _ in range(min(n, 60)))))
        jobs = [f"t{i}" for i in range(min(n, 200))]
        r.shuffle(jobs)
        deps = lambda i: " ".join(r.sample(jobs[:i], min(i, r.randrange(4))) if r.random() < .98 else [r.choice(jobs)])
        out.append(("buildplan", f"{r.randrange(1, 6)}\n" + "".join(f"{j} {r.randrange(1, 12)}: {deps(i)}".rstrip() + "\n" for i, j in enumerate(jobs))))
    out += [("flatten", x) for x in ("[]", "{}", "5", '"x"', "null")] + [("recipes", "soup serves 2\n1/2 cup oil\n---\npie 3\n"), ("nonogram", "...\n...\n"), ("outline", "no headings here\n")]
    return out
