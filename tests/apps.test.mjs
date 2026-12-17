// End-to-end application checks. Each compilation uses the public CLI.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { execFileSync, spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const root = join(import.meta.dirname, '..');
const cli = join(root, 'dist/cli/main.js');
const entry = (name) => join(root, 'applications', name, 'main.gen');
const invoke = (...params) => execFileSync(process.execPath, [cli, ...params], {
  encoding: 'utf8', timeout: 15_000, stdio: ['ignore', 'pipe', 'pipe']
}).trim();
const run = (app, ...args) => invoke('run', entry(app), '--', ...args);

function scratch(t) {
  const dir = mkdtempSync(join(tmpdir(), 'genesis-apps-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function build(t, app, flags = []) {
  const module = join(scratch(t), app + '.mjs');
  invoke('build', entry(app), ...flags, '-o', module);
  return module;
}

test('each application passes its embedded Genesis checks', () => {
  for (const app of ['tasks', 'ledger', 'pipeline', 'graph', 'minilang', 'api', 'press']) {
    const { passed, failed } = JSON.parse(invoke('test', entry(app), '--json'));
    assert.equal(failed, 0, app);
    assert.ok(passed > 0, app);
  }
});

test('tasks • persists changes, reopens tasks and preserves malformed files', (t) => {
  const file = join(scratch(t), 'agenda.txt');
  const task = (...args) => run('tasks', file, ...args);
  assert.equal(task('add', 'check build'), '1. [ ] check build');
  task('add', 'send notes');
  assert.equal(task('done', '1'), '1. [x] check build\n2. [ ] send notes');
  task('reopen', '1');
  assert.equal(task('list'), '1. [ ] check build\n2. [ ] send notes');
  assert.equal(task('done', '0'), 'Unknown task.');
  writeFileSync(file, 'existing unrelated notes');
  assert.match(task('add', 'more'), /Refusing/);
  assert.equal(readFileSync(file, 'utf8'), 'existing unrelated notes');
});

test('ledger • a transfer is atomic, balanced and currency safe', async (t) => {
  const ledger = await import(pathToFileURL(build(t, 'ledger')).href);
  const a = { id: 'A', currency: 'CAD', cents: 450 };
  const b = { id: 'B', currency: 'CAD', cents: 20 };
  const state = JSON.parse(ledger.report(ledger.transfer(a, b, 390)));
  assert.equal(state.from.cents, 60);
  assert.equal(state.to.cents, 410);
  assert.equal(a.cents, 450);
  assert.equal(ledger.report(ledger.transfer(a, { ...b, currency: 'USD' }, 50)), 'Rejected: currency mismatch');
  assert.equal(ledger.report(ledger.transfer(a, b, 0)), 'Rejected: invalid amount');
  assert.throws(() => ledger.post(a, b, 999));
  assert.equal(run('ledger', '450', '20', '451'), 'Rejected: insufficient funds');
  assert.equal(run('ledger', '10.50', '20', '5'), 'Rejected: expected integer cents');
});

test('pipeline • reports bad line numbers and merges duplicate accounts in first-seen order', (t) => {
  const file = join(scratch(t), 'sales.csv');
  writeFileSync(file, 'west, 6,3\r\neast,1,20\r\nwest,1,2\r\n\nbad\r\nwest,-2,1\nx,1.0,10\na,,9\n');
  assert.deepEqual(JSON.parse(run('pipeline', file)), {
    rows: [{ account: 'west', units: 7, cents: 20 }, { account: 'east', units: 1, cents: 20 }],
    rejectedLines: [5, 6, 7, 8],
  });
});

test('graph • handles diamonds, duplicate targets, missing dependencies and cycles', async (t) => {
  const { describe } = await import(pathToFileURL(build(t, 'graph')).href);
  assert.equal(describe('app = db ui\nui = core\ndb = core\ncore ='), 'core -> ui -> db -> app');
  assert.equal(describe('a = b'), 'Error: a needs missing target b');
  assert.equal(describe('a =\na ='), 'Error: duplicate target: a');
  assert.equal(describe('a = b\nb = a'), 'Error: cycle blocks a, b');
  assert.equal(describe(''), '');
});

test('minilang • lexical scopes, nested arithmetic and malformed input', async (t) => {
  const { interpret } = await import(pathToFileURL(build(t, 'minilang')).href);
  assert.equal(interpret('(let n 3 (+ (let n 10 (+ n 1)) n))'), '14');
  assert.equal(interpret('(* -2 (/ 11 2))'), '-10');
  assert.equal(interpret('(let a 10 (- 2 b))'), 'Error: unknown symbol b at token 8');
  assert.match(interpret('(+ 5 4'), /expected closing parenthesis/);
  assert.match(interpret('(/ 9 0)'), /division by zero/);
  assert.equal(interpret('1 2'), 'Error: trailing input');
});

async function freePort() {
  const socket = createServer();
  socket.listen(0, '127.0.0.1');
  await once(socket, 'listening');
  const port = socket.address().port;
  const closed = once(socket, 'close');
  socket.close();
  await closed;
  return port;
}

test('api • JSON HTTP responses and durable SQLite storage across restarts', { timeout: 30_000 }, async (t) => {
  const module = build(t, 'api');
  const db = join(scratch(t), 'notes.db');
  for (const phase of ['create', 'delete']) {
    const port = await freePort();
    const service = spawn(process.execPath, [module, String(port), db], { stdio: ['ignore', 'ignore', 'pipe'] });
    let errors = '';
    service.stderr.on('data', msg => { errors += msg; });
    const request = async (method = 'GET', path = '/notes', body) => {
      const response = await fetch('http://127.0.0.1:' + port + path,
        { method, body, signal: AbortSignal.timeout(2000) });
      return [response.status, await response.json()];
    };
    try {
      let response;
      for (let tries = 0; tries < 100 && service.exitCode === null; tries++) {
        try { response = await request(); break; }
        catch (error) { if (error.cause?.code !== 'ECONNREFUSED') throw error; }
        await delay(50);
      }
      assert.ok(response, 'Server did not start. ' + errors);
      const note = "A user's first note";
      if (phase === 'create') {
        assert.deepEqual(response, [200, []]);
        assert.equal((await request('POST', '/notes', '  '))[0], 422);
        assert.deepEqual(await request('POST', '/notes', note), [201, note]);
        assert.equal((await request('GET', '/else'))[0], 404);
      } else {
        assert.deepEqual(response, [200, [{ id: 1, text: note }]]);
        assert.deepEqual(await request('DELETE', '/notes/1'), [200, 'deleted']);
        assert.equal((await request('DELETE', '/notes/1'))[0], 404);
        assert.deepEqual(await request(), [200, []]);
      }
    } finally {
      if (service.exitCode === null && service.signalCode === null) {
        const stopped = once(service, 'exit');
        service.kill();
        await stopped;
      }
    }
  }
});

test('press • browser build exports a pure renderer with input contracts', async (t) => {
  const press = await import(pathToFileURL(build(t, 'press', ['--browser'])).href);
  const scene = { title: 'Sun & <Sky>', palette: 'Alpine', height: 30, sun: 200, spacing: 12 };
  const svg = press.poster(scene);
  assert.match(svg, /^<svg /);
  assert.match(svg, /Sun &amp; &lt;Sky&gt;/);
  assert.match(svg, /ALPINE/);
  assert.equal(press.poster(scene), svg);
  assert.throws(() => press.poster({ ...scene, spacing: 0 }));
});

test('press • browser controls refresh the print and downloadable SVG on desktop and mobile', {timeout: 40_000}, async (t) => {
  const require = createRequire(import.meta.url);
  try { require.resolve('playwright'); }
  catch { t.skip('Install Playwright and Chromium for the browser test.'); return; }
  const { chromium } = require('playwright');
  const executablePath = process.env.CHROMIUM_PATH ||
    ['/usr/bin/chromium', chromium.executablePath()].find(path => existsSync(path));
  if (!executablePath) { t.skip('Set CHROMIUM_PATH for the browser test.'); return; }
  const outfile = join(scratch(t), 'press.html');
  execFileSync(process.execPath, [join(root, 'applications/press/build.mjs'), outfile], { timeout: 15000 });
  const browser = await chromium.launch({ executablePath, headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.setContent(readFileSync(outfile, 'utf8'));
    await page.waitForFunction(() => document.getElementById('preview').naturalWidth === 720, null, { timeout: 5000 });
    const link = () => page.locator('#save').getAttribute('href');
    const first = await link();
    await page.click('#Alpine');
    await page.fill('#title', 'Meadow & Sky');
    assert.equal(await page.getAttribute('#Alpine', 'aria-pressed'), 'true');
    assert.match(decodeURIComponent(await link()), /Meadow &amp; Sky/);
    assert.equal(await link(), await page.getAttribute('#preview', 'src'));
    const alpine = await link();
    const downloading = page.waitForEvent('download', { timeout: 5000 });
    await page.click('#save');
    const exported = await downloading;
    assert.equal(exported.suggestedFilename(), 'contour.svg');
    assert.equal(readFileSync(await exported.path(), 'utf8'), decodeURIComponent(alpine.slice(alpine.indexOf(',') + 1)));
    await page.click('#shuffle');
    assert.notEqual(await link(), alpine);
    await page.click('#reset');
    assert.equal(await link(), first);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.click('#Indigo');
    assert.match(decodeURIComponent(await link()), /INDIGO/);
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
});
