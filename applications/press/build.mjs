// Bundle the static shell and the compiler's browser output into one offline page.
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const here = import.meta.dirname;
const target = process.argv[2] ?? join(here, 'studio.html');
const temp = mkdtempSync(join(tmpdir(), 'genesis-studio-'));
try {
  const module = join(temp, 'print.mjs');
  execFileSync(process.execPath, [join(here, '../../dist/cli/main.js'), 'build',
    join(here, 'main.gen'), '--browser', '-o', module]);
  const runtime = readFileSync(module).toString('base64');
  const template = readFileSync(join(here, 'index.html'), 'utf8');
  const entry = 'import { main } from "./print.mjs"; main();';
  if (!template.includes(entry)) throw new Error('Missing Contour Press module entry');
  writeFileSync(target, template.replace('./print.mjs', 'data:text/javascript;base64,' + runtime));
} finally {
  rmSync(temp, { recursive: true, force: true });
}
