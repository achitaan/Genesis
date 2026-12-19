# Offline Genesis Playground

Open **Genesis.html** directly in a recent desktop browser. The single file contains the compiler, worker, runtime, editor and examples. It needs no server or internet access.

Every run uses the Genesis 0.6 checker. The playground accepts a single file, runs a zero-argument `main` if present and checks embedded tests. Use `!io` to print. Try **Find the counterexample** to see a failed proof and edit the highlighted function. Use the CLI to import modules or replay saved evidence.

In **Loop speed**, toggle **Fold loops** to compare the arithmetic replacement with the original loop. Both modes require the same proof. The comparison times the main function and checks that printed outputs agree. Worker startup, compilation and tests contribute to the overall time. Performance varies by machine.

Each worker has a three-second timeout. Source and printed output are capped at 262,144 and 65,536 UTF-16 units respectively. Trust the code you run. Resource-intensive programs can exhaust browser resources.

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
