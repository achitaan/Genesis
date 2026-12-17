"""Native runners for the four reference languages in the Genesis scale trials.

Build each answer in its own temporary directory before starting the runtime
deadline. Only run trusted submissions or use an isolated execution environment.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from workloads import grade

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {"python": "py", "typescript": "ts", "cpp": "cpp", "rust": "rs"}
TSC = ROOT / "node_modules/.bin/tsc"
RUSTC = ROOT.parent / ".tools/rust/bin/rustc"


def build(lang: str, source: Path, directory: Path) -> list[str]:
    """Return a launch command. Compile a private copy to avoid project dependencies."""
    local = directory / ("solution." + EXTENSIONS[lang])
    shutil.copyfile(source, local)
    output = directory / "runner"

    def compile_source(*command):
        result = subprocess.run(command, cwd=directory, capture_output=True, timeout=60)
        if result.returncode:
            description = (result.stdout + result.stderr).decode(errors="replace")
            raise ValueError(description[:2500].replace(str(directory), "."))

    if lang == "python":
        compile_source(sys.executable, "-IB", "-c",
                       "compile(open('solution.py','rb').read(),'solution.py','exec')")
        return [sys.executable, "-IB", "-c", PYTHON, str(local)]
    if lang == "typescript":
        compile_source(TSC if TSC.is_file() else "tsc", "--strict", "--target", "ES2023",
                       "--module", "ES2022", "--skipLibCheck", "--noEmitOnError", local.name)
        module = directory / "solution.mjs"
        local.with_suffix(".js").rename(module)
        return ["node", str(grade.ROOT / "runner.mjs"), str(module)]
    if lang == "cpp":
        (directory / "runner.cpp").write_text(CPP)
        compile_source("g++", "-std=c++20", "-O2", "runner.cpp", "-o", output)
    elif lang == "rust":
        (directory / "runner.rs").write_text(RUST)
        rustc = os.environ.get("RUSTC") or (RUSTC if RUSTC.is_file() else "rustc")
        compile_source(rustc, "--edition=2021", "-O", "runner.rs", "-o", output)
    else:
        raise ValueError(lang)
    return [str(output)]


# Python and Node consume the same JSON envelope. Native programs use NUL
# framing (valid inputs contain no NUL) to avoid a third-party JSON library.
# All timers cover solve and collection of answers, excluding serialization.
PYTHON = r"""
import sys, json, runpy, time
solve = runpy.run_path(sys.argv[1])['solve']
inputs = json.load(sys.stdin)
rows = []
start = time.monotonic()
for item in inputs:
    try:
        answer = solve(item)
        if not isinstance(answer, str):
            raise TypeError('solve must return a string')
        rows.append({'output':answer})
    except Exception as error:
        rows.append({'error':str(error)})
ms = round((time.monotonic() - start) * 1000, 2)
json.dump({'ms':ms, 'rows':rows}, sys.stdout)
"""

CPP = r"""
#include "solution.cpp"
#include <iostream>
#include <chrono>
#include <string>
#include <vector>
#include <utility>

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::vector<std::string> inputs;
    std::vector<std::pair<char, std::string>> rows;
    std::string line;
    while (std::getline(std::cin, line, '\0')) inputs.push_back(std::move(line));
    const auto start = std::chrono::steady_clock::now();
    for (const auto& x : inputs) {
        try { rows.emplace_back('+', solve(x)); }
        catch (const std::exception& e) { rows.emplace_back('-', e.what()); }
        catch (...) { rows.emplace_back('-', "unknown exception"); }
    }
    const auto end = std::chrono::steady_clock::now();
    const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count();
    std::cout << ns << '\0';
    for (const auto& row : rows) std::cout << row.first << row.second << '\0';
}
"""

RUST = r"""
mod submission {
    include!("solution.rs");
    pub(super) fn run(s: &str) -> String { solve(s) }
}
fn main() {
    use std::io::{Read, Write};
    let mut buffer = String::new();
    std::io::stdin().read_to_string(&mut buffer).unwrap();
    let inputs: Vec<_> = buffer.split_terminator('\0').collect();
    let start = std::time::Instant::now();
    let rows: Vec<_> = inputs.into_iter()
        .map(|s| std::panic::catch_unwind(|| submission::run(s))).collect();
    let ns = start.elapsed().as_nanos();
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    write!(out, "{}\0", ns).unwrap();
    for row in rows {
        match row {
            Ok(value) => write!(out, "+{}\0", value).unwrap(),
            Err(_) => write!(out, "-panic\0").unwrap(),
        }
    }
}
"""


def runner(language: str, command: list[str], directory: Path):
    def execute(path, inputs, timeout):
        native = language in ("rust", "cpp")
        if native:
            payload = "".join(item + "\0" for item in inputs)
        else:
            payload = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
        proc = subprocess.run(command, input=payload.encode(), capture_output=True, timeout=timeout,
                              cwd=directory)
        stderr = proc.stderr.decode(errors="replace")
        stdout = proc.stdout.decode(errors="replace")
        if native and not proc.returncode:
            nanos, *frames, last = stdout.split("\0")
            if last or len(frames) != len(inputs) or any(row[:1] not in ("+", "-") for row in frames):
                raise ValueError("Invalid output framing")
            rows = [{"output" if row[0] == "+" else "error": row[1:]} for row in frames]
            stdout = json.dumps({"ms": round(int(nanos) / 1_000_000, 2), "rows": rows})
        return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)
    return execute


