from pathlib import Path
root=Path(__file__).resolve().parent
ext={'genesis':'gen','python':'py','rust':'rs','cpp':'cpp','typescript':'ts'}
tasks=['latency','balance','climb','mode','tank']
briefs={
'python':'Python 3.12. Each .py file must define def solve(s: str) -> str: .',
'typescript':'TypeScript 5.9, --strict --target ES2023 --module ES2022 on Node 24. Each .ts file must export function solve(s: string): string { ... }.',
'cpp':'C++20. Each .cpp file must include its headers and define std::string solve(const std::string& s) { ... }.',
'rust':'Rust 1.88, edition 2021. Each .rs file must define pub fn solve(s: &str) -> String { ... }.',
'genesis':'''Genesis 0.5. Each .gen file is @{...} with implicit string s and final expression returning a string. Example @{a:=ints(s); pack([len(a),sum(a)])}
Mutable locals x:=0; assign x=1; x+=2; if cond {...} else {...} while cond {...} for v in xs {...} for i:0..n {...} exclusive. Double quoted strings with + concatenation, == != && || !, < compares strings too, integer / truncates, %, min(a,b), max(a,b), str(n). No ternary, methods, ++ or tuples. Semicolons optional.
ints(s) parses space-separated integers, words(s) splits words, pack([x,y]) renders space-separated ints. Lists use a[i], len(a), sum(a), sortInts(a), sortStrings(a), prefix(a) inclusive running sums, diff(a) consecutive changes (next minus current), argmin(a) and argmax(a) earliest extreme index, filter(a,|v|v>0). freq(wordList) gives string-keyed counts, keys(d) lists keys, getOr(d,k,0) reads.'''
}
def prompt(lang):
    return briefs[lang]+'\n\n'+(root/'tasks.md').read_text()
