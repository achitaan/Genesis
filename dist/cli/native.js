import { spawnSync } from 'node:child_process';
import { basename, dirname, resolve } from 'node:path';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { rustArtifact } from './artifact.js';
import { nativeSource } from '../compiler/native.js';
import { fail } from './project.js';
// Stage beside the destination so even a compiler failure or interruption
// cannot replace the last good executable with partial output.
export function nativeCommand(build, command, output, entry, args, capture, timeout, emit, cacheDir) {
    const code = nativeSource(build, command === 'test' ? 'test' : 'program');
    const bin = resolve(output ?? basename(entry, '.gen') + (emit ? '.rs' : '.bin'));
    const target = command === 'build';
    if (target) {
        if (emit && !bin.endsWith('.rs'))
            fail('E_OUTPUT', 'Choose an output ending in .rs');
        if (!emit && /[.](gen|json|ts|js|mjs|rs|md|html)$/.test(bin))
            fail('E_OUTPUT', 'Choose a native binary output path');
        if (existsSync(bin)) {
            const st = lstatSync(bin);
            if (!st.isFile() || st.nlink > 1)
                fail('E_OUTPUT', 'Refusing to replace a non-file or alias');
        }
        mkdirSync(dirname(bin), { recursive: true });
    }
    const dir = mkdtempSync(resolve(target ? dirname(bin) : tmpdir(), '.genesis-build-'));
    try {
        const src = resolve(dir, 'genesis_main.rs');
        const exe = resolve(dir, 'program');
        writeFileSync(src, code);
        if (emit) {
            renameSync(src, bin);
            return { output: bin, bytes: statSync(bin).size, target: 'rust-source' };
        }
        const cache = rustArtifact(src, exe, ['--edition=2021', '-O', '-Awarnings'], timeout, cacheDir);
        if (target) {
            renameSync(exe, bin);
            return { output: bin, bytes: statSync(bin).size, target: 'native', cache };
        }
        const run = spawnSync(exe, args, { stdio: capture ? ['inherit', 'pipe', 'pipe'] : 'inherit', encoding: 'utf8',
            timeout: command === 'test' || capture ? timeout : undefined, killSignal: 'SIGKILL', maxBuffer: 8 * 1024 * 1024 });
        const diagnostics = run.status === 0 ? [] : [{ code: 'E_NATIVE_RUN', message: run.error?.message || run.stderr || 'Native program failed' }];
        const tests = build.decls.filter(d => d.kind === 'test');
        return { status: run.status, target: 'native', cache, stdout: run.stdout, stderr: run.stderr, diagnostics,
            ...(command === 'test' && run.status === 0 ? { passed: tests.length, failed: 0 } : {}) };
    }
    finally {
        rmSync(dir, { recursive: true, force: true });
    }
}
