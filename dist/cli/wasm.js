import { rustArtifact } from './artifact.js';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { related, symbol, fail } from './project.js';
import { nativeSource } from '../compiler/native.js';
import { instantiateWasm } from '../runtime/wasm.js';
// Select only each requested function's checked dependency graph. Other
// declarations still compile through the complete ES backend.
export function accelerate(build, selection, timeout, cacheDir) {
    const roots = selection.split(',').map(n => symbol(build.symbols, n.trim()));
    const ids = new Set(roots.map(s => s.id));
    if (ids.size !== roots.length || roots.some(s => s.kind !== 'fn'))
        fail('E_WASM', 'Choose distinct functions');
    const needed = new Set([...roots, ...related(build.symbols, ids, false, true)].map(s => s.name));
    const decls = build.decls.filter(d => d.kind !== 'import' && d.kind !== 'test' && needed.has(d.name));
    const namesOfRoots = new Set(roots.map(r => r.name));
    for (const d of decls)
        if (d.kind === 'fn' && (d.async || d.generics.length && namesOfRoots.has(d.name) || d.effects.length))
            fail('E_WASM', 'Expected synchronous, concrete, pure functions. Unsupported dependency ' + d.name);
    const names = roots.map(s => s.name);
    const signatures = names.map(n => {
        const f = decls.find(d => d.kind === 'fn' && d.name === n);
        if (f?.kind !== 'fn')
            fail('E_WASM', 'Unknown function ' + n);
        const params = f.params.map(p => p.type);
        if ([...params, f.ret].some(t => /\b(Any|Promise|Fn)\b/.test(t)))
            fail('E_WASM', 'Select concrete data types for ' + n);
        return { params, ret: f.ret };
    });
    const types = Object.fromEntries(decls.flatMap(d => d.kind === 'type' ? [[d.name, { fields: d.fields }]] : d.kind === 'enum' ? [[d.name, { variants: d.variants }]] : []));
    const src = nativeSource({ ...build, decls }, 'wasm', true, names);
    const folder = mkdtempSync(join(tmpdir(), 'genesis-wasm-'));
    try {
        const path = join(folder, 'program.rs'), target = join(folder, 'program.wasm');
        writeFileSync(path, src);
        const cache = rustArtifact(path, target, ['--edition=2021', '--target=wasm32-unknown-unknown',
            '--crate-type=cdylib', '-Cstrip=symbols', '-O', '-Awarnings'], timeout, cacheDir);
        const binary = readFileSync(target);
        const module = new WebAssembly.Module(binary);
        if (WebAssembly.Module.imports(module).length)
            fail('E_WASM_IMPORT', 'Kernel has external dependencies');
        const q = JSON.stringify;
        const bridge = 'const $accelerated=(' + instantiateWasm.toString() + ')(' + q(binary.toString('base64')) +
            ',JSON.parse(' + q(q(types)) + '),' + q(signatures) + ');\n';
        const bind = names.map((n, i) => '$g_' + n + '=$accelerated[' + i + '];').join('\n');
        build.code += '\n' + bridge + bind + '\n';
        return { cache, wasm: names, wasmBytes: binary.length };
    }
    finally {
        rmSync(folder, { recursive: true, force: true });
    }
}
