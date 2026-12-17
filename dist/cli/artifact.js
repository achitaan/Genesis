import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fail } from './project.js';
const sha = (data) => createHash('sha256').update(data).digest('hex');
// Cache only explicitly requested compiled artifacts, never test outcomes.
// The directory must be private and trusted like the compiler itself.
export function rustArtifact(src, dest, flags, timeout, cache) {
    const rustc = process.env.RUSTC || 'rustc';
    const wasm = flags.includes('--target=wasm32-unknown-unknown');
    let dir, base;
    if (cache) {
        dir = resolve(cache);
        mkdirSync(dir, { recursive: true, mode: 0o700 });
        const stat = lstatSync(dir);
        if (!stat.isDirectory() || process.getuid && (stat.uid !== process.getuid() || (stat.mode & 0o022) !== 0))
            fail('E_CACHE', 'Use an owned cache directory without group or public write permissions');
        const v = spawnSync(rustc, ['-vV'], { encoding: 'utf8', timeout, killSignal: 'SIGKILL' });
        if (v.status !== 0)
            fail('E_TOOLCHAIN', 'Cannot read rustc version for cache');
        const key = sha(JSON.stringify([rustc, v.stdout, process.platform, process.arch, flags, sha(readFileSync(src))]));
        base = join(dir, key);
        if (existsSync(base) && existsSync(base + '.sha256') && [base, base + '.sha256'].every(p => lstatSync(p).isFile())) {
            const bytes = readFileSync(base);
            if (sha(bytes) === readFileSync(base + '.sha256', 'utf8')) {
                writeFileSync(dest, bytes, { flag: 'wx', mode: wasm ? 0o600 : 0o700 });
                return 'hit';
            }
        }
    }
    const r = spawnSync(rustc, [...flags, src, '-o', dest], { encoding: 'utf8', timeout, killSignal: 'SIGKILL' });
    if (r.error?.code === 'ENOENT')
        fail('E_TOOLCHAIN', 'Install rustc 1.88 or newer, or set RUSTC');
    if (r.status !== 0)
        fail(wasm ? 'E_WASM_BUILD' : 'E_NATIVE_BUILD', (r.error?.message || r.stderr || 'Rust compilation failed').slice(0, 4096) +
            (wasm ? '\nCheck that the wasm32-unknown-unknown standard library is installed.' : ''));
    if (dir && base) {
        const temp = mkdtempSync(join(dir, '.stage-'));
        try {
            const bytes = readFileSync(dest);
            writeFileSync(join(temp, 'data'), bytes);
            writeFileSync(join(temp, 'sum'), sha(bytes));
            renameSync(join(temp, 'data'), base);
            renameSync(join(temp, 'sum'), base + '.sha256');
        }
        finally {
            rmSync(temp, { recursive: true, force: true });
        }
        return 'miss';
    }
    return 'off';
}
