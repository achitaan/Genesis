"""Paired translation checks. Each business rule has one deliberate semantic error."""

import json, subprocess as sp, sys, tempfile
from pathlib import Path
from generation import compiler, here

# Only integral +,-,* on a shared exact domain, no overflow or differing rounding.
cases = [
    ("invoice cents", "x*125", "x*120"),
    ("net after refund", "100000-x", "100000+x"),
    ("inclusive range", "x+1", "x"),
    ("units to milliseconds", "1000*x", "100*x"),
    ("tax plus base", "x*108", "x*8"),
    ("delivery plus fee", "x*45+299", "x*45+199"),
    ("remaining seats", "(100000-x)*2", "100000-x*2"),
    ("two sided transfer", "(x+5)+(100000-x-5)", "(x+5)+(100000-x)"),
    ("square area", "x*x", "x+x"),
    ("pair count numerator", "x*(x-1)", "x*(x+1)"),
    ("stock after shrink", "x*10-x", "x*10-1"),
    ("reverse page", "100000-(x+1)", "100000-x+1"),
]


def genesis(d):
    results = {}
    for name, spec, bug in cases:
        row = results[name] = {}
        for valid, expr in [(True, spec), (False, bug)]:
            src = d / "rule.gen"
            src.write_text(
                f"@rule(x:I)I requires x>=0 && x<=100000 ensures result=={spec} {{{expr}}} @main!io{{print(rule(17))}}"
            )
            exe = d / "rule"
            process = sp.run(
                [compiler, "build", src, "-o", exe],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if valid:
                assert process.returncode == 0, process.stderr
                assert int(sp.check_output([exe])) == eval(
                    spec, {"__builtins__": {}}, {"x": 17}
                )
                exe.unlink()
                row["control"] = "passed"
            else:
                assert (
                    process.returncode == 1
                    and "E_UNPROVED" in process.stderr
                    and not exe.exists()
                ), process
                row["mutant"] = (
                    process.stderr.split("E_UNPROVED ")[1].split(" (")[0].strip()
                )
    return results


def standard(d, language):
    # Both variants and the specification are present in every translation unit.
    # Check all x at runtime so the experiment also confirms every fault is real.
    source = ""
    for _, spec, bug in cases:
        for expr in [spec, bug]:
            if language == "rust":
                source += f'println!("{{}}", (0i64..=100000).filter(|&x| ({expr})!=({spec})).count());\n'
            elif language == "python":
                source += f"print(sum(({expr})!=({spec}) for x in range(100001)))\n"
            elif language == "cpp":
                source += f'{{int n=0;for(long long x=0;x<=100000;++x)n+=({expr})!=({spec});printf("%d\\n",n);}}\n'
            else:
                source += f"{{let n=0;for(let x=0;x<=100000;x++)if(({expr})!==({spec})) n++;console.log(n);}}\n"
    if language == "rust":
        source = "fn main(){\n" + source + "}"
        build = ["rustc", "-O", "rules.rs", "-o", "rules_rs"]
        run = ["./rules_rs"]
    elif language == "cpp":
        source = "#include <cstdio>\nint main(){\n" + source + "}"
        build = ["g++", "-std=c++20", "-O2", "rules.cpp", "-o", "rules_cpp"]
        run = ["./rules_cpp"]
    elif language == "python":
        build = [sys.executable, "-m", "py_compile", "rules.py"]
        run = [sys.executable, "rules.py"]
    else:
        tsc = here.parent / "node_modules/.bin/tsc"
        build = [
            tsc if tsc.is_file() else "tsc",
            "--strict",
            "--target",
            "ES2020",
            "--noEmitOnError",
            "rules.ts",
        ]
        run = ["node", "rules.js"]
    suffix = {"python": "py", "cpp": "cpp", "ts": "ts", "rust": "rs"}[language]
    (d / ("rules." + suffix)).write_text(source)
    sp.run(build, check=True, cwd=d)
    counts = list(map(int, sp.check_output(run, cwd=d).split()))
    assert (
        len(counts) == len(cases) * 2 and not any(counts[::2]) and min(counts[1::2]) > 0
    )
    return counts[1::2]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        result = dict(genesis=genesis(d), runtime_mismatch_counts={})
        for lang in ["python", "rust", "cpp", "ts"]:
            counts = standard(d, lang)
            result["runtime_mismatch_counts"][lang] = counts
            print(lang, "compiled, faults observed at runtime", len(counts))
        assert len({tuple(v) for v in result["runtime_mismatch_counts"].values()}) == 1
        print("Genesis controls compiled and mutants rejected", len(cases))
        if len(sys.argv) > 1:
            with open(sys.argv[1], "x") as out:
                json.dump(result, out, indent=2)
