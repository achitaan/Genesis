# Fresh source and execution check

Freeze the compiler before collecting code. Use two waves of six independent GPT-6.3 Astra agents at medium effort, each with an empty conversation. Each receives the same four problem descriptions. Two use Genesis 0.4, one with the new notation and one with long-form syntax. The remaining languages are Python, TypeScript, Rust and C++. Use one attempt per task without testing or correction. Start the first wave with compact Genesis and the second in reverse order. Agents may run concurrently. Assign the following instructions, changing only DIR.

> Timed coding benchmark. Your first action must be to run cat DIR/PROMPT.md. Write all four requested files there in a single attempt within 15 minutes. Only use file or shell tools for reading that prompt and writing those four files. Do not inspect other files, compile, run, test, use the network, or consult agents. Reply only with count submitted and any missing tasks.

Observe time from prompt open to last source save with a Linux monotonic clock and filesystem notifications. Include reasoning and tool latency. Count visible source and brief tokens separately using o200k_base as a proxy. Billing, hidden reasoning and model decode time are unobserved. This checks a common deadline and attempt count. No claim of equal monetary cost is warranted.

Use standard release compilers without caches. Compile each file once under the same driver for comparable languages. Genesis uses the native target and an additional JavaScript run as a cross-check. Use 101 small cases including the public example in one invocation and seven separate large launches per program. Each invocation has a five-second deadline. Rotate implementation order across repetitions. Check exact output with an independent Python oracle. No repairs or exclusions. If any cases fail, retain failures in the score. Only report suite-level runtime ratios on complete correct sets or separately mark shared successful tasks.

For each wave and backend, sum per-task medians of process time and solution time separately. Count unique agent attempts only once. Report both waves, absolute pass counts and within-task outliers. Two waves are an engineering pilot. These tasks sample core computation and data handling. For broader application features use the separate integration suite.

For older numerical tasks, compare Genesis 0.3, Genesis 0.4 and Rust in rotating order with unchanged submissions. Use 30 small cases, then 12 launches per condition with six repeated large calls per launch. Report median milliseconds per call. These tasks informed the compiler optimizations.

