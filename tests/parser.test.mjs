import test from "node:test";
import assert from "node:assert/strict";
import { parse, format } from "../dist/compiler/parser.js";

const shape = source => JSON.parse(JSON.stringify(parse(source), (key, value) =>
  ["start", "end", "line", "column", "bodyStart", "bodyEnd"].includes(key) ? undefined : value));

test("declarations, nested types and exact edit ranges", () => {
  const code = [
    'import "./model.gen";',
    "type Box { value: List<Int>, }",
    "enum Choice { Empty, Full(Box) }",
    "// 🧪 a comment",
    "  async fn use<T,U>(x: T, f: Fn<T, Result<U, Str>>) -> Result<U,Str> effects(io, net)",
    "  requires true ensures result == x { await f(x) } // keep",
    'test "run" { use(1, worker); }',
  ].join("\r\n");
  const [dep, box, choice, fn, example] = parse(code, "a.gen");
  assert.equal(dep.path, "./model.gen");
  assert.equal(box.fields[0].type, "List<Int>");
  assert.deepEqual(choice.variants, [{ name: "Empty" }, { name: "Full", type: "Box" }]);
  assert.equal(fn.file, "a.gen");
  assert.deepEqual([fn.line, fn.column], [5, 3]);
  assert.equal(code.slice(fn.start, fn.end), code.slice(code.indexOf("async"), code.indexOf(" // keep")));
  assert.equal(fn.async, true);
  assert.deepEqual(fn.generics, ["T", "U"]);
  assert.equal(fn.params[1].type, "Fn<T,Result<U,Str>>");
  assert.equal(fn.ret, "Result<U,Str>");
  assert.deepEqual(fn.effects, ["io", "net"]);
  assert.equal(fn.requires[0].value, true);
  assert.equal(fn.ensures[0].op, "==");
  assert.equal(fn.body[0].expr.arg.kind, "call");
  assert.equal(example.name, "run");
});

test("implication associates right and binds below arithmetic and boolean operators", () => {
  const [fn] = parse("fn f() -> Bool { !x || y && -a + b * c == 0 => p => q }");
  const expr = fn.body[0].expr;
  assert.equal(expr.op, "=>");
  assert.equal(expr.right.op, "=>");
  assert.equal(expr.left.op, "||");
  assert.equal(expr.left.left.op, "!");
  assert.equal(expr.left.right.op, "&&");
  const eq = expr.left.right.right;
  assert.equal(eq.op, "==");
  assert.equal(eq.left.op, "+");
  assert.equal(eq.left.left.op, "-");
  assert.equal(eq.left.right.op, "*");
});

test("control-flow braces, index assignments, closures, records, matches and literals", () => {
  const [fn] = parse([
    "fn f(xs: List<Int>, ok: Bool) -> Int {",
    "var ys: List<Int>=map(xs, |n: Int| n + 1)",
    "if ok { while ok { break; } } else if !ok { return -1; }",
    "for i in xs { ys[i] = Point { x: 1.0, y: 3e-2 }.x; continue }",
    "match option { Some(n) => n, None => ys[0], _ => 2, } }",
  ].join("\n"));
  const [binding, branch, loop, tail] = fn.body;
  assert.equal(binding.mutable, true);
  assert.equal(binding.value.args[1].kind, "lambda");
  assert.equal(branch.then[0].body[0].kind, "break");
  assert.equal(branch.else[0].then[0].kind, "return");
  assert.equal(loop.iter.name, "xs");
  assert.equal(loop.body[0].target.kind, "index");
  const point = loop.body[0].value.obj;
  assert.equal(point.fields[0].value.float, true);
  assert.equal(point.fields[1].value.value, 0.03);
  assert.equal(loop.body[1].kind, "continue");
  assert.equal(tail.expr.arms[0].binding, "n");
  assert.equal(tail.expr.arms[2].name, "_");
});

test("formatter preserves syntax, comments and raw escapes on repeated runs", () => {
  const code = [
    '/* prior */ fn f<T>(v:T)->T requires true ensures true {',
    'let x:List<List<Int>>=[[2,1]]; // keep me',
    'if 1<2&&x[0][1]>=-1 { return v } else {return (v)} }',
    'test "a" { /* abc\n   def */ let s="\\n\\u0041//";',
    'let inc=|x:Int|x+1; match None{None=>0,Some(x)=>inc(x)} }',
  ].join("\n");
  const pretty = format(code);
  assert.match(pretty, /let x: List<List<Int>> = \[\[2, 1\]\]; \/\/ keep me/);
  assert.match(pretty, /1 < 2 && x\[0\]\[1\] >= -1/);
  assert.ok(pretty.includes('/* abc\n   def */'));
  assert.ok(pretty.includes('"\\n\\u0041//"'));
  assert.equal(format(pretty), pretty);
  assert.deepEqual(shape(pretty), shape(code));
});

test("malformed source produces positioned diagnostics including EOF", () => {
  for (const [code, line, column] of [
    ["fn f() -> Int {\n  let x = ; }", 2, 11],
    ["fn f() -> Int {\n", 2, 1],
    ['test "bad\\q" {}', 1, 6],
    ["/* no close", 1, 1],
    ["fn f() -> Int { 2 = 3 }", 1, 17],
    ["fn f() -> Int { 1e+ }", 1, 17],
  ]) {
    assert.throws(() => parse(code, "bad.gen"), error => {
      const d = error.diagnostic;
      assert.equal(d.code, "E_PARSE");
      assert.equal(d.file, "bad.gen");
      assert.deepEqual([d.line, d.column], [line, column]);
      assert.ok(d.start <= d.end && d.end <= code.length);
      return true;
    });
  }
});
