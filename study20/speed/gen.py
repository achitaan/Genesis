"""Write larger inputs for the eight tasks with options and files (../files and ../files2): gen.py FOLDER.

Every task gets FOLDER/TASK/args, the command line, and FOLDER/TASK/files, the folder it runs in.
"""
import json
import random
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
R = random.Random(20)
WORDS = """time file open close print write read list paper stone river north south light heavy round green order
price total entry field value index table chair window garden bridge market train letter number simple common""".split()


def words(low, high):
    return " ".join(R.choice(WORDS) for _ in range(R.randint(low, high)))


def put(task, path, text):
    path = OUT / task / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def csvsum():
    put("csvsum", "args", "data --by region --by product --calc count --calc total=sum:amount --calc mean:amount "
        "--where amount>10 --sort total:desc --total")
    for i in range(8):
        rows = [f'{R.choice(WORDS)},"{R.choice(WORDS)}, {R.choice(WORDS[:9])}",{R.randint(0, 99999) / 100},{words(2, 5)}'
                for _ in range(15000)]
        put("csvsum", f"files/data/part{i}.csv", "region,product,amount,note\n" + "\n".join(rows) + "\n")


def filer():
    put("filer", "args", "run inbox --into sorted --recursive")
    rules = "".join(f"[rule r{i}]\nmatch = *.t{i}\nfolder = kind{i}/{{type}}\n" for i in range(12))
    put("filer", "files/filer.ini", rules)
    for i in range(6000):
        put("filer", f"files/inbox/d{i % 40}/{R.choice(WORDS)}{i % 700}.t{R.randrange(15)}", words(20, 60) + "\n")


def snips():
    put("snips", "args", "docs --source src")
    for i in range(400):
        parts = []
        for j in range(12):
            body = "\n".join("    " * R.randint(1, 3) + words(3, 8) for _ in range(12))
            parts.append(f"# {words(4, 9)}\n# [snip s{i}-{j}]\n{body}\n# [/snip s{i}-{j}]\n")
        put("snips", f"files/src/m{i}.py", "\n".join(parts))
    for i in range(400):
        parts = []
        for j in range(12):
            parts.append(f"## {words(2, 5)}\n\n{words(20, 40)}\n\n<!-- snip s{R.randrange(400)}-{R.randrange(12)} -->\n"
                         f"```\n{words(3, 8)}\n```\n<!-- /snip -->\n")
        put("snips", f"files/docs/p{i}.md", "\n".join(parts))


def stock():
    items = {}
    for i in range(6000):
        items[f"K-{i:05}"] = {"name": words(1, 4), "unit": "pcs", "min": R.randint(0, 50), "price": f"{R.randint(1, 9999) / 100:.2f}",
                              "tags": sorted(set(R.sample(WORDS, 3))), "places": {"main": R.randint(500, 900), "van": R.randint(500, 900)}}
    put("stock", "files/stock.json", json.dumps({"place": "main", "next": 1, "items": items}, indent=2) + "\n")
    put("stock", "files/stock.log", "")
    put("stock", "files/moves.txt", "".join(R.choice(("receive", "issue")) + f" K-{R.randrange(6000):05} {R.randint(1, 9)} main {words(1, 3)}\n"
                                            for _ in range(60000)))
    put("stock", "args", "apply moves.txt")


def locales():
    def tree(share):
        return {f"{WORDS[a]}{a}": {f"{WORDS[b]}{b}": {f"k{c}": texts[a, b, c] for c in range(12) if R.random() < share}
                                   for b in range(25)} for a in range(25)}
    texts = {(a, b, c): words(3, 9) + " {name}" for a in range(25) for b in range(25) for c in range(12)}
    put("locales", "args", "sync --fill base")
    for lang, share in (("en", 1), ("de", .9), ("fr", .8), ("it", .7), ("nl", .6), ("pl", .9)):
        put("locales", f"files/locales/{lang}.json", json.dumps(tree(share), indent=2) + "\n")


def logwatch():
    put("logwatch", "args", "scan rules.txt logs --alerts alerts.txt")
    put("logwatch", "files/rules.txt", "".join(f"[r{i}]\ncontains = {WORDS[i]} {WORDS[i + 9]}\ncount = 3\n" for i in range(8)))
    for i in range(20):
        lines = []
        for j in range(5000):
            s = j * 7 + R.randrange(7)
            level = R.choice(("DEBUG", "INFO", "INFO", "WARN", "ERROR"))
            lines.append(f"2026-03-{1 + i:02} {s // 3600:02}:{s // 60 % 60:02}:{s % 60:02} {level} {R.choice(WORDS)}: {words(4, 12)}\n")
        put("logwatch", f"files/logs/app{i}.log", "".join(lines))


def relnotes():
    put("relnotes", "args", "release --date 2026-03-01")
    put("relnotes", "files/VERSION", "1.4.2\n")
    put("relnotes", "files/CHANGELOG.md", "# Changelog\n\n" + "\n".join(
        f"## 1.{4 - i // 50}.{99 - i}\n\n" + "".join(f"- {words(6, 14)}\n" for _ in range(20)) for i in range(97)))
    for i in range(8000):
        head = f"@author {R.choice(WORDS).title()}\n" + (f"@scope {R.choice(WORDS)}\n" if R.random() < .5 else "")
        text = "\n".join(words(5, 12) + "." for _ in range(R.randint(1, 5)))
        put("relnotes", f"files/changes/{i}.{R.choice(('feature', 'fix', 'docs'))}.md", head + text + "\n")


def render():
    put("render", "args", "templates build --vars site.ini --profile live --prune")
    names = [f"{w}{i}" for i, w in enumerate(WORDS)]
    put("render", "files/site.ini", "".join(f"{n} = {words(1, 4)}\n" for n in names) + "ports = 80, 443, 8080, 9000\nbase = ${"
        + names[0] + "}/x\n[live]\n" + names[1] + " = live\n")
    for i in range(500):
        lines = []
        for _ in range(20):
            lines.append(f"{words(4, 9)} {{{{ {R.choice(names)} | upper }}}} and {{{{ {R.choice(names)} }}}}")
            lines += ["% for p in ports", f"listen {{{{ p }}}} {{{{ {R.choice(names)} | quote }}}}", "% end", words(3, 9)]
        put("render", f"files/templates/d{i % 20}/t{i}.conf.tmpl", "\n".join(lines) + "\n")


for make in (csvsum, filer, snips, stock, locales, logwatch, relnotes, render):
    make()
