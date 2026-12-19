import { spawnSync } from "node:child_process";
import { readFileSync, mkdtempSync, writeFileSync, unlinkSync, rmdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { fail } from "./project.js";
function filter(build) {
    return !build.decls.some(d => d.kind === 'fn' && d.name === 'main') &&
        build.decls.some(d => d.kind === 'fn' && d.name === 'solve' && d.params.length === 1 && d.params[0].type === 'Str' && d.ret === 'Str');
}
export function executable(build, browser = false) {
    const { code } = build;
    if (browser)
        return code;
    return code + `
if (process.argv[1] && (await import('node:url')).pathToFileURL(process.argv[1]).href === import.meta.url) {
  ${filter(build) ? 'process.stdout.write(await $g_solve((await import("node:fs")).readFileSync(0,"utf8")));' : 'if (typeof $g_main === "function") await $g_main();'}
}
`;
}
function tempModule(code) {
    const dir = mkdtempSync(join(tmpdir(), "genesis-"));
    const file = join(dir, "program.mjs");
    writeFileSync(file, code);
    return { file, href: pathToFileURL(file).href, dispose() { unlinkSync(file); rmdirSync(dir); } };
}
export async function run(build, entry, args, capture, timeout) {
    const main = build.decls.find(d => d.kind === "fn" && d.name === "main");
    const pipe = filter(build);
    if (!pipe && (!main || main.kind !== "fn" || main.params.length))
        fail("E_MAIN", "Run requires main() or solve(input: Str) -> Str");
    const temp = tempModule(build.code);
    try {
        if (capture) {
            const cmd = pipe ? `const {solve}=await import(${JSON.stringify(temp.href)}); process.stdout.write(await solve((await import("node:fs")).readFileSync(0,"utf8")));` : "const {main}=await import(" + JSON.stringify(temp.href) + "); await main();";
            const child = spawnSync(process.execPath, ["--input-type=module", "-e", cmd, entry, ...args], { encoding: "utf8", stdio: [pipe ? "inherit" : "ignore", "pipe", "pipe"], timeout, killSignal: "SIGKILL", maxBuffer: 8 * 1024 * 1024 });
            const diagnostics = child.status === 0 ? [] : [{ code: "E_RUN", message: child.error?.message || child.stderr || "Exit status " + child.status }];
            return { status: child.status, stdout: child.stdout, stderr: child.stderr, diagnostics };
        }
        // Keep stdio and signals attached for long-lived services and interactive tools.
        process.argv = [process.execPath, entry, ...args];
        const mod = await import(temp.href);
        if (pipe)
            process.stdout.write(await mod.solve(readFileSync(0, "utf8")));
        else
            await mod.main();
        return { status: 0 };
    }
    finally {
        temp.dispose();
    }
}
// A separate channel keeps test output and machine-readable results distinct.
// Run the full suite in one bounded process to contain hangs and exits.
export function test(build, verify, timeout, selected) {
    const temp = tempModule(build.code);
    const script = `
import { writeFileSync } from "node:fs";
const { $tests=[], $verify=[] } = await import(${JSON.stringify(temp.href)});
const selected = ${JSON.stringify(selected ?? null)};
const results=[];
for (const [kind,suite] of [["test",$tests],["property",${verify ? "$verify" : "[]"}]]) {
  for (const item of suite) {
    if(selected && !selected.includes(item.name)) continue;
    try {
      const n=await item.run();
      results.push({kind,name:item.name,ok:true,checks:kind==="property" && typeof n==="number"?n:undefined});
    } catch(e) {
      results.push({kind,name:item.name,ok:false,error:e?.message??String(e)});
    }
  }
}
writeFileSync(3,JSON.stringify(results));`;
    try {
        const child = spawnSync(process.execPath, ["--input-type=module", "-e", script], {
            encoding: "utf8", timeout, killSignal: "SIGKILL", maxBuffer: 8 * 1024 * 1024, stdio: ["ignore", "pipe", "pipe", "pipe"]
        });
        const diagnostics = [];
        const results = [];
        if (child.status !== 0 || !child.output[3])
            diagnostics.push({
                code: "E_RUNNER", message: child.error?.message || child.stderr || "Test process exited before returning results"
            });
        else
            results.push(...JSON.parse(child.output[3]));
        for (const row of results)
            if (!row.ok)
                diagnostics.push({
                    code: row.kind === "test" ? "E_TEST" : "E_PROPERTY", symbol: row.name, message: row.name + ": " + row.error
                });
        const passed = results.filter(r => r.ok).length;
        return { results, passed, failed: results.length - passed, diagnostics,
            ...(child.stdout ? { stdout: child.stdout } : {}), ...(child.stderr ? { stderr: child.stderr } : {}) };
    }
    finally {
        temp.dispose();
    }
}
