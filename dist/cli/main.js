#!/usr/bin/env node
import { readFileSync, writeFileSync, mkdirSync, existsSync, realpathSync, statSync } from "node:fs";
import { basename, dirname, resolve } from "node:path";
import { compile } from "../compiler/index.js";
import { compact, format, parse } from "../compiler/parser.js";
import { createProject, project, prepare, commit, related, hash, query, fail, symbol } from "./project.js";
import { prove, preserveContracts } from "./prove.js";
import { run, test, executable } from "./execute.js";
const version = "0.6.0";
const help = `Genesis ${version}     A typed language for coding agents

genesis new DIR                          Create a project
genesis check [ENTRY]                    Check types, effects and mandatory proofs
genesis build [ENTRY] [-o FILE.mjs] [--browser] [--wasm F,G]
genesis build [ENTRY] --native [-o PROGRAM]  Compile a standalone executable
genesis build [ENTRY] --emit-rust [-o FILE.rs]
genesis run [ENTRY] [--native] [-- args...]         Invoke main() or a stdin filter
genesis test [ENTRY] [--native | --affected NAME]   Run embedded tests
genesis prove [ENTRY] [-o FILE.gproof | --input FILE.gproof]  Export or replay proofs
genesis verify [ENTRY]                   Run tests and generated contract checks
genesis compact [ENTRY]                  Print compact source for the entry module
genesis fmt [ENTRY] [--check]            Format the import graph
genesis inspect [ENTRY] [NAME]           List symbols or inspect one declaration
genesis deps [ENTRY] [NAME]              Show outgoing dependencies
genesis callers [ENTRY] NAME             Show reverse dependencies
genesis context [ENTRY] NAME             Source plus dependency and caller interfaces
genesis focus [ENTRY] NAME               Compact source, dependency signatures and caller IDs
genesis patch [ENTRY] [--input FILE] [--dry-run] [--verify] [--prove]
                                         Apply JSON edits (stdin by default)

ENTRY is a .gen file, a directory or genesis.json. Default is the current directory.
Use --cache DIR with --native or --wasm to reuse builds in a private directory.
Use --wasm F,G to compile selected functions in build, run, test or verify.
Use --json for structured results, --transitive for graph closure, and
--timeout MS for tests, patches, verification and captured runs (default 30000).
`;
const argv = process.argv.slice(2);
const boundary = argv.indexOf("--");
const args = boundary === -1 ? argv : argv.slice(0, boundary);
const rest = boundary === -1 ? [] : argv.slice(boundary + 1);
const json = args.includes("--json");
let command = args[0] ?? "help";
function options() {
    const flags = new Set();
    const values = new Map();
    const positional = [];
    for (let i = 0; i < args.length; i++) {
        const arg = args[i];
        if (["--native", "--emit-rust", "--json", "--browser", "--transitive", "--dry-run", "--prove", "--verify", "--check", "--help", "-h", "--version", "-v"].includes(arg)) {
            flags.add(arg);
        }
        else if (["-o", "--output", "--wasm", "--cache", "--input", "--timeout", "--affected", "--entry"].includes(arg)) {
            if (!args[i + 1] || args[i + 1].startsWith("-"))
                fail("E_USAGE", "Missing value for " + arg);
            values.set(arg === "-o" ? "--output" : arg, args[++i]);
        }
        else if (arg.startsWith("-"))
            fail("E_USAGE", "Unknown option: " + arg);
        else
            positional.push(arg);
    }
    command = flags.has("-h") || flags.has("--help") ? "help" :
        flags.has("-v") || flags.has("--version") ? "version" : positional.shift() ?? "help";
    if (!["help", "version", "new", "build", "check", "verify", "prove", "run", "test", "compact", "fmt", "inspect", "callers", "deps", "context", "focus", "patch"].includes(command))
        fail("E_USAGE", "Unknown command " + command + ". Use genesis --help.");
    if (command === "help" || command === "version")
        return { flags, values, timeout: 0, path: "." };
    const queries = ["inspect", "deps", "callers", "context", "focus"];
    const timeout = Number(values.get("--timeout") ?? "30000");
    if (!Number.isSafeInteger(timeout) || timeout <= 0 || timeout > 2147483647)
        fail("E_USAGE", "Expected a positive timeout in milliseconds");
    const isPath = (path) => /\.gen$|genesis\.json$/.test(path) || existsSync(path) && statSync(path).isDirectory();
    let path = values.get("--entry");
    if (!path && positional.length && (!queries.includes(command) || isPath(positional[0])))
        path = positional.shift();
    const target = queries.includes(command) ? positional.shift() : undefined;
    if (positional.length || (boundary !== -1 && command !== "run"))
        fail("E_USAGE", "Unexpected arguments. See genesis --help.");
    const allowed = {
        "--wasm": ["run", "build", "test", "verify"], "--native": ["run", "build", "test"], "--emit-rust": ["build"], "--check": ["fmt"], "--browser": ["build", "check"], "--transitive": queries,
        "--output": ["build", "prove"], "--prove": ["patch"], "--input": ["patch", "prove"], "--affected": ["test"], "--dry-run": ["patch"], "--verify": ["patch"],
        "--timeout": ["build", "test", "verify", "patch", "run"]
    };
    for (const flag of [...flags, ...values.keys()])
        if (allowed[flag] && !allowed[flag].includes(command))
            fail("E_USAGE", flag + " is not supported for " + command);
    return { flags, values, timeout, path: path ?? ".", target };
}
function tree(source, path) {
    return JSON.stringify(parse(source, path), (key, value) => ["file", "start", "end", "bodyStart", "bodyEnd", "line", "column"].includes(key) ? undefined : value);
}
function affectedBuild(before, after) {
    const old = new Map(before.symbols.map(s => [s.id, s.hash]));
    const current = new Map(after.symbols.map(s => [s.id, s.hash]));
    const changed = new Set([...old.keys(), ...current.keys()].filter(id => old.get(id) !== current.get(id)));
    const affected = new Set(changed);
    for (const build of [before, after])
        for (const s of related(build.symbols, changed, true, true))
            affected.add(s.id);
    return { changed: [...changed], affected: [...affected] };
}
function verify(build, timeout) {
    const suite = test(build, true, timeout);
    const properties = new Map(suite.results.filter(r => r.kind === "property").map(r => [r.name, r]));
    const contracts = build.decls.flatMap(d => {
        if (d.kind !== "fn" || !d.ensures.length && !d.requires.length)
            return [];
        const id = basename(d.file, ".gen") + "." + d.name;
        const row = properties.get(id);
        return [{ id, requires: d.requires.length, ensures: d.ensures.length,
                status: "proved", sampleStatus: row ? (row.ok ? "passed" : "failed") : "none", checks: row?.checks }];
    });
    return { ...suite, contracts, propertyGroups: properties.size,
        coverage: "Genesis proof checks passed. Sample counts describe additional runtime checks." };
}
async function main() {
    const { flags, values, timeout, path, target } = options();
    if (command === "help")
        return { help };
    if (command === "version")
        return { version };
    if (command === "new")
        return createProject(path);
    if (values.has("--cache") && !flags.has("--native") && !values.has("--wasm"))
        fail("E_USAGE", "Use --cache with --native or --wasm");
    const p = project(path);
    const browser = flags.has("--browser");
    const build = compile(p.entry, { browser, relocatable: command === "build" });
    const { sources, symbols, diagnostics } = build;
    const base = hash(p, sources);
    const meta = { base, entry: p.entry, certified: build.proofs.length };
    // Introspection and repair of a type-correct but unproved source tree
    // need symbols, never executable code. Candidates always pass the gate.
    if (diagnostics.length && !(["focus", "context", "inspect", "deps", "callers", "patch"].includes(command) &&
        diagnostics.every(d => ["E_UNPROVED", "E_PROOF_FRAGMENT", "E_PROOF_LIMIT"].includes(d.code))))
        return { ...meta, diagnostics };
    if (flags.has("--native") || flags.has("--emit-rust")) {
        if (values.has("--wasm") || browser || values.has("--affected") || flags.has("--native") && flags.has("--emit-rust"))
            fail("E_USAGE", "Choose one build target. Native tests run the entire suite.");
        return { ...meta, ...(await import("./native.js")).nativeCommand(build, command, values.get("--output"), p.entry, rest, json, timeout, flags.has("--emit-rust"), values.get("--cache")) };
    }
    if (values.has("--wasm"))
        Object.assign(meta, (await import("./wasm.js")).accelerate(build, values.get("--wasm"), timeout, values.get("--cache")));
    switch (command) {
        case "prove": return { ...meta, ...prove(build, base, values.get("--output"), values.get("--input")) };
        case "focus": return { base, ...query(command, build, target, flags.has("--transitive")) };
        case "compact": return { ...meta, source: compact(sources[p.entry], p.entry) };
        case "check":
            return { ...meta, files: Object.keys(sources).length, symbolCount: symbols.length, diagnostics };
        case "fmt": {
            const updates = {};
            for (const [file, src] of Object.entries(sources)) {
                const next = format(src, file);
                if (tree(src, file) !== tree(next, file))
                    fail("E_FORMAT", "Formatting changed the syntax tree of " + file);
                if (src !== next)
                    updates[file] = next;
            }
            const changed = Object.keys(updates);
            if (flags.has("--check"))
                return { ...meta, changed, diagnostics: changed.map(file => ({ file, code: "E_FORMAT", message: "Needs formatting" })) };
            commit(p, sources, updates);
            return { ...meta, changed, base: hash(p, { ...sources, ...updates }) };
        }
        case "build": {
            const file = resolve(values.get("--output") ?? basename(p.entry, ".gen") + ".mjs");
            if (!file.endsWith(".mjs"))
                fail("E_OUTPUT", "Choose an ES module output path ending in .mjs");
            if (existsSync(file) && (realpathSync(file) !== file || statSync(file).nlink > 1))
                fail("E_OUTPUT", "Refusing to overwrite an aliased path");
            mkdirSync(dirname(file), { recursive: true });
            writeFileSync(file, executable(build, browser));
            return { ...meta, output: file, browser, bytes: statSync(file).size };
        }
        case "run": return { ...meta, ...await run(build, p.entry, rest, json, timeout) };
        case "test": {
            let selected;
            if (values.has("--affected")) {
                const origin = symbol(symbols, values.get("--affected"));
                selected = [origin, ...related(symbols, new Set([origin.id]), true, true)].filter(s => s.kind === "test").map(s => s.id);
            }
            return { ...meta, ...test(build, false, timeout, selected) };
        }
        case "verify": return { ...meta, ...verify(build, timeout) };
        case "patch": {
            const patch = JSON.parse(readFileSync(values.get("--input") ?? 0, "utf8"));
            const { overrides, renames } = prepare(p, build, patch);
            const candidate = compile(p.entry, { overrides });
            if (candidate.diagnostics.length)
                return { ...meta, applied: false, diagnostics: candidate.diagnostics };
            for (const [file, content] of Object.entries(overrides)) {
                if (candidate.sources[file] !== content)
                    fail("E_EDIT", "Unvalidated edit to " + file);
            }
            for (const { from, to } of renames) {
                if (symbol(candidate.symbols, to).refs.length !== from.refs.length)
                    fail("E_CAPTURE", "Function rename would capture a local binding");
            }
            preserveContracts(build, candidate);
            const proof = flags.has("--prove") ? prove(candidate, hash(p, candidate.sources)) : {};
            const check = flags.has("--verify") ? verify(candidate, timeout) : test(candidate, false, timeout);
            const dryRun = flags.has("--dry-run");
            const applied = !check.diagnostics.length && !dryRun;
            if (applied)
                commit(p, sources, overrides);
            const nextBase = hash(p, candidate.sources);
            return { ...meta, ...proof, ...check, certified: candidate.proofs.length, ...affectedBuild(build, candidate), base: applied ? nextBase : base,
                previousBase: base, nextBase, dryRun, applied };
        }
        default: return { ...meta, ...query(command, build, target, flags.has("--transitive")) };
    }
}
function display(output) {
    const ok = !output.diagnostics?.length;
    if (!ok)
        process.exitCode = 1;
    if (json) {
        console.log(JSON.stringify({ ok, command, ...output }));
        return;
    }
    if (Array.isArray(output.results)) {
        for (const item of output.results)
            console.log((item.ok ? "PASS " : "FAIL ") + item.name);
        console.log(output.passed + " passed, " + output.failed + " failed");
        if (Array.isArray(output.contracts)) {
            for (const row of output.contracts)
                console.log("PROVED " + row.id);
        }
        if (output.coverage)
            console.log(output.coverage);
    }
    if (output.diagnostics?.length) {
        for (const d of output.diagnostics) {
            const loc = d.file ? [d.file, d.line, d.column].filter(x => x !== undefined).join(":") + ": " : "";
            console.error(loc + d.code + ": " + d.message);
            if (d.suggestions?.length)
                console.error("  Try " + d.suggestions.join(", "));
        }
        return;
    }
    if (Array.isArray(output.proofs))
        for (const proof of output.proofs)
            console.log("PROVED " + proof.name + " (" + proof.obligations + " obligations, Genesis)");
    switch (command) {
        case "prove": return;
        case "run":
        case "test":
        case "verify": return;
        case "version": return console.log(version);
        case "help": return console.log(help);
        case "compact": return process.stdout.write(String(output.source));
        case "build": return console.log(output.output);
        case "new": return console.log("Created " + output.root);
        case "check": return console.log("OK  " + output.files + " files, " + output.symbolCount + " symbols, " + output.certified + " certified declarations");
        case "fmt": return console.log(output.changed.length + " files changed");
        default: console.log(JSON.stringify(output, null, 2));
    }
}
try {
    display(await main());
}
catch (e) {
    const err = e;
    display({ diagnostics: [err?.diagnostic ?? { code: e instanceof SyntaxError ? "E_JSON" : "E_CLI", message: err?.message ?? String(e) }] });
}
