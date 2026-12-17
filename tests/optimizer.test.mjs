import { test } from 'node:test'
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { parse } from '../dist/compiler/parser.js'
import { optimizedAssignments } from '../dist/compiler/optimizer.js'
import { compile } from '../dist/compiler/index.js'

const entry = resolve('optimizer.gen')

function decisions(body, shadows = []) {
  const text = 'fn f()->Unit { ' + body + ' }'
  const decl = parse(text, entry)[0]
  return Array.from(optimizedAssignments(decl.body, shadows), s => text.slice(s.start, s.end).replace(/;$/, ''))
}

async function program(source, optimize, browser = false) {
  const build = compile(entry, { overrides: { [entry]: source }, optimize, browser })
  assert.deepEqual(build.diagnostics, [])
  const exports = await import('data:text/javascript;base64,' + Buffer.from(build.code).toString('base64'))
  return { exports, code: build.code }
}

test('ownership analysis handles reads, nested scopes and the final return', () => {
  assert.deepEqual(decisions(`
    var xs = [1];
    while len(xs) < 5 {
      if xs.length > 0 { xs[0] = xs[0]+1; }
      xs = push(xs, get(xs,0).value);
    }
    return xs;
  `), ['xs[0] = xs[0]+1', 'xs = push(xs, get(xs,0).value)'])
  assert.deepEqual(decisions(`
    var d: Dict<Int> = dict();
    for k in keys(d) { d = put(d,k,getOr(d,k,0)+1); }
    d = put(d,"q",lookup(d,"b").value);
    let snapshot = d;
    d = put(d,"q",2);
  `), ['d = put(d,k,getOr(d,k,0)+1)', 'd = put(d,"q",lookup(d,"b").value)'])
  assert.deepEqual(decisions(`
    var xs = [1];
    if true {
      let xs = [7];
      consume(xs);
    }
    for xs in [0] { consume(xs); }
    xs = push(xs, 8);
  `), ['xs = push(xs, 8)'])
})

test('ownership analysis rejects snapshots, unknown origins, capturing callbacks and indirect escapes', () => {
  for (const use of [
    'let alias = xs;', 'let out = Pair { left: xs };', 'let maybe = Some(xs);',
    'let out = [xs];', 'let out = view(xs);', 'let g = |i:Int| xs[i];',
    'let g = |i:Int| len(xs);', 'xs = other;', 'if enabled { keep(xs); }',
    'let nested = match item { Some(x) => xs, None => [] };',
    'let old = getOr(d,"key",xs);',
  ]) {
    assert.deepEqual(decisions('var xs = [3]; ' + use + ' xs = push(xs,4);'), [], use)
  }
  for (const origin of ['argument', 'make()', 'field(obj,"data")', 'lookup(d,"a").value']) {
    assert.deepEqual(decisions('var xs = ' + origin + '; xs[0] = 5;'), [])
  }
  assert.deepEqual(decisions('var xs: List<Any> = []; xs = push(xs, xs);'), [])
  assert.deepEqual(decisions('var xs: List<Any> = [1]; xs[0] = xs;'), [])
  assert.deepEqual(decisions('var d: Dict<Any> = dict(); d = put(d,"old",d);'), [])
})

test('back edges invalidate writes across nested loops but allow fresh locals per iteration', () => {
  assert.deepEqual(decisions(`
    var xs = [0];
    xs[0] = 7;
    for i in range(0,10) {
      xs[0] = i;
      while cond { if cond { save(xs); } }
    }
    xs[0] = 99;
  `), ['xs[0] = 7'])
  assert.deepEqual(decisions('var xs = [1]; for x in xs { xs[0] = 7; }'), [])
  assert.deepEqual(decisions(`
    for x in range(0,10) {
      var xs: List<Int> = [];
      for y in range(0,x) { xs = push(xs,y); }
      save(xs);
    }
  `), ['xs = push(xs,y)'])
})

test('shadowed names never authorize an owned write', () => {
  for (const name of ['push','len','range']) {
    assert.deepEqual(decisions('var xs = range(0,3); xs = push(xs,len(xs));', [name]), [])
  }
  for (const name of ['dict','put','lookup','getOr']) {
    assert.deepEqual(decisions('var d: Dict<Int> = dict(); let v = lookup(d,"v"); d = put(d,"k",getOr(d,"k",1));', [name]), [])
  }
  assert.deepEqual(decisions('var xs = [1]; let push = other; xs = push(xs,1);'), [])
  assert.deepEqual(decisions('var xs = [1]; for len in fns { let y = len(xs); xs[0] = 2; }'), [])
})

test('generated fast paths match reference semantics on both targets including unusual keys and bounds', async () => {
  const src = `
    fn batch(n:Int)->List<Int> {
      var xs = [0];
      for i in range(0,n) {
        xs[0] = xs[0] + i;
        xs = push(xs,xs[0]+len(xs));
      }
      xs
    }
    fn histogram(words:List<Str>)->Dict<Int> {
      var d: Dict<Int> = dict();
      for w in words {
        let count = match lookup(d,w) { Some(c) => c, None => 0 };
        d = put(d,w,count+1);
      }
      d
    }
    fn bounds(i:Int)->List<Int> { var xs = range(0,2); xs[i] = 8; xs }
    fn order(i:Int)->List<Int> { var xs = [1]; xs[i] = i/0; xs }
  `
  for (const browser of [false,true]) {
    const fast = await program(src, true, browser)
    const slow = await program(src, false, browser)
    for (const name of ['batch','histogram','bounds']) {
      assert.notEqual(String(fast.exports[name]), String(slow.exports[name]), name)
    }
    for (let n=0; n<75; n++) assert.deepEqual(fast.exports.batch(n), slow.exports.batch(n))
    const words = ['__proto__','constructor','toString','','0','__proto__','8','2']
    const result = fast.exports.histogram(words)
    assert.deepEqual(result, slow.exports.histogram(words))
    assert.equal(Object.getPrototypeOf(result), Object.prototype)
    assert.equal(result.__proto__, 2)
    assert.deepEqual(fast.exports.bounds(1), [0,8])
    for (const i of [-1,2,3]) {
      assert.throws(() => fast.exports.bounds(i), /E_BOUNDS/)
      assert.throws(() => fast.exports.order(i), /E_INT_RANGE/)
    }
  }
})

test('generated updates preserve historical snapshots and live iterators', async () => {
  const src = `
    fn versions()->List<List<Int>> {
      var out:List<List<Int>> = [];
      var xs = [0];
      for i in range(0,5) {
        xs[0] = i;
        out = push(out,xs);
      }
      out
    }
    fn events()->List<Int> {
      var xs = [1,2,3];
      var out:List<Int> = [];
      for x in xs { xs[1] = 7; out = push(out,x); }
      out
    }
    fn previous()->Dict<Int> {
      var d:Dict<Int> = dict();
      d = put(d,"k",1);
      let old = d;
      d = put(d,"k",2);
      old
    }
    fn external(arg:List<Int>)->List<Int> {
      var a = arg;
      a[0] = 9;
      a
    }
    fn nested()->List<Any> {
      var xs:List<Any> = [1];
      xs = push(xs,xs);
      xs
    }
  `
  const { exports: run } = await program(src, true)
  assert.deepEqual(run.versions(), [[0],[1],[2],[3],[4]])
  assert.deepEqual(run.events(), [1,2,3])
  assert.deepEqual(run.previous(), { k: 1 })
  const arg = Object.freeze([1])
  assert.deepEqual(run.external(arg), [9])
  assert.deepEqual(run.nested(), [1,[1]])
})

test('a function, parameter or local named like a builtin retains its own behavior', async () => {
  const { exports: run } = await program(`
    fn push(xs:List<Int>, n:Int)->List<Int> { [n*2] }
    fn global()->List<Int> { var xs = [1]; xs = push(xs,5); xs }
    fn parameter(len:Fn<List<Int>,List<Int>>)->List<Int> {
      var xs = [1];
      let prev = len(xs);
      xs[0] = 42;
      prev
    }
    fn local()->List<Int> {
      let range = |x:Int,y:Int| [x,y];
      var xs = range(8,6);
      xs[0] = 9;
      xs
    }
  `, true)
  assert.deepEqual(run.global(), [10])
  assert.deepEqual(run.parameter(x => x), [1])
  assert.deepEqual(run.local(), [9,6])
})

test('500 generated programs agree with copy-based updates across 5,000 invocations', async () => {
  let seed = 525600
  const random = n => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) % n
  const choices = [
    'xs = push(xs,i);', 'xs[0] = i;', 'xs = push(xs,xs[0]);', 'xs[0] = len(xs);',
    'if i % 2 == 0 { xs[0] = i; }',
    'if i > 0 { var xs = [7]; xs[0] = i; versions = push(versions,xs); }',
    'if i > 1 { xs = input; }', 'if i % 2 == 0 { versions = push(versions,xs); }',
    'versions = push(versions,xs);',
    'for j in [2,3] { if i == j { versions = push(versions,xs); } }',
    'let a@ = xs; versions = push(versions,a@);',
    'if i > 2 { continue; }', 'if i > 1 { break; }',
  ]
  function generate(id) {
    const body = Array.from({ length: 6 }, (_, j) =>
      choices[random(choices.length)].replaceAll('@', String(j))).join('\n')
    return `fn f${id}(input:List<Int>,n:Int)->List<List<Int>> {
      var xs = [5];
      var versions:List<List<Int>> = [];
      xs = push(xs,3);
      for i in range(0,n) { ${body} }
      xs[0] = 12;
      versions = push(versions,xs);
      versions
    }`
  }
  for (let batch=0; batch<5; batch++) {
    const programs = Array.from({ length: 100 }, (_, id) => generate(id))
    const source = programs.join('\n')
    const fast = (await program(source, true)).exports
    const slow = (await program(source, false)).exports
    const input = Object.freeze([9])
    for (const [id, src] of programs.entries()) {
      const name = 'f' + id
      for (let n=0; n<10; n++) {
        assert.deepEqual(fast[name](input, n), slow[name](input, n), 'n=' + n + '\n' + src)
      }
    }
  }
})
