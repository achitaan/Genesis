import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { compile } from '../dist/compiler/index.js';
import { runtimeSource } from '../dist/runtime/library.js';

const file = fileURLToPath(new URL('processing.gen', import.meta.url));
const check = (source, browser = false) => compile(file, { browser, overrides: { [file]: source } });
const load = code => import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
const { default: rt } = await load(runtimeSource(false) + 'export default $rt;');

test('processing primitives infer nested record, list, option and dictionary types on both targets', async () => {
  const source = `
    type Row { team: Str, score: Int }
    fn report(xs: List<Row>) -> List<Int> {
      let groups = groupBy(xs, |x: Row| x.team);
      let counts = countBy(xs, |x: Row| x.team);
      let teams = uniqueStrings(map(xs, |x: Row| x.team));
      let sorted = sortBy(teams, |t: Str| 0 - getOr(counts, t, 0));
      let totals = map(sorted, |t: Str| sum(map(getOr(groups, t, []), |x: Row| x.score)));
      assert(any(totals, |n: Int| n < 0));
      assert(every(totals, |n: Int| n < 10));
      assertEq(unwrapOr(find(totals, |n: Int| n > 0), 0), 7);
      assertEq(unwrapOr(None, 18), 18);
      flatMap(totals, |n: Int| [n, abs(n)])
    }
  `;
  for (const browser of [false, true]) {
    const { code, diagnostics } = check(source, browser);
    assert.deepEqual(diagnostics, []);
    const { report } = await load(code);
    const rows = [{ team: 'A', score: -1 }, { team: 'B', score: 5 }, { team: 'B', score: 2 }];
    assert.deepEqual(report(rows), [7, 7, -1, 1]);
  }
});

test('typed processing operations reject invalid arguments before emission', () => {
  for (const bad of [
    'sortBy([1], |n: Int| n == 0)', 'sortBy([1], |n: Int| 1.5)',
    'groupBy([1], |n: Int| n)', 'countBy([1], |n: Int| n > 1)',
    'sum([1.5])', 'uniqueStrings([1])', 'any([1], |n: Int| n)',
    'every([1], |n: Str| true)', 'find([1], |n: Int| str(n))',
    'flatMap([1], |n: Int| n)', 'getOr(put(dict(), "k", 1), "k", false)',
    'unwrapOr(Some(1), "missing")',
  ]) {
    const { code, diagnostics } = check('fn reject() -> Unit { ' + bad + '; }');
    assert.ok(diagnostics.some(d => d.code === 'E_TYPE'), bad);
    assert.equal(code, '');
  }
});

test('new builtin names still permit user function and local shadowing', async () => {
  const { code, diagnostics } = check(`
    fn sortBy(a: Str, b: Bool) -> Str { if b { a } else { "" } }
    fn sum(a: Str) -> Str { sortBy(a, true) }
    fn demo() -> Str { let any = "A"; sum(any) }
  `);
  assert.deepEqual(diagnostics, []);
  assert.equal((await load(code)).demo(), 'A');
});

test('stable sorting uses one key call per element, in input order', () => {
  const input = Object.freeze(['z', 'a', 'bb', 'd']);
  const seen = [];
  const sorted = rt.sortBy(input, (...args) => {
    assert.equal(args.length, 1);
    seen.push(args[0]);
    return args[0].length;
  });
  assert.deepEqual(seen, input);
  assert.deepEqual(sorted, ['z', 'a', 'd', 'bb']);
  assert.deepEqual(rt.sortBy(['2', '11', 'a', 'A'], s => s), ['11', '2', 'A', 'a']);
  assert.deepEqual(rt.sortBy([10, -7, 2], n => n), [-7, 2, 10]);
  assert.throws(() => rt.sortBy(['1', 2], x => x), /share a type/);
  for (const bad of [true, 2.5, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => rt.sortBy([bad], x => x), /keys/);
  }
});

test('grouping and counting preserve own properties even on prototype-like keys', () => {
  const keys = ['__proto__', 'constructor', '', 'toString', '__proto__', '1'];
  const groups = rt.groupBy(keys, key => key);
  const counts = rt.countBy(keys, key => key);
  for (const key of keys) {
    assert.deepEqual(groups[key], keys.filter(k => k === key));
    assert.equal(rt.getOr(counts, key, 0), groups[key].length);
  }
  assert.deepEqual(rt.uniqueStrings(keys), ['__proto__', 'constructor', '', 'toString', '1']);
  assert.equal(Object.getPrototypeOf(groups), Object.prototype);
  assert.equal(rt.getOr({}, 'constructor', 3), 3);
  for (const value of [null, undefined, 0, false, '']) {
    assert.equal(rt.getOr({a: value}, 'a', 17), value);
    assert.equal(rt.unwrapOr(rt.find([value], () => true), 17), value);
  }
  assert.throws(() => rt.countBy([0], n => n), /string key/);
  assert.throws(() => rt.unwrapOr({tag: 'Some'}, 0), /Some/);
  assert.throws(() => rt.unwrapOr({tag: 'Ok', value: 2}, 0), /Some/);
});

test('short-circuit predicates skip unnecessary calls, including empty inputs', () => {
  const stop = () => { throw Error('extra callback'); };
  assert.equal(rt.any([], stop), false);
  assert.equal(rt.every([], stop), true);
  assert.equal(rt.unwrapOr(rt.find([], stop), 3), 3);
  assert.equal(rt.any([0, 1, 2], n => n === 2 ? stop() : n === 1), true);
  assert.equal(rt.every([0, 1, 2], n => n === 2 ? stop() : n === 0), false);
  assert.deepEqual(rt.find([0, 1, 2], n => n === 2 ? stop() : n === 1), { tag: 'Some', value: 1 });
  assert.throws(() => rt.any([1], n => n), /boolean/);
});

test('flatMap preserves nesting and handles long outputs, sum checks intermediate overflow', () => {
  assert.deepEqual(rt.flatMap([1, 2], x => [[x], [x]]), [[1], [1], [2], [2]]);
  const out = rt.flatMap([200000], n => rt.range(0, n));
  assert.equal(out.length, 200000);
  assert.equal(rt.sum(out), 19999900000);
  assert.equal(rt.sum([]), 0);
  assert.throws(() => rt.sum([Number.MAX_SAFE_INTEGER, 1, -1]), /E_INT_RANGE/);
  assert.throws(() => rt.sum([1.5]), /integers/);
  assert.throws(() => rt.sum(['1']), /integers/);
  assert.throws(() => rt.flatMap([1], n => n), /list/);
});
