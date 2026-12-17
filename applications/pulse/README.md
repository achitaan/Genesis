# Pulse

A local latency explorer. [View the interface](preview.png). To run the prebuilt app, use Node 24 from the Genesis project directory.

```sh
node applications/pulse/server.mjs 8765 pulse.sqlite applications/pulse
```

Open [the local dashboard](http://127.0.0.1:8765/) while the server runs. Edit the comma-separated sample times or paste one number per line. Use **Save run** to persist the summary. Stop the process with Ctrl+C. Supply a new database path to start a fresh history.

The program accepts whole milliseconds from 0 to 60,000. It reports nearest-rank median and p95, maximum latency and eight histogram bins. The final bin includes all values from 350 ms upward. The browser sends the raw measurements to the loopback server when saving. SQLite stores an ID, timestamp, sample count, median, p95 and maximum. The history shows the last ten saves. Intended for local development with trusted data.

- [Shared statistics](stats.gen) compiles into both browser and server WebAssembly modules and a standalone CLI.
- [UI](ui.gen) handles form input, DOM updates and asynchronous requests. The HTML and CSS live in [index.html](index.html).
- [Server](main.gen) implements GET and POST routes, validation, UUID generation and SQLite persistence.
- [Command line](cli.gen) reads numbers from program arguments.

To rebuild, install the [WebAssembly target](../../docs/targets.md). Run from the project root.

```sh
./genesis build applications/pulse/ui.gen --browser --wasm measure -o applications/pulse/ui.mjs
./genesis build applications/pulse --wasm measure -o applications/pulse/server.mjs
./genesis test applications/pulse --wasm measure
./genesis run applications/pulse/cli.gen --native -- 10 20 50 350 1200
```

With browser testing dependencies installed, `node playground/pulse.mjs` checks input changes, saving, rejection of invalid data and persistence after a server restart on desktop and mobile screen sizes.

