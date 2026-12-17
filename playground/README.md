# Offline Genesis Playground

Open **Genesis.html** directly in a recent desktop browser. The single file contains the compiler, worker, runtime, editor and examples. It needs no server or internet access.

The playground runs single-file programs, a zero-argument `main` if present and embedded tests. Use `effects(io)` to print. Use the CLI for imports, disk, network, database, clock or DOM effects. The runner caps the source at 262,144 UTF-16 units and printed output at 65,536. Resource-intensive programs can still exhaust browser resources. Run code you trust.

The **Collection speed** example includes 15,000 rows. Toggle **Optimize collections** under the editor to compile the same file with the optimization switched off and on. The comparison uses the time spent inside main and printed output from each run. The overall run time also includes worker startup, compilation and tests. Timings vary across machines and runs. Larger inputs may exceed the three-second limit in copy mode.

## Rebuild

Start from the Genesis project root with Node.js 24 and a compiled `dist/` tree. To compile it from a source checkout, run `npm ci` followed by `npm run build` in the root.

```sh
npm ci --prefix playground
node playground/build.mjs
node playground/smoke.mjs
node playground/compare.mjs
```

The smoke test uses Chromium at `/usr/bin/chromium`. Set the `CHROMIUM` environment variable to use another installed binary. These development dependencies are separate from the CLI.

The build bundles the release compiler with a single virtual input at `/main.gen`. A browser shim implements the required path operations and SHA-256 hashing and rejects filesystem reads. Each run uses a dedicated worker. The emitted module is loaded from a temporary Blob URL with effectful host functions other than print disabled. The displayed JavaScript is the original compiler output. The smoke test launches an offline browser, checks symbol hashes, tests successful and failing programs and confirms the worker rejects host access.
