import { build } from 'esbuild';
import { readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';

const root = fileURLToPath(new URL('.', import.meta.url));
const result = await build({
  absWorkingDir: root,
  entryPoints: ['worker.mjs'],
  bundle: true, write: false, format: 'iife', platform: 'browser',
  target: 'es2023',
  // runtimeSource() serializes a nested function. Leave it self-contained.
  minify: false, legalComments: 'inline',
  alias: Object.fromEntries(['crypto', 'fs', 'path'].map(m => ['node:' + m, './shim.mjs'])),
});
const worker = result.outputFiles[0].text;
const license = await readFile(join(root, 'node_modules/@noble/hashes/LICENSE'), 'utf8');
const html = await readFile(join(root, 'index.html'), 'utf8');
const marker = '/*GENESIS_WORKER_BUNDLE*/';
if (html.split(marker).length !== 2) throw Error('Expected exactly one worker marker');
const source = JSON.stringify('/*! @noble/hashes\n' + license + '\n*/\n' + worker)
  .replaceAll('<', '\\u003c')
  .replaceAll('\u2028', '\\u2028')
  .replaceAll('\u2029', '\\u2029');
const output = html.replace(marker, () => 'const workerSource = ' + source + ';');
await writeFile(join(root, 'Genesis.html'), output);
console.log('Wrote playground/Genesis.html (' + Buffer.byteLength(output) + ' bytes)');
