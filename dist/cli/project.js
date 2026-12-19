import { createHash, randomUUID } from "node:crypto";
import { closeSync, existsSync, lstatSync, mkdirSync, openSync, readFileSync, realpathSync, renameSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { parse } from "../compiler/parser.js";
export function fail(code, message, detail = {}) {
    throw Object.assign(new Error(message), { diagnostic: { code, message, ...detail } });
}
export function createProject(path) {
    const root = resolve(path);
    const file = join(root, "genesis.json");
    const entry = join(root, "main.gen");
    const name = basename(root);
    if (existsSync(entry) || existsSync(file))
        fail("E_PROJECT", "Refusing to overwrite main.gen or genesis.json");
    mkdirSync(root, { recursive: true });
    writeFileSync(entry, `fn greet(name: Str) -> Str {
    "Hello, " + name
}

fn main() -> Unit effects(io) {
    print(greet("Genesis"))
}

test "greeting" {
    assertEq(greet("World"), "Hello, World")
}
`, { flag: "wx" });
    try {
        writeFileSync(file, JSON.stringify({ name, entry: "main.gen", dependencies: {} }, null, 2) + "\n", { flag: "wx" });
    }
    catch (error) {
        unlinkSync(entry);
        throw error;
    }
    return { name, root, entry };
}
function inside(root, path) {
    const rel = relative(root, path);
    return rel !== ".." && !rel.startsWith(".." + sep) && !isAbsolute(rel);
}
export function project(path) {
    const dir = resolve(path);
    if (dir.endsWith(".gen") && !statSync(dir).isDirectory()) {
        return { root: dirname(dir), entry: dir };
    }
    const root = basename(dir) === "genesis.json" ? dirname(dir) : dir;
    const file = join(root, "genesis.json");
    if (!existsSync(file)) {
        if (!existsSync(join(root, "main.gen")))
            fail("E_PROJECT", "Specify an entry .gen file or a directory containing genesis.json or main.gen");
        return { root, entry: join(root, "main.gen") };
    }
    const manifest = readFileSync(file, "utf8");
    const config = JSON.parse(manifest);
    if (!config || typeof config.name !== "string" || !config.name ||
        typeof config.entry !== "string" || !config.entry.endsWith(".gen") ||
        !config.entry || isAbsolute(config.entry) || !inside(root, resolve(root, config.entry))) {
        fail("E_PROJECT", "genesis.json requires a name and a relative .gen entry inside the project");
    }
    if (config.dependencies !== undefined) {
        const deps = config.dependencies;
        if (!deps || typeof deps !== "object" || Array.isArray(deps))
            fail("E_PROJECT", "dependencies must map names to local .gen files");
        for (const [name, path] of Object.entries(deps)) {
            if (typeof path !== "string" || isAbsolute(path) || !path.endsWith(".gen") || !inside(root, resolve(root, path)) ||
                !existsSync(resolve(root, path)) || !statSync(resolve(root, path)).isFile()) {
                fail("E_PROJECT", "Invalid local .gen dependency: " + name);
            }
        }
    }
    return { root, entry: resolve(root, config.entry), manifest };
}
export function hash(project, sources) {
    const hash = createHash("sha256");
    hash.update(JSON.stringify([project.manifest, relative(project.root, project.entry)]));
    for (const file of Object.keys(sources).sort()) {
        hash.update(JSON.stringify([relative(project.root, file), sources[file]]));
    }
    return hash.digest("hex");
}
export function symbol(symbols, name) {
    const exact = symbols.find(s => s.id === name);
    if (exact)
        return exact;
    const candidates = symbols.filter(s => s.name === name);
    if (candidates.length === 1)
        return candidates[0];
    fail("E_SYMBOL", candidates.length ? "Ambiguous symbol: " + name : "Unknown symbol: " + name, { suggestions: (candidates.length ? candidates : symbols).map(s => s.id).slice(0, 20) });
}
// Each reachable edge is walked once, even if many symbols changed together.
export function related(symbols, roots, reverse, recursive) {
    const edges = new Map();
    for (const { id, deps } of symbols)
        for (const dep of deps) {
            const from = reverse ? dep : id;
            if (!edges.has(from))
                edges.set(from, []);
            edges.get(from).push(reverse ? id : dep);
        }
    const seen = new Set(roots);
    const queue = [...roots];
    for (const current of queue) {
        for (const adjacent of edges.get(current) ?? []) {
            if (seen.has(adjacent))
                continue;
            seen.add(adjacent);
            if (recursive)
                queue.push(adjacent);
        }
    }
    return symbols.filter(s => seen.has(s.id) && !roots.has(s.id));
}
export function query(cmd, build, name, recursive) {
    const { symbols, sources } = build;
    const summary = (s) => ({ id: s.id, kind: s.kind, signature: s.signature, effects: s.effects, hash: s.hash });
    if (!name && cmd === "inspect")
        return { symbols: symbols.map(summary) };
    if (!name && cmd === "deps")
        return { graph: symbols.map(s => ({ id: s.id, deps: s.deps })) };
    if (!name)
        fail("E_USAGE", cmd + " requires a symbol name");
    const target = symbol(symbols, name);
    const deps = related(symbols, new Set([target.id]), false, recursive).map(summary);
    const callers = related(symbols, new Set([target.id]), true, recursive).map(summary);
    if (cmd === "deps" || cmd === "callers")
        return { id: target.id, [cmd]: cmd === "deps" ? deps : callers };
    const body = sources[target.file].slice(target.start, target.end);
    if (cmd === "focus")
        return {
            id: target.id, source: body,
            deps: Object.fromEntries(deps.map(s => [s.id, s.signature])),
            callers: callers.map(s => s.id)
        };
    if (cmd === "context")
        return { symbol: summary(target), source: body, deps, callers };
    return { symbol: target, source: body };
}
function withBody(build, target, source) {
    const { file, start, end } = target;
    const decl = build.decls.find(d => d.file === file && d.start === start);
    if (decl?.kind !== "fn" || decl.foreign || typeof source !== "string")
        fail("E_EDIT", "Body expects a function and body source without outer braces");
    const original = build.sources[file];
    const expression = original[decl.bodyStart - 1] === "=";
    const header = original.slice(start, decl.bodyStart - 1) + "{";
    const suffix = (expression ? "}" : "") + original.slice(decl.bodyEnd, end);
    const nl = original.includes("\r\n") ? "\r\n" : "\n";
    // Leave a newline before the closing brace even for a trailing // comment.
    const code = source.trim();
    const body = code ? nl + "    " + code.split(/\r\n?|\n/).join(nl + "    ") + nl : "";
    const replacement = header + body + suffix;
    // A body cannot close the function early, consume its closing brace or
    // reinterpret the final contract as a record initializer.
    const next = parse(replacement, file);
    if (next.length !== 1 || next[0].kind !== "fn" || next[0].bodyStart !== header.length ||
        next[0].bodyEnd !== header.length + body.length)
        fail("E_EDIT", "Body must stay within the original function braces");
    return replacement;
}
export function prepare(project, build, patch) {
    const { sources, symbols } = build;
    if (!patch || patch.base !== hash(project, sources))
        fail("E_STALE", "Patch base no longer matches the project. Inspect it again.");
    if (!Array.isArray(patch.edits) || !patch.edits.length)
        fail("E_EDIT", "Expected a nonempty edits array");
    const edits = new Map();
    const renames = [];
    const replace = (at, text) => {
        const changes = edits.get(at.file) ?? [];
        if (changes.some(c => c.start < at.end && at.start < c.end))
            fail("E_OVERLAP", "Edits overlap in " + at.file);
        changes.push({ start: at.start, end: at.end, text });
        edits.set(at.file, changes);
    };
    for (const edit of patch.edits) {
        if (!edit || typeof edit.op !== "string")
            fail("E_EDIT", "Expected an operation");
        if (edit.op === "body") {
            const target = symbol(symbols, edit.symbol ?? "");
            replace(target, withBody(build, target, edit.source));
        }
        else if (edit.op === "replace" || edit.op === "add") {
            const previous = edit.op === "replace" ? symbol(symbols, edit.symbol ?? "") : undefined;
            const file = previous?.file ?? (edit.file ? resolve(project.root, edit.file) : project.entry);
            if (!Object.hasOwn(sources, file))
                fail("E_EDIT", "Can only add to a file in the import graph");
            if (typeof edit.source !== "string")
                fail("E_EDIT", "Expected declaration source");
            const next = parse(edit.source, file);
            if (next.length !== 1 || next[0].kind === "import")
                fail("E_EDIT", "Expected one declaration");
            if (previous) {
                if (previous.kind !== next[0].kind || next[0].name !== previous.name)
                    fail("E_EDIT", "Replace must keep the declaration's name and kind");
                // A new trailing // comment must not swallow an adjacent declaration.
                const suffix = edit.source.slice(next[0].end);
                replace(previous, edit.source.trim() + (suffix.includes("//") ? "\n" : ""));
            }
            else {
                const end = sources[file].length;
                replace({ file, start: end, end }, "\n" + edit.source.trim() + "\n");
            }
        }
        else if (edit.op === "remove") {
            replace(symbol(symbols, edit.symbol ?? ""), "");
        }
        else if (edit.op === "rename") {
            const original = symbol(symbols, edit.symbol ?? "");
            const name = edit.to;
            if (original.kind !== "fn" || typeof name !== "string" || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(name))
                fail("E_EDIT", "Rename expects a function and a valid identifier");
            const header = sources[original.file].slice(original.start, original.end)
                .replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, s => " ".repeat(s.length));
            const match = /^(?:extern\s+)?(?:async\s*)?(?:fn\s+|@\s*)([A-Za-z_][A-Za-z0-9_]*)/.exec(header);
            if (!match && original.name === "solve" && /^@\s*[{=]/.test(header)) {
                replace({ file: original.file, start: original.start, end: original.start + 1 }, "@" + name + "(s:S)S");
            }
            else {
                if (!match || match[1] !== original.name)
                    fail("E_EDIT", "Cannot locate declaration name safely");
                const end = original.start + match[0].length;
                replace({ file: original.file, start: end - original.name.length, end }, name);
            }
            for (const ref of original.refs) {
                if (sources[ref.file].slice(ref.start, ref.end) !== original.name)
                    fail("E_EDIT", "Cannot locate a reference safely");
                replace(ref, name);
            }
            renames.push({ from: original, to: basename(original.file, ".gen") + "." + name });
        }
        else
            fail("E_EDIT", "Unknown operation: " + edit.op);
    }
    const overrides = {};
    for (const [file, changes] of edits) {
        let src = sources[file];
        for (const edit of changes.reverse().sort((a, b) => b.start - a.start))
            src = src.slice(0, edit.start) + edit.text + src.slice(edit.end);
        overrides[file] = src;
    }
    return { overrides, renames };
}
// Stage every replacement before changing any source. A cooperating writer holds
// the project lock, while a second read detects stale external changes.
export function commit(project, sources, updated) {
    const files = Object.keys(updated).filter(file => sources[file] !== updated[file]);
    if (!files.length)
        return;
    const root = realpathSync(project.root);
    for (const file of files) {
        if (!Object.hasOwn(sources, file) || !inside(root, realpathSync(file)) || lstatSync(file).isSymbolicLink())
            fail("E_PATH", "Refusing to edit a symlink or file outside project root: " + file);
    }
    const lock = join(project.root, ".genesis-edit.lock");
    let fd;
    try {
        fd = openSync(lock, "wx");
    }
    catch {
        fail("E_LOCK", "Cannot lock project for editing");
    }
    const staged = new Map();
    const done = [];
    try {
        for (const file of files) {
            const next = file + "." + randomUUID() + ".tmp";
            staged.set(file, next);
            writeFileSync(next, updated[file], { flag: "wx", mode: statSync(file).mode });
        }
        if (project.manifest !== undefined && readFileSync(join(project.root, "genesis.json"), "utf8") !== project.manifest)
            fail("E_STALE", "Manifest changed during edit");
        for (const [file, src] of Object.entries(sources)) {
            if (readFileSync(file, "utf8") !== src)
                fail("E_STALE", "Project changed during edit");
        }
        for (const [file, next] of staged) {
            renameSync(next, file);
            done.push(file);
        }
    }
    catch (error) {
        for (const file of done.reverse())
            writeFileSync(file, sources[file]);
        throw error;
    }
    finally {
        closeSync(fd);
        unlinkSync(lock);
        for (const path of staged.values())
            if (existsSync(path))
                unlinkSync(path);
    }
}
