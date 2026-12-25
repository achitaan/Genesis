"""Builds that run while the author goes on (`genesis.py build --background`, then `genesis.py wait`).

Each build works on its own copy of the program and of its cases, in .NAME.builds beside the executable NAME, so later
edits cannot get into it. Its result is stored with a hash of that copy and counts for no other version. The
executable is removed when a build starts, and only the newest build puts one there.
"""
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cases
import modules

HERE = Path(__file__).resolve().parent
STALE = 3  # the status of wait() when the program is not the version that was built last


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def version(source):
    """What tells one version of a program from another: the contents of all its files."""
    paths = modules.files(source)
    if len(paths) == 1:
        return digest(source)
    return hashlib.sha256("".join(f"{p.relative_to(paths[0].parent)}\n{digest(p)}\n" for p in paths).encode()).hexdigest()


def copied(source, folder):
    """A copy of all files of a program in a folder, where they find each other. The path of the first one."""
    paths = modules.files(source)
    for p in paths:
        to = folder / p.relative_to(paths[0].parent)
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(p.read_bytes())
    return folder / Path(source).name


def home(out):
    out = Path(out).absolute()
    return out.with_name(f".{out.name}.builds")


class Locked:
    """Held while the newest build or the executable changes."""

    def __init__(self, folder):
        self.path = folder / "lock"

    def __enter__(self):
        self.f = open(self.path, "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *_):
        self.f.close()


def builds(folder):
    """The folders of the builds, the newest last."""
    return sorted((p for p in folder.iterdir() if p.name.isdigit()), key=lambda p: int(p.name)) if folder.is_dir() else []


def start(source, out, given, options, original=None):
    """Begin to build the program as it is now, and return without waiting. given: the cases for --check."""
    source, out, folder = Path(source), Path(out).absolute(), home(out)
    folder.mkdir(exist_ok=True)
    with Locked(folder):
        old = builds(folder)
        job = folder / str(int(old[-1].name) + 1 if old else 1)
        job.mkdir()
        copy = copied(source, job / "source")
        command = [sys.executable, str(HERE / "genesis.py"), "build", *options]
        for i, case in enumerate(given):
            cases.save(case, job / f"case{i}")
            command += ["--case", str(job / f"case{i}")]
        if original:
            command += ["--same-as", str(copied(original, job / "original"))]
        command += ["-o", str(job / "built"), copy.name]
        (job / "job.json").write_text(json.dumps({"hash": version(copy), "out": str(out), "at": time.strftime("%H:%M:%S"), "command": command}))
        out.unlink(missing_ok=True)
        # The lock belongs to the build until it ends, in whatever way.
        with open(job / "running", "w") as running:
            fcntl.flock(running, fcntl.LOCK_EX)
            subprocess.Popen([sys.executable, HERE / "background.py", job], pass_fds=[running.fileno()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return job


def work(job):
    """The process of one build."""
    d = json.loads((job / "job.json").read_text())
    r = subprocess.run(d["command"], cwd=job / "source", capture_output=True, text=True)
    built = job / "built"
    if r.returncode == 0 and not built.exists():
        r.returncode, r.stderr = 1, r.stderr + "the build left no program"
    program = digest(built) if r.returncode == 0 else None
    native = r.returncode == 0 and built.read_bytes()[:4] == b"\x7fELF"
    with Locked(job.parent):
        # Not over a newer build, whether it ran in the background or not.
        if program and builds(job.parent)[-1] == job and not Path(d["out"]).exists():
            built.replace(d["out"])
        new = job / "result.new"
        new.write_text(json.dumps({"hash": d["hash"], "program": program, "native": native, "status": r.returncode, "text": (r.stdout + r.stderr).strip()}))
        new.replace(job / "result.json")


def result(job):
    """Wait for a build. Its status and what it printed; a build that was stopped has failed."""
    with open(job / "running") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
    d = json.loads((job / "job.json").read_text())
    try:
        r = json.loads((job / "result.json").read_text())
    except FileNotFoundError:
        r = {"hash": d["hash"], "status": 1, "text": "the build was stopped before it had a result"}
    return {**r, "at": d["at"]}


def wait(source, out, earlier=False):
    """Print the results that nobody has seen yet, oldest first (of the older ones those that are not native), and return 0 only if the program as it is now is built.

    With earlier, the newest build is left alone, and the status tells whether all builds before it succeeded."""
    folder, status = home(out), 0
    jobs = builds(folder)
    if not jobs:
        print(f"{source}: no build was started in the background", file=sys.stderr)
        return STALE
    for job in jobs[:-1] if earlier else jobs:
        seen, last = job / "seen", job == jobs[-1]
        if seen.exists() and not last:
            continue
        r = result(job)
        seen.touch()
        this = r["hash"] == version(source)  # read after the wait, during which the program may have changed
        which = "" if this and last else f"the version of {r['at']}: "
        if r["status"] or last or not r.get("native", True):
            print(which + (r["text"] or f"{source}: built"), file=sys.stderr)
        if earlier:
            status = status or r["status"]
        elif last and not this:
            print(f"{source}: has changed since that build started, so this version is not built", file=sys.stderr)
            status = STALE
        elif last:
            status = r["status"]
            if not status and not (Path(out).exists() and digest(out) == r["program"]):
                print(f"{out}: is missing or comes from another build", file=sys.stderr)
                status = STALE
    with Locked(folder):
        for job in builds(folder)[:-1]:
            if (job / "seen").exists() and not (job / "built.input").exists():
                shutil.rmtree(job, ignore_errors=True)
    return status


if __name__ == "__main__":
    work(Path(sys.argv[1]))
