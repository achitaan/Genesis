import { test } from 'node:test'
import assert from 'node:assert/strict'
import { compile } from '../dist/compiler/index.js'
import { resolve } from 'node:path'
const entry = resolve('virtual.gen')
function check(src, other = {}) {
  return compile(entry, { overrides: { [entry]: src, ...other } })
}
async function load(src) {
  const a = check(src)
  assert.deepEqual(a.diagnostics, [])
  assert.equal(a.code, check(src).code)
  return import('data:text/javascript;base64,' + Buffer.from(a.code).toString('base64'))
}
test('recursive functions, checked integers, nested callbacks, empty lists and comprehensions', async () => {
  const m = await load(`
  fn fact(n: Int) -> Int { if n <= 1 { return 1; } n * fact(n-1) }
  fn twice<T>(x:T, f:Fn<T,T>) -> T { f(f(x)) }
  fn powers(n:Int) -> List<Int> {
    let xs = range(1,n);
    map(xs, |i: Int| twice(i, |j: Int| j * 2))
  }
  fn rot(n:Int) -> Int { n / 3 }
  fn even(n:Int) -> Bool { n % 2 == 0 }
  fn sum(n:Int) -> Int { fold(filter(powers(n), even), 0, |a:Int,b:Int| a+b) }
  `)
  assert.equal(m.fact(6), 720)
  assert.throws(() => m.fact(20), /E_INT_RANGE/)
  assert.deepEqual(m.powers(5), [4, 8, 12, 16])
  assert.equal(m.rot(-7), -2)
  assert.equal(m.sum(5), 40)
})
test('copy on update, checked bounds, dictionary keys, exhaustive variants', async () => {
  const m = await load(`
  enum Change { Keep, Set(Int) }
  fn change(xs:List<Int>, x:Change) -> List<Int> {
    var ys = xs;
    ys[0] = match x { Set(i) => i, Keep => xs[0] };
    ys
  }
  fn twice(n:Int) -> Int {
    var counts: Dict<Int> = dict();
    counts = put(counts,"__proto__",n);
    match lookup(counts,"__proto__") {Some(v) => v*2, None => 0}
  }
  fn first(xs:List<Str>) -> Option<Str> { get(xs, 0) }
  `)
  const xs = [1, 2]
  assert.deepEqual(m.change(xs, { tag: 'Set', value: 7 }), [7, 2])
  assert.deepEqual(xs, [1, 2])
  assert.throws(() => m.change([], { tag: 'Keep' }), /E_BOUNDS/)
  assert.equal(m.twice(6), 12)
  assert.deepEqual(m.first([]), { tag: 'None' })
})
test('postconditions on both returns, bounded generated checks and counterexamples', async () => {
  const m = await load(`
  fn clamp(n:Int) -> Int requires n >= -1 ensures result >= 0 {
    if n < 0 {return 0;} n
  }
  fn buggy(n:Int) -> Int ensures result != 0 { n }
  fn half(n:Int) -> Result<Int,Str> ensures result.is_ok => result.value >= 0 {
    if n<0 {return Err("negative");} Ok(n/2)
  }
  `)
  assert.throws(() => m.clamp(-3), /E_REQUIRES/)
  assert.equal(m.clamp(-1), 0)
  assert.equal(m.half(-1).tag, 'Err')
  assert.equal(m.half(3).value, 1)
  assert.equal(await m.$verify[0].run(), 6)
  await assert.rejects(m.$verify[1].run(), /E_ENSURES/)
})
test('await, ordered joining and test execution', async () => {
  const m = await load(`
    async fn once(n:Int)->Int effects(time){await sleep(1); n}
    async fn work()->List<Int> effects(time){await all([once(1),once(2)])}
    test "joined" { assertEq(await work(), [1,2]) }
  `)
  await m.$tests[0].run()
})
test('diagnostics discard executable output and identify the source', () => {
  for (const [code, src] of [
    ['E_PARSE', 'fn broken(: Int) {}'],
    ['E_MATCH', 'fn f(n:Option<Int>)->Int { match n { Some(i) => i } }'],
    ['E_FIELD', 'type X {v:Int} fn f(x:X)->Int{x.bad}'],
    ['E_TYPE', 'fn f()->Int{"hi"}'],
    ['E_TYPE', 'fn f()->List<Int>{push([1],"x")}'],
    ['E_TYPE', 'fn f()->Int{len(1)}'],
    ['E_IMMUTABLE', 'fn f()->Unit{let n=1; n=2;}'],
    ['E_EFFECT', 'fn f()->Unit{print(3)}'],
    ['E_EFFECT', 'fn f()->Int effects(io){1} fn g()->Int{f()}'],
    ['E_AWAIT', 'fn f()->Unit effects(time){sleep(10)}'],
    ['E_RETURN', 'fn f(n:Int)->Int{if n==3 {return 1;}}'],
    ['E_TYPE_NAME', 'fn f()->Bogus{3}'],
    ['E_ARITY', 'fn f()->Int{len()}'],
    ['E_LOOP', 'fn f()->Unit{break;}'],
    ['E_DUPLICATE', 'fn f()->Unit{} fn f()->Unit{}'],
    ['E_NAME', 'fn f()->Int{unknown}'],
    ['E_RANGE', 'fn f()->Int{9999999999999999999}'],
  ]) {
    const r = check(src)
    assert.equal(r.code, '', src)
    assert.ok(
      r.diagnostics.some((d) => d.code === code && d.file === entry && d.line > 0),
      JSON.stringify(r.diagnostics),
    )
  }
})
test('overrides and stale-cache safety, exact dependencies and cycle detection', () => {
  const helper = resolve('foo.gen')
  const s = 'import "./foo.gen" fn b()->Int{ a() }'
  const ok = check(s, { [helper]: 'fn a()->Int{4}' })
  assert.deepEqual(ok.symbols[1].deps, ['foo.a'])
  assert.equal(ok.symbols[0].refs.length, 1)
  assert.equal(check(s, { [helper]: 'fn a()->Str{"no"}' }).diagnostics[0].code, 'E_TYPE')
  assert.equal(check(s, { [helper]: 'import "./virtual.gen"' }).diagnostics[0].code, 'E_CYCLE')
  assert.equal(check(s, { [helper]: 'fn a()->Int{4}' }).code, ok.code)
})
test('compact expression types back agent inspection and preserve negation', async () => {
  const s = 'fn neg(n:Int)->Int{- -n} fn same()->Bool { neg(1)==1 }'
  assert.equal((await load(s)).same(), true)
  assert.equal(check(s).symbols[1].expressions.at(-1).type, 'Bool')
})
