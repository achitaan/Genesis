#!/usr/bin/env python3
"""Simulate how the processors of a computer are shared by jobs.

Commands are read from stdin, results and errors are written to stdout.

Layout of this file:
    programs    reading program blocks
    machine     jobs, locks, boxes and what happens in a tick
    printing    show, chart, waits, things, report
    commands    checking fields and dispatching
"""
import re
import sys
from bisect import bisect_right
from collections import OrderedDict

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}")
NUMBER_RE = re.compile(r"[0-9]+")

OVER_STATES = ("ended", "failed", "killed")
CHART_WIDTH = 60


class CommandError(Exception):
    pass


# ---------------------------------------------------------------- field forms

def number_field(low, high):
    def convert(field):
        if not NUMBER_RE.fullmatch(field):
            return None
        digits = field.lstrip("0") or "0"
        if len(digits) > 9 or not low <= int(digits) <= high:
            return None
        return int(digits)
    return convert


def word_field(*choices):
    return lambda field: field if field in choices else None


def name_field(field):
    return field if NAME_RE.fullmatch(field) else None


JOB = number_field(1, 99999)
RANK = number_field(1, 9)
COUNT = number_field(1, 100000)

COMMAND_FORMS = {
    "processors": [number_field(1, 8)],
    "policy": [word_field("first", "turns", "rank")],
    "slice": [number_field(1, 100)],
    "lend": [word_field("on", "off")],
    "log": [word_field("on", "off")],
    "lock": [name_field],
    "box": [name_field, number_field(1, 1000), number_field(0, 1000)],
    "program": [name_field],
    "start": [name_field, RANK],
    "later": [number_field(0, 1000000), name_field, RANK],
    "kill": [JOB],
    "freeze": [JOB],
    "thaw": [JOB],
    "run": [COUNT],
    "until": [JOB, COUNT],
    "show": [],
    "chart": [number_field(1, CHART_WIDTH)],
    "waits": [],
    "things": [],
    "listing": [name_field],
    "report": [],
}

STEP_FORMS = {
    "work": [number_field(1, 10000)],
    "sleep": [number_field(1, 10000)],
    "lock": [name_field],
    "unlock": [name_field],
    "get": [name_field, number_field(1, 1000)],
    "put": [name_field, number_field(1, 1000)],
    "start": [name_field],
    "wait": [],
    "rank": [RANK],
    "repeat": [number_field(1, 100)],
    "again": [],
}


def convert_fields(forms, fields):
    if len(fields) != len(forms):
        raise CommandError("wrong number of fields")
    values = []
    for convert, field in zip(forms, fields):
        value = convert(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return values


# ---------------------------------------------------------------- programs

class Program:
    """A checked program.

    code holds tuples (word, argument...); "again" carries the index of its
    repeat.  Repeats without any other step inside are left out of the code,
    but not out of the listing."""

    def __init__(self, name, steps, programs):
        self.name = name
        self.listing = []
        self.code = []
        self.work = 0
        self.total_work = 0
        self._build(steps, programs)

    def _build(self, steps, programs):
        # One frame per open repeat: [times, code, work, total work]
        frames = [[1, [], 0, 0]]
        for word, args in steps:
            depth = len(frames) - 1 - (word == "again")
            self.listing.append("  " * (depth + 1) + " ".join([word] + [str(a) for a in args]))
            if word == "repeat":
                frames.append([args[0], [], 0, 0])
                continue
            frame = frames[-1]
            if word == "again":
                times, code, work, total = frames.pop()
                outer = frames[-1]
                outer[2] += times * work
                outer[3] += times * total
                if code:
                    start = len(outer[1])
                    outer[1].append(("repeat", times))
                    # Jump targets inside are relative to the start of the body.
                    for inner in code:
                        if inner[0] == "again":
                            inner = ("again", inner[1] + start + 1)
                        outer[1].append(inner)
                    outer[1].append(("again", start))
                continue
            frame[1].append((word,) + tuple(args))
            if word == "work":
                frame[2] += args[0]
                frame[3] += args[0]
            elif word == "start":
                frame[3] += programs[args[0]].total_work
        _, self.code, self.work, self.total_work = frames[0]


# ---------------------------------------------------------------- machine

class Lock:
    def __init__(self, name):
        self.name = name
        self.owner = None
        self.line = []


class Box:
    def __init__(self, name, size, content):
        self.name = name
        self.size = size
        self.content = content
        self.lines = {"get": [], "put": []}  # entries are (job, pieces)


class Job:
    def __init__(self, number, program, rank, parent, now):
        self.number = number
        self.program = program
        self.rank = rank
        self.parent = parent
        self.children = []
        self.live_children = 0
        self.state = None
        self.pc = 0
        self.loops = []
        self.work_left = 0
        self.locks = []
        self.waits_for = None  # ("lock", lock), ("box", box, "get"/"put"), ("jobs",)
        self.wake = None
        self.put_at = 0
        self.processor = None
        self.begin = now
        self.end = None
        # History of chart marks: from starts[i] on the mark is marks[i].
        self.starts = []
        self.marks = []
        self.totals = {"worked": 0, "ready": 0, "slept": 0, "waited": 0, "frozen": 0}

    @property
    def over(self):
        return self.state in OVER_STATES

    MARKS = {"ready": ".", "sleeping": "-", "waiting": "w", "frozen": "f",
             "ended": " ", "failed": " ", "killed": " "}
    CATEGORIES = {".": "ready", "-": "slept", "w": "waited", "f": "frozen"}

    @classmethod
    def category(cls, mark):
        if mark == " ":
            return None
        return cls.CATEGORIES.get(mark, "worked")

    def set_state(self, state, now):
        """Change the state; the mark of a tick is the one that holds last."""
        self.state = state
        mark = str(self.processor) if state == "running" else self.MARKS[state]
        if self.starts and self.starts[-1] == now:
            self.marks[-1] = mark
            return
        if self.starts:
            if self.marks[-1] == mark:
                return
            category = self.category(self.marks[-1])
            if category:
                self.totals[category] += now - self.starts[-1]
        self.starts.append(now)
        self.marks.append(mark)
        if len(self.starts) > 4 * CHART_WIDTH:
            keep = max(bisect_right(self.starts, now - CHART_WIDTH) - 1, 0)
            del self.starts[:keep]
            del self.marks[:keep]

    def totals_at(self, now):
        totals = dict(self.totals)
        category = self.category(self.marks[-1])
        if category:
            totals[category] += now - self.starts[-1]
        return totals

    def mark_at(self, tick):
        index = bisect_right(self.starts, tick) - 1
        return self.marks[index] if index >= 0 else " "


class Machine:
    def __init__(self):
        self.time = 0
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.logging = False
        self.processors = [None]  # the job on each processor, or None
        self.processor_ticks = [0] * 8
        self.locks = OrderedDict()
        self.boxes = OrderedDict()
        self.programs = OrderedDict()
        self.jobs = []
        self.queue = OrderedDict()  # ready jobs by number, in queue order
        self.planned = {}  # time -> [(program, rank)]
        self.sleepers = {}  # time -> set of jobs

    def log(self, message):
        if self.logging:
            print("%d: %s" % (self.time, message))

    # -- changes of state

    def new_job(self, program, rank, parent=None):
        job = Job(len(self.jobs) + 1, program, rank, parent, self.time)
        self.jobs.append(job)
        if parent:
            parent.children.append(job)
            parent.live_children += 1
        self.make_ready(job)
        return job

    def make_ready(self, job):
        job.waits_for = None
        job.set_state("ready", self.time)
        self.queue[job.number] = job

    def leave_processor(self, job):
        if job.processor is not None:
            self.processors[job.processor - 1] = None
            job.processor = None

    def put_on(self, number, job):
        del self.queue[job.number]
        self.processors[number - 1] = job
        job.processor = number
        job.put_at = self.time
        job.set_state("running", self.time)
        self.log("job %d on processor %d" % (job.number, number))

    def block(self, job, waits_for, message):
        self.leave_processor(job)
        job.waits_for = waits_for
        job.set_state("waiting", self.time)
        self.log("job %d waits for %s" % (job.number, message))

    def release(self, lock):
        lock.owner.locks.remove(lock)
        lock.owner = None
        if lock.line:
            job = lock.line.pop(0)
            lock.owner = job
            job.locks.append(lock)
            self.make_ready(job)

    def serve(self, box):
        """Let the jobs in the lines of a box go on as long as possible."""
        gets, puts = box.lines["get"], box.lines["put"]
        while True:
            if gets and gets[0][1] <= box.content:
                job, pieces = gets.pop(0)
                box.content -= pieces
            elif puts and puts[0][1] <= box.size - box.content:
                job, pieces = puts.pop(0)
                box.content += pieces
            else:
                return
            self.make_ready(job)

    def finish(self, job, state):
        job.end = self.time
        job.waits_for = None
        job.set_state(state, self.time)
        for lock in list(job.locks):
            self.release(lock)
        parent = job.parent
        if parent:
            parent.live_children -= 1
            if parent.live_children == 0 and parent.waits_for == ("jobs",):
                self.make_ready(parent)

    def kill(self, job):
        waits_for = job.waits_for
        self.leave_processor(job)
        self.queue.pop(job.number, None)
        if job.wake is not None:
            self.sleepers.get(job.wake, set()).discard(job)
            job.wake = None
        box = None
        if waits_for and waits_for[0] == "lock":
            waits_for[1].line.remove(job)
        elif waits_for and waits_for[0] == "box":
            box, side = waits_for[1], waits_for[2]
            box.lines[side] = [e for e in box.lines[side] if e[0] is not job]
        job.waits_for = None
        job.set_state("killed", self.time)
        if box:
            self.serve(box)
        self.finish(job, "killed")

    def freeze(self, job):
        self.leave_processor(job)
        self.queue.pop(job.number, None)
        job.set_state("frozen", self.time)

    def set_processors(self, count):
        for job in self.processors[count:]:
            if job:
                job.processor = None
                self.make_ready(job)
        self.processors = self.processors[:count]
        self.processors += [None] * (count - len(self.processors))

    # -- ranks

    def rank_that_counts(self, job):
        if not self.lend:
            return job.rank
        best = job.rank
        pending = [job]
        while pending:
            for lock in pending.pop().locks:
                for waiter in lock.line:
                    best = max(best, waiter.rank)
                    pending.append(waiter)
        return best

    def next_job(self):
        if self.policy == "rank":
            # max keeps the first of equal ones, which is first in the queue.
            return max(self.queue.values(), key=self.rank_that_counts)
        return next(iter(self.queue.values()))

    # -- one tick

    def tick(self):
        now = self.time
        for program, rank in self.planned.pop(now, ()):
            job = self.new_job(program, rank)
            self.log("job %d is %s" % (job.number, program.name))
        for job in sorted(self.sleepers.pop(now, ()), key=lambda j: j.number):
            job.wake = None
            self.make_ready(job)
        if self.policy == "turns":
            self.take_turns()
        elif self.policy == "rank":
            self.preempt_by_rank()
        for number in range(1, len(self.processors) + 1):
            self.run_processor(number)
        self.time = now + 1
        for index, job in enumerate(self.processors):
            if job:
                job.work_left -= 1
                self.processor_ticks[index] += 1

    def take_turns(self):
        if not self.queue:
            return
        for job in list(self.processors):
            if job and self.time - job.put_at >= self.slice:
                self.leave_processor(job)
                self.make_ready(job)

    def preempt_by_rank(self):
        while self.queue and all(self.processors):
            candidate = self.next_job()
            # Among the lowest, the one on the highest processor.
            lowest = min(reversed(self.processors), key=self.rank_that_counts)
            if self.rank_that_counts(candidate) <= self.rank_that_counts(lowest):
                return
            number = lowest.processor
            self.leave_processor(lowest)
            self.make_ready(lowest)
            self.put_on(number, candidate)

    def run_processor(self, number):
        while True:
            job = self.processors[number - 1]
            if job is None:
                if not self.queue:
                    return
                job = self.next_job()
                self.put_on(number, job)
            self.do_steps(job)
            if self.processors[number - 1] is job:
                return

    def do_steps(self, job):
        """Do steps until the job has work to do or is not running any more."""
        code = job.program.code
        while job.state == "running" and job.work_left == 0:
            if job.pc == len(code):
                self.leave_processor(job)
                self.log("job %d ends" % job.number)
                self.finish(job, "ended")
                return
            step = code[job.pc]
            job.pc += 1
            getattr(self, "step_" + step[0])(job, *step[1:])

    def step_work(self, job, ticks):
        job.work_left = ticks

    def step_sleep(self, job, ticks):
        self.leave_processor(job)
        job.wake = self.time + ticks
        job.set_state("sleeping", self.time)
        self.sleepers.setdefault(job.wake, set()).add(job)
        self.log("job %d sleeps until %d" % (job.number, job.wake))

    def fail(self, job, reason):
        self.leave_processor(job)
        self.log("job %d fails: %s" % (job.number, reason))
        self.finish(job, "failed")

    def step_lock(self, job, name):
        lock = self.locks[name]
        if lock.owner is None:
            lock.owner = job
            job.locks.append(lock)
        elif lock.owner is job:
            self.fail(job, "has lock %s already" % name)
        else:
            lock.line.append(job)
            self.block(job, ("lock", lock), "lock " + name)

    def step_unlock(self, job, name):
        lock = self.locks[name]
        if lock.owner is job:
            self.release(lock)
        else:
            self.fail(job, "does not have lock " + name)

    def step_get(self, job, name, pieces):
        self.use_box(job, self.boxes[name], "get", pieces)

    def step_put(self, job, name, pieces):
        self.use_box(job, self.boxes[name], "put", pieces)

    def use_box(self, job, box, side, pieces):
        available = box.content if side == "get" else box.size - box.content
        if box.lines[side] or available < pieces:
            box.lines[side].append((job, pieces))
            self.block(job, ("box", box, side), "box " + box.name)
            return
        box.content += pieces if side == "put" else -pieces
        self.serve(box)

    def step_start(self, job, name):
        child = self.new_job(self.programs[name], job.rank, job)
        self.log("job %d starts job %d (%s)" % (job.number, child.number, name))

    def step_wait(self, job):
        if job.live_children:
            self.block(job, ("jobs",), "its jobs")

    def step_rank(self, job, rank):
        job.rank = rank

    def step_repeat(self, job, times):
        job.loops.append(times)

    def step_again(self, job, start):
        job.loops[-1] -= 1
        if job.loops[-1]:
            job.pc = start + 1
        else:
            job.loops.pop()


# ---------------------------------------------------------------- printing

def numbers(jobs):
    return ", ".join(str(j.number) for j in jobs)


def show(machine):
    print("time %d, %s" % (machine.time, machine.policy))
    for number, job in enumerate(machine.processors, 1):
        if job:
            print("processor %d: job %d (%s), %d left"
                  % (number, job.number, job.program.name, job.work_left))
        else:
            print("processor %d: free" % number)
    if machine.queue:
        print("ready: " + numbers(machine.queue.values()))
    by_state = {}
    for job in machine.jobs:
        by_state.setdefault(job.state, []).append(job)
    if "sleeping" in by_state:
        print("sleeping: " + ", ".join(
            "%d until %d" % (j.number, j.wake) for j in by_state["sleeping"]))
    if "waiting" in by_state:
        items = []
        for job in by_state["waiting"]:
            kind = job.waits_for[0]
            what = "its jobs" if kind == "jobs" else "%s %s" % (kind, job.waits_for[1].name)
            items.append("%d for %s" % (job.number, what))
        print("waiting: " + ", ".join(items))
    if "frozen" in by_state:
        print("frozen: " + numbers(by_state["frozen"]))


def chart(machine, width):
    if machine.time == 0:
        raise CommandError("no ticks yet")
    last = machine.time - 1
    first = max(0, machine.time - width)
    rows = []
    for job in machine.jobs:
        if job.end is not None and job.end < first:
            continue
        marks = "".join(job.mark_at(t) for t in range(first, last + 1))
        if marks.strip():
            rows.append(("%d %s" % (job.number, job.program.name), marks))
    print("ticks %d to %d" % (first, last))
    if not rows:
        print("no jobs")
        return
    size = max(len(label) for label, _ in rows)
    for label, marks in rows:
        print("%s |%s|" % (label.ljust(size), marks))


def waited_for(job):
    """The jobs that a waiting job waits for directly."""
    if job.state != "waiting":
        return []
    kind = job.waits_for[0]
    if kind == "lock":
        return [job.waits_for[1].owner]
    if kind == "jobs":
        return [child for child in job.children if not child.over]
    return []


def jobs_in_circles(jobs):
    """Jobs that wait for themselves: Tarjan's components, without recursion."""
    index, low, on_stack, stack, result = {}, {}, set(), [], []

    def visit(job):
        index[job] = low[job] = len(index)
        stack.append(job)
        on_stack.add(job)
        return (job, iter(waited_for(job)))

    for root in jobs:
        if root in index:
            continue
        path = [visit(root)]
        while path:
            job, targets = path[-1]
            for target in targets:
                if target not in index:
                    path.append(visit(target))
                    break
                if target in on_stack:
                    low[job] = min(low[job], index[target])
            else:
                path.pop()
                if path:
                    parent = path[-1][0]
                    low[parent] = min(low[parent], low[job])
                if low[job] == index[job]:
                    component = []
                    while not component or component[-1] is not job:
                        component.append(stack.pop())
                        on_stack.discard(component[-1])
                    if len(component) > 1:
                        result.extend(component)
    return sorted(result, key=lambda j: j.number)


def waits(machine):
    waiting = [j for j in machine.jobs if j.state == "waiting"]
    if not waiting:
        print("no job waits")
        return
    for job in waiting:
        kind = job.waits_for[0]
        if kind == "lock":
            lock = job.waits_for[1]
            what = "lock %s of job %d" % (lock.name, lock.owner.number)
        elif kind == "box":
            _, box, side = job.waits_for
            pieces = next(n for j, n in box.lines[side] if j is job)
            what = "box %s to %s %d" % (box.name, side, pieces)
        else:
            what = "jobs " + numbers(waited_for(job))
        print("job %d waits for %s" % (job.number, what))
    circle = jobs_in_circles(waiting)
    if circle:
        print("in a circle: " + numbers(circle))


def things(machine):
    if not machine.locks and not machine.boxes:
        print("no locks or boxes")
    for lock in machine.locks.values():
        text = "job %d" % lock.owner.number if lock.owner else "free"
        if lock.line:
            text += ", then " + numbers(lock.line)
        print("lock %s: %s" % (lock.name, text))
    for box in machine.boxes.values():
        text = "box %s: %d of %d" % (box.name, box.content, box.size)
        for side in ("get", "put"):
            if box.lines[side]:
                text += ", to %s: %s" % (side, ", ".join(
                    "%d (%d)" % (j.number, n) for j, n in box.lines[side]))
        print(text)


def report(machine):
    now = machine.time
    over = sum(1 for j in machine.jobs if j.over)
    print("time %d, %d jobs, %d over" % (now, len(machine.jobs), over))
    for job in machine.jobs:
        state = job.state if not job.over else "%s at %d" % (job.state, job.end)
        totals = job.totals_at(now)
        print("job %d %s: %s, from %d, rank %d, worked %d, ready %d, slept %d, "
              "waited %d, frozen %d"
              % (job.number, job.program.name, state, job.begin, job.rank,
                 totals["worked"], totals["ready"], totals["slept"],
                 totals["waited"], totals["frozen"]))
    for index in range(len(machine.processors)):
        ticks = machine.processor_ticks[index]
        print("processor %d: %d ticks, %d%%"
              % (index + 1, ticks, ticks * 100 // now if now else 0))
    by_program = {name: [] for name in machine.programs}
    for job in machine.jobs:
        by_program[job.program.name].append(job)
    for name, jobs in by_program.items():
        times = [j.end - j.begin for j in jobs if j.state == "ended"]
        mean = str(sum(times) // len(times)) if times else "-"
        print("program %s: %d jobs, %d ended, mean time %s"
              % (name, len(jobs), len(times), mean))


# ---------------------------------------------------------------- commands

class Interpreter:
    def __init__(self, source):
        self.lines = [(number, text) for number, text in enumerate(source.split("\n"), 1)
                      if text.strip(" ") and not text.lstrip(" ").startswith("#")]
        self.position = 0
        self.machine = Machine()

    @staticmethod
    def error(number, message):
        print("line %d: %s" % (number, message))

    def run(self):
        while self.position < len(self.lines):
            number, text = self.lines[self.position]
            self.position += 1
            command, *fields = text.split()
            if command not in COMMAND_FORMS:
                self.error(number, "unknown command " + command)
                continue
            block, ended = None, True
            if command == "program":
                block, ended = self.take_block()
            try:
                values = convert_fields(COMMAND_FORMS[command], fields)
                if command == "program":
                    self.add_program(values[0], block, ended)
                else:
                    getattr(self, "command_" + command)(*values)
            except CommandError as error:
                self.error(number, str(error))

    def take_block(self):
        block = []
        while self.position < len(self.lines):
            number, text = self.lines[self.position]
            self.position += 1
            if text.strip(" ") == "end":
                return block, True
            block.append((number, text))
        return block, False

    def add_program(self, name, block, ended):
        machine = self.machine
        if not ended:
            raise CommandError("program without end")
        if name in machine.programs:
            raise CommandError("program %s is there already" % name)
        if not block:
            raise CommandError("program has no steps")
        steps, errors, repeats = [], [], []
        for number, text in block:
            word, *fields = text.split()
            try:
                if word not in STEP_FORMS:
                    raise CommandError("unknown step " + word)
                if word == "repeat":
                    repeats.append(number)  # counts even if it is wrong
                args = convert_fields(STEP_FORMS[word], fields)
                self.check_step(word, args, repeats)
                steps.append((word, args))
            except CommandError as error:
                errors.append((number, str(error)))
        errors += [(number, "repeat without again") for number in repeats]
        if errors:
            for number, message in errors:
                self.error(number, message)
            return
        machine.programs[name] = Program(name, steps, machine.programs)

    def check_step(self, word, args, repeats):
        machine = self.machine
        if word in ("lock", "unlock") and args[0] not in machine.locks:
            raise CommandError("no lock " + args[0])
        if word in ("get", "put"):
            box = machine.boxes.get(args[0])
            if box is None:
                raise CommandError("no box " + args[0])
            if args[1] > box.size:
                raise CommandError("box %s holds only %d" % (box.name, box.size))
        if word == "start" and args[0] not in machine.programs:
            raise CommandError("no program " + args[0])
        if word == "again":
            if not repeats:
                raise CommandError("again without repeat")
            repeats.pop()

    def program(self, name):
        if name not in self.machine.programs:
            raise CommandError("no program " + name)
        return self.machine.programs[name]

    def job(self, number):
        if number > len(self.machine.jobs):
            raise CommandError("no job %d" % number)
        return self.machine.jobs[number - 1]

    @staticmethod
    def refuse(job):
        raise CommandError("job %d is %s" % (job.number, job.state))

    def command_processors(self, count):
        self.machine.set_processors(count)

    def command_policy(self, word):
        self.machine.policy = word

    def command_slice(self, ticks):
        self.machine.slice = ticks

    def command_lend(self, word):
        self.machine.lend = word == "on"

    def command_log(self, word):
        self.machine.logging = word == "on"

    def command_lock(self, name):
        if name in self.machine.locks:
            raise CommandError("lock %s is there already" % name)
        self.machine.locks[name] = Lock(name)

    def command_box(self, name, size, content):
        if name in self.machine.boxes:
            raise CommandError("box %s is there already" % name)
        if content > size:
            raise CommandError("box %s holds only %d" % (name, size))
        self.machine.boxes[name] = Box(name, size, content)

    def command_start(self, name, rank):
        job = self.machine.new_job(self.program(name), rank)
        print("job %d is %s" % (job.number, name))

    def command_later(self, time, name, rank):
        program = self.program(name)
        if time < self.machine.time:
            raise CommandError("time %d is over" % time)
        self.machine.planned.setdefault(time, []).append((program, rank))

    def command_kill(self, number):
        job = self.job(number)
        if job.over:
            self.refuse(job)
        self.machine.kill(job)

    def command_freeze(self, number):
        job = self.job(number)
        if job.state not in ("ready", "running"):
            self.refuse(job)
        self.machine.freeze(job)

    def command_thaw(self, number):
        job = self.job(number)
        if job.state != "frozen":
            self.refuse(job)
        self.machine.make_ready(job)

    def command_run(self, ticks):
        for _ in range(ticks):
            self.machine.tick()

    def command_until(self, number, ticks):
        job = self.job(number)
        if job.over:
            self.refuse(job)
        for _ in range(ticks):
            self.machine.tick()
            if job.over:
                print("job %d %s at %d" % (number, job.state, job.end))
                return
        print("job %d is %s at %d" % (number, job.state, self.machine.time))

    def command_show(self):
        show(self.machine)

    def command_chart(self, width):
        chart(self.machine, width)

    def command_waits(self):
        waits(self.machine)

    def command_things(self):
        things(self.machine)

    def command_listing(self, name):
        program = self.program(name)
        print("program " + name)
        for line in program.listing:
            print(line)
        print("end")
        print("work %d, with its jobs %d" % (program.work, program.total_work))

    def command_report(self):
        report(self.machine)


def main():
    Interpreter(sys.stdin.read()).run()


if __name__ == "__main__":
    main()
