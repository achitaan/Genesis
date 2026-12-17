import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { compile } from '../dist/compiler/index.js';
import { tmpdir } from 'node:os';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { builtins, runtimeSource } from '../dist/runtime/library.js';

// Load the actual emitted text. Missing helper bindings in standalone artifacts
// would be invisible when testing an imported factory directly.
async function load(browser) {
  const code = runtimeSource(browser) + 'export default $rt;';
  return (await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))).default;
}
const rt = await load(false);
const dom = await load(true);

test('the documented Genesis examples compile and their embedded tests pass', async () => {
  const markdown = readFileSync(new URL('../docs/library.md', import.meta.url), 'utf8');
  const examples = [...markdown.matchAll(/```genesis\n([\s\S]+?)\n```/g)];
  assert.ok(examples.length >= 3);
  for (const [i, [, source]] of examples.entries()) {
    const file = fileURLToPath(new URL('library' + i + '.gen', import.meta.url));
    const { code, diagnostics } = compile(file, { overrides: { [file]: source } });
    assert.deepEqual(diagnostics, []);
    const example = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
    for (const item of example.$tests) await item.run();
  }
});

test('emitted targets agree with checker ABI, arities and host boundaries', () => {
  for (const lib of [rt, dom]) {
    assert.deepEqual(Object.keys(lib).sort(), Object.keys(builtins).sort());
    for (const [name, signature] of Object.entries(builtins)) {
      assert.equal(lib[name].length, signature.params.length, name);
    }
  }
  assert.equal(builtins.constructor, undefined);
  assert.throws(() => dom.readFile('x'), /Node.js/);
  assert.throws(() => dom.dbExec(':memory:', 'SELECT 1', []), /Node.js/);
  assert.throws(() => rt.value('x'), /browser/);
  assert.deepEqual(builtins.dbQuery.effects, ['db']);
  assert.deepEqual(builtins.serve.effects, ['net']);
  assert.equal(builtins.fold.effects, undefined);
});

test('integer parsing is total via Option and rejects invalid numbers', () => {
  for (const n of [-42, 0, Number.MAX_SAFE_INTEGER]) {
    assert.deepEqual(rt.parseIntOpt(rt.str(n)), { tag: 'Some', value: n });
  }
  for (const s of ['12s', '0x10', '', ' ', '1.2', '9007199254740992']) {
    assert.deepEqual(rt.parseIntOpt(s), { tag: 'None' });
    assert.throws(() => rt.int(s));
  }
  assert.equal(rt.int(-2.9), -2);
  assert.equal(rt.int(' +07 '), 7);
  assert.equal(rt.float('-1.2e3'), -1200);
  assert.throws(() => rt.sqrt(-1));
  assert.throws(() => rt.pow(1e99, 100));
});

test('literal UTF-16 string operations include empty substrings and replacement metacharacters', () => {
  assert.equal(rt.replace('aaa', 'a', '$&'), '$&$&$&');
  assert.equal(rt.encodeUriComponent('a? b'), 'a%3F%20b');
  const text = '🌟ab';
  assert.equal(rt.len(text), 4);
  assert.equal(rt.slice(text, -2, 4), 'ab');
  assert.equal(rt.char(rt.ascii('A')), 'A');
  assert.throws(() => rt.ascii(''));
  assert.throws(() => rt.char(65536));
  assert.equal(rt.contains(text, ''), true);
  assert.equal(rt.join(rt.split(text, ''), ''), text);
});

test('collection operations preserve the original list and callback arguments', () => {
  const xs = Object.freeze([5, 12, -2]);
  assert.deepEqual(rt.reverse(xs), [-2, 12, 5]);
  assert.deepEqual(rt.sortInts(xs), [-2, 5, 12]);
  assert.deepEqual(rt.push(xs, 6), [5, 12, -2, 6]);
  assert.deepEqual(rt.get(xs, -1), { tag: 'None' });
  assert.deepEqual(rt.get(xs, 3), { tag: 'None' });
  assert.deepEqual(rt.get(xs, 1), { tag: 'Some', value: 12 });
  assert.deepEqual(rt.map(xs, (...args) => args.length), [1, 1, 1]);
  assert.equal(rt.fold(rt.filter(xs, x => x > 0), 0, (total, x) => total + x), 17);
  assert.deepEqual(rt.range(-2, 2), [-2, -1, 0, 1]);
  assert.deepEqual(rt.range(9, 3), []);
  assert.ok(rt.contains([{ x: [2] }], { x: [2] }));
  assert.throws(() => rt.range(0, 10000001), /exceeds/);
});

test('immutable dictionaries handle missing keys and prototype names', () => {
  for (const key of ['__proto__', 'constructor', 'toString', '', 'normal']) {
    const before = rt.dict();
    const after = rt.put(before, key, 17);
    const cleared = rt.removeKey(after, key);
    assert.deepEqual(rt.lookup(before, key), { tag: 'None' });
    assert.deepEqual(rt.keys(after), [key]);
    assert.deepEqual(rt.lookup(after, key), { tag: 'Some', value: 17 });
    assert.deepEqual(rt.lookup(cleared, key), { tag: 'None' });
    assert.equal(Object.getPrototypeOf(after), Object.prototype);
  }
  assert.deepEqual(rt.lookup(rt.put(rt.dict(), 'n', null), 'n'), { tag: 'Some', value: null });
});

test('structural assertions, JSON, and own-key field access', () => {
  rt.assertEq({ a: 1, b: [2] }, { b: [2], a: 1 });
  assert.throws(() => rt.assertEq([], {}), /Expected/);
  assert.throws(() => rt.assert(false), /Assertion/);
  const x = rt.tryJson('{"k":null}');
  assert.equal(x.tag, 'Ok');
  assert.equal(rt.field(x.value, 'k'), null);
  assert.equal(rt.tryJson('oops').tag, 'Err');
  assert.throws(() => rt.field(x.value, 'constructor'), /Missing/);
  assert.deepEqual(rt.keys(x.value), ['k']);
  assert.equal(rt.json(rt.parseJson('[42,true]')), '[42,true]');
});

test('property tests replay deterministically, with counterexample reporting', () => {
  function generate(seed) {
    const trace = [];
    rt.checkLists(seed, 30, xs => {
      trace.push(xs);
      rt.assertEq(rt.reverse(rt.reverse(xs)), xs);
      return true;
    });
    return trace;
  }
  assert.deepEqual(generate(191), generate(191));
  assert.notDeepEqual(generate(191), generate(192));
  assert.throws(() => rt.checkInts(23, 10, n => n >= 0), /seed=23, trial=3, input=-1/);
  assert.throws(() => rt.checkLists(7, 2, () => { throw new Error('bad'); }), /trial=1, input=\[\].*bad/);
  assert.throws(() => rt.checkInts(1, 0, () => true));
});

test('UTF-8 filesystem and SQLite bindings survive close and reopen', t => {
  const dir = mkdtempSync(join(tmpdir(), 'genesis-runtime-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const path = join(dir, 'data.txt');
  const db = join(dir, 'notes.db');
  assert.equal(rt.exists(path), false);
  rt.writeFile(path, '🌟');
  assert.equal(rt.readFile(path), '🌟');
  rt.dbExec(db, 'CREATE TABLE notes (body TEXT)', []);
  const text = "don't concatenate";
  assert.equal(rt.dbExec(db, 'INSERT INTO notes VALUES (?)', [text]), 1);
  rt.dbClose(db);
  assert.equal(rt.dbQuery(db, 'SELECT body FROM notes', [])[0].body, text);
  assert.throws(() => rt.dbExec(db, 'INSERT INTO notes VALUES (?)', [{}]), /SQL scalar/);
  rt.dbClose(db);
});

test('date parsing requires a date or explicit timezone and all() joins children on failure', async () => {
  const date = '2024-02-29T08:30:00.000Z';
  assert.equal(rt.isoDate(rt.parseDate(date)), date);
  assert.throws(() => rt.parseDate('2024-02-29T08:30:00'), /offset/);
  assert.throws(() => rt.sleep(-1));
  assert.deepEqual(await rt.all([rt.sleep(2).then(() => 1), Promise.resolve(2)]), [1, 2]);
  let ended = false;
  await assert.rejects(rt.all([Promise.reject(Error('first')), rt.sleep(2).then(() => { ended = true; })]), /first/);
  assert.ok(ended);
});

test('HTTP client passes method and body and rejects unsuccessful responses', async t => {
  const server = createServer(async (req, res) => {
    if (req.url === '/missing') res.statusCode = 404;
    const parts = [];
    for await (const chunk of req) parts.push(chunk);
    res.end(req.method + ' ' + Buffer.concat(parts).toString('utf8'));
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  const base = 'http://127.0.0.1:' + server.address().port;
  assert.equal(await rt.fetchText(base), 'GET ');
  assert.equal(await rt.request('POST', base, '{"n":42}'), 'POST {"n":42}');
  await assert.rejects(rt.fetchText(base + '/missing'), /HTTP 404/);
});
