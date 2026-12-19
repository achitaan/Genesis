import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { contracts } from '../compiler/proof.js';
import { checkCertificate } from '../compiler/kernel.js';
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
export function prove(build, base, out, input) {
    if (out && input)
        fail('E_USAGE', 'Choose export or replay');
    const certificate = { format: 'genesis-proof-1', base, proofs: build.proofs };
    if (input) {
        const record = JSON.parse(readFileSync(input, 'utf8'));
        // Reconstruct every proof obligation from the current checked AST.
        // A valid arithmetic certificate for an unrelated goal is insufficient.
        if (JSON.stringify(record) !== JSON.stringify(certificate) ||
            !build.proofs.every(p => p.steps.every(s => checkCertificate(s.cert))))
            fail('E_CERTIFICATE', 'Certificate differs from the current project proof');
    }
    if (out) {
        if (!out.endsWith('.gproof'))
            fail('E_OUTPUT', 'Choose a new .gproof path');
        mkdirSync(dirname(resolve(out)), { recursive: true });
        writeFileSync(out, JSON.stringify(certificate, null, 2) + '\n', { flag: 'wx' });
    }
    return { proofs: build.proofs.map(({ steps, ...meta }) => ({ ...meta, certificates: steps.length })),
        checker: 'Genesis', output: out, replayed: !!input };
}
