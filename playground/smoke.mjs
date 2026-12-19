import { chromium } from 'playwright-core';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';

// Use the worker from the distributed file, with its actual content security
// policy and the browser offline, independent of the example selected in the UI.
const file = new URL('./Genesis.html', import.meta.url);
const html = await readFile(file, 'utf8');
const assignment = 'const workerSource = ';
const start = html.indexOf(assignment);
assert.ok(start !== -1, 'Rebuild Genesis.html first');
const bundle = JSON.parse(html.slice(start + assignment.length).split('";\n')[0] + '"');
const browser = await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium'});
try {
  const page = await browser.newPage({offline:true});
  const requests = [];
  page.on('request', request => {
    if (request.url().startsWith('http')) requests.push(request.url());
  });
  await page.setContent(html);
  const run = source => page.evaluate(([text, source]) => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(new Blob([text], {type:'text/javascript'}));
    const worker = new Worker(url);
    const cleanup = () => {
      clearTimeout(timer);
      worker.terminate();
      URL.revokeObjectURL(url);
    };
    const timer = setTimeout(() => { cleanup(); reject(Error('Timed out')); }, 4000);
    worker.onmessage = event => { cleanup(); resolve(event.data); };
    worker.onerror = event => { cleanup(); reject(Error(event.message)); };
    worker.postMessage({source});
  }), [bundle,source]);
  const definition = 'fn double(value: Int) -> Int requires value>=0 && value<=1000 { value * 2 }';
  const success = await run(definition + '\nfn main() -> Unit effects(io) { let args = double(21); print(args); print("</script>"); }\ntest "ok" { assertEq(double(3), 6) }');
  assert.equal(success.ok, true, JSON.stringify(success.diagnostics));
  assert.equal(success.output, '42\n</script>\n');
  assert.equal(success.symbols[0].hash, createHash('sha256').update(definition).digest('hex'));
  assert.equal(success.tests[0].ok, true);
  const cases = [
    ['fn bad() -> Int { "x" }', 'E_TYPE'],
    ['test "bad" { assertEq(2, 3) }', 'E_UNPROVED'],
    ['import "./elsewhere.gen"', 'E_LOAD'],
    ['fn main() -> Unit effects(io) { print(readFile("missing")) }', 'E_PROOF_FRAGMENT'],
    ['fn main() -> Unit effects(io) { print(repeat("x", 99999)) }', 'E_PROOF_FRAGMENT'],
    ['test "no host" { let response = await fetchText("https://example.org") }', 'E_PROOF_FRAGMENT'],
  ];
  for (const [source, code] of cases) {
    const result = await run(source);
    assert.equal(result.ok,false);
    assert.equal(result.diagnostics[0]?.code,code,JSON.stringify(result.diagnostics));
    assert.ok(result.output.length <= 65536);
  }
  assert.deepEqual(requests, []);
  console.log('Passed offline Chromium worker checks (' + (1+cases.length) + ' programs).');
} finally {
  await browser.close();
}
