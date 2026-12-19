import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { contracts, leanModule } from '../compiler/proof.js';
import { fail } from './project.js';
export function preserveContracts(before, after) {
    const shape = (d) => JSON.stringify([d.params, d.ret, d.requires, d.ensures], (k, v) => ['file', 'start', 'end', 'line', 'column'].includes(k) ? undefined : v);
    const current = contracts(after);
    // A fixed textual postcondition is still mutable if a callee can change
    // underneath it (including a declaration that shadows a builtin).
    const visited = new Set();
    function protect(tree) {
        if (!tree || typeof tree !== 'object')
            return;
        const node = tree;
        if (node.kind === 'call' && node.callee?.kind === 'id') {
            const name = node.callee.name;
            if (!visited.has(name)) {
                visited.add(name);
                const find = (build) => build.decls.find(d => d.kind === 'fn' && d.name === name);
                const a = find(before), b = find(after);
                if (a?.file !== b?.file || a && b && before.sources[a.file].slice(a.start, a.end) !== after.sources[b.file].slice(b.start, b.end))
                    fail('E_PROOF_CHANGE', 'Proof-gated edits must preserve contract dependency ' + name);
                protect(a);
            }
        }
        Object.values(tree).forEach(protect);
    }
    for (const d of contracts(before)) {
        protect([d.requires, d.ensures]);
        const next = current.find(n => n.name === d.name && n.file === d.file);
        if (!next || shape(next) !== shape(d))
            fail('E_PROOF_CHANGE', 'Proof-gated edits must preserve the contract of ' + d.name);
    }
}
export function prove(build, base, timeout, out) {
    const { source, proofs } = leanModule(build, base);
    const temp = mkdtempSync(join(tmpdir(), 'genesis-lean-'));
    try {
        const file = join(temp, 'Genesis.lean');
        writeFileSync(file, source);
        const proc = spawnSync(process.env.LEAN || 'lean', [file], { encoding: 'utf8', timeout, maxBuffer: 2 ** 20 });
        if (proc.error)
            fail('E_LEAN', proc.error.message + ' (install Lean 4.19 or set LEAN)');
        const log = (proc.stdout + proc.stderr).replaceAll(file, 'Genesis.lean');
        const expected = proofs.flatMap(p => ['valid_' + p.name, ...p.feasibility ? ['feasible_' + p.name] : []]);
        if (proc.status !== 0 || log.includes('sorryAx') || expected.some(n => !log.includes("'" + n + "' ")))
            fail('E_UNPROVED', 'Lean did not certify the module.\n' + log.slice(0, 4000));
        if (out) {
            if (!out.endsWith('.lean'))
                fail('E_OUTPUT', 'Choose a new .lean path');
            mkdirSync(dirname(resolve(out)), { recursive: true });
            writeFileSync(out, source, { flag: 'wx' });
        }
        return { proofs, checker: 'Lean', output: out, axioms: log.split('\n').filter(s => s.includes('axioms')) };
    }
    finally {
        rmSync(temp, { recursive: true, force: true });
    }
}
