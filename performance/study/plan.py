from pathlib import Path
root=Path(__file__).resolve().parent
ext={'compact':'gen','classic':'gen','typescript':'ts','rust':'rs','python':'py','cpp':'cpp'}
tasks=['levels','stock','digest','schedule']
genesis="""
Both Genesis notations use static types, double quoted strings, // comments, integer / truncating to zero, %, !=, ==, &&, ||, !, and immutable function arguments. A final expression returns a result, or write return expr; inside any block. Use if condition { ... } else { ... }, while condition { ... }, for item in collection { ... }, break; continue; A local declaration let name=expr; is immutable. Only mutable locals and list elements of mutable locals can be reassigned using =. Compound += -= *= /= %= only for simple mutable local names. No increments, ternary, bitwise operators, tuples or implicit conversions. Use [] for a typed empty list. All functions in scope. No methods. Examples of calls:
int(s),str(n),split(s," "),join(listOfStrings," "),len(xs),xs[i],slice(xs,lo,hi),sortStrings(xs),range(lo,hi) exclusive end (max 10 million), min(a,b),max(a,b),abs(a). Lists are immutable values, reassign xs=push(xs,item);. Dict uses string keys. Reassign d=put(d,key,value); getOr(d,key,0) reads or returns fallback, hasField(d,key) tests, keys(d) gives list of all keys. xor32(a,b),and32(a,b),or32(a,b),shl32(x,n),shr32(x,n),mul32(a,b),add32(a,b) all return low 32 bits as unsigned Int, shr32 is logical. Int is a signed safe integer; avoid large decimal literals above 9007199254740991. Use braces. Code uses optional semicolons.
"""
briefs={
'python':'Python 3.12. Each .py file must define def solve(input: str) -> str: .',
'typescript':'TypeScript 5.9, --strict --target ES2023 --module ES2022 on Node 24. Each .ts file must export function solve(input: string): string { ... }.',
'cpp':'C++20. Each .cpp file must include its headers and define std::string solve(const std::string& input) { ... }.',
'rust':'Rust 1.88, edition 2021. Each .rs file must define pub fn solve(input: &str) -> String { ... }.',
'classic':"""Genesis classic notation. Each .gen file must define fn solve(input: Str) -> Str { ... }.
Use fn twice(a: Int) -> Int { a*2 } for helpers. Type names Int, Str, Bool, List<Int>, List<Str>, Dict<Int>. Mutable locals use var x=0; var xs:List<Str>=[]; var d:Dict<Int>=dict();"""+genesis,
'compact':"""Genesis compact notation. Each .gen file must define @solve(input:S)S{ ... }.
Use @twice(a:I)I{a*2} for helpers. Type names I (Int), S (Str), B (Bool), [I], [S], Dict<I>. Mutable locals use x:=0; xs:[S]=[]; d:Dict<I>=dict(); No var keyword needed."""+genesis,
}
def prompt(lang):
    return briefs[lang]+'\n\n'+(root/'tasks.md').read_text()

