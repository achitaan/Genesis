#!/usr/bin/env python3
"""Simulate how the processors of a computer are shared by jobs.

Sections: field checks, programs, jobs and resources, the machine (the
simulation itself), printing commands, and the command interpreter.
"""
import re
import sys
from collections import deque

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
OVER = ("ended", "failed", "killed")
MARKS = {"ready": ".", "sleeping": "-", "waiting": "w", "frozen": "f"}
CHART_MAX = 60


class Error(Exception):
    """An error message without its line number."""


# ------------------------------------------------------------- field checks

def number(low, high):
    def check(field):
        if not re.match(r"[0-9]+\Z", field) or not low <= int(field) <= high:
            raise Error("bad field " + field)
        return int(field)
    return check


def name(field):
    if not NAME_RE.match(field):
        raise Error("bad field " + field)
    return field


def one_of(*words):
    def check(field):
        if field not in words:
            raise Error("bad field " + field)
        return field
    return check


def parse_fields(fields, checks):
    if len(fields) != len(checks):
        raise Error("wrong number of fields")
    return [check(field) for check, field in zip(checks, fields)]


JOB = number(1, 99999)
RANK = number(1, 9)

COMMAND_FIELDS = {
    "processors": [number(1, 8)],
    "policy": [one_of("first", "turns", "rank")],
    "slice": [number(1, 100)],
    "lend": [one_of("on", "off")],
    "log": [one_of("on", "off")],
    "lock": [name],
    "box": [name, number(1, 1000), number(0, 1000)],
    "program": [name],
    "start": [name, RANK],
    "later": [number(0, 1000000), name, RANK],
    "kill": [JOB],
    "freeze": [JOB],
    "thaw": [JOB],
    "run": [number(1, 100000)],
    "until": [JOB, number(1, 100000)],
    "show": [],
    "chart": [number(1, CHART_MAX)],
    "waits": [],
    "things": [],
    "listing": [name],
    "report": [],
}

STEP_FIELDS = {
    "work": [number(1, 10000)],
    "sleep": [number(1, 10000)],
    "lock": [name],
    "unlock": [name],
    "get": [name, number(1, 1000)],
    "put": [name, number(1, 1000)],
    "start": [name],
    "wait": [],
    "rank": [RANK],
    "repeat": [number(1, 100)],
    "again": [],
}


# ----------------------------------------------------------------- programs

class Program:
    """A list of steps (word, args) and the same steps as a tree."""

    def __init__(self, program_name, steps, programs):
        self.name = program_name
        self.steps = steps
        self.tree = []
        stack = [self.tree]
        counts = []
        totals = [[0, 0]]  # own work, work with jobs, per open repeat
        for word, args in steps:
            if word == "repeat":
                counts.append(args[0])
                stack.append([])
                totals.append([0, 0])
            elif word == "again":
                body = stack.pop()
                count = counts.pop()
                own, with_jobs = totals.pop()
                totals[-1][0] += count * own
                totals[-1][1] += count * with_jobs
                if body:  # empty loops do nothing
                    stack[-1].append(("repeat", (count, body)))
            else:
                stack[-1].append((word, args))
                if word == "work":
                    totals[-1][0] += args[0]
                    totals[-1][1] += args[0]
                elif word == "start":
                    totals[-1][1] += programs[args[0]].total_work
        self.work, self.total_work = totals[0]


class Cursor:
    """The position of a job in its program."""

    def __init__(self, program):
        self.stack = [[program.tree, 0, 1]]  # body, index, rounds left

    def next_step(self):
        while self.stack:
            frame = self.stack[-1]
            body, index, rounds = frame
            if index == len(body):
                if rounds > 1:
                    frame[1], frame[2] = 0, rounds - 1
                else:
                    self.stack.pop()
                continue
            frame[1] += 1
            word, args = body[index]
            if word != "repeat":
                return word, args
            self.stack.append([args[1], 0, args[0]])
        return None


# ------------------------------------------------------- jobs and resources

class Job:
    def __init__(self, job_number, program, rank, parent, time):
        self.number = job_number
        self.program = program
        self.cursor = Cursor(program)
        self.rank = rank
        self.parent = parent
        self.children = []
        self.open_children = 0
        self.state = "ready"
        self.processor = None
        self.work_left = 0
        self.on_processor = 0  # ticks since put on its processor
        self.locks = []
        self.waits_for = None  # ("lock", L), ("box", B, side, n), ("jobs",)
        self.wake = 0
        self.began = time
        self.over_at = None
        self.ticks = dict.fromkeys(("running",) + tuple(MARKS), 0)

    @property
    def over(self):
        return self.state in OVER


class Lock:
    def __init__(self, lock_name):
        self.name = lock_name
        self.holder = None
        self.line = []


class Box:
    def __init__(self, box_name, size, content):
        self.name = box_name
        self.size = size
        self.content = content
        self.lines = {"get": [], "put": []}  # of (job, pieces)


# ------------------------------------------------------------------ machine

class Machine:
    def __init__(self, output):
        self.output = output
        self.time = 0
        self.processors = [None]
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.logging = False
        self.locks = {}
        self.boxes = {}
        self.programs = {}
        self.jobs = []
        self.alive = {}  # number -> job, in order of numbers
        self.queue = []
        self.planned = {}  # time -> [(program, rank)]
        self.history = deque(maxlen=CHART_MAX)  # {job number: mark}
        self.busy = [0] * 8

    def log(self, message):
        if self.logging:
            self.output.append("%d: %s" % (self.time, message))

    # --- states

    def new_job(self, program, rank, parent=None):
        job = Job(len(self.jobs) + 1, program, rank, parent, self.time)
        self.jobs.append(job)
        self.alive[job.number] = job
        if parent:
            parent.children.append(job)
            parent.open_children += 1
        self.queue.append(job)
        return job

    def make_ready(self, job):
        job.state = "ready"
        job.waits_for = None
        self.queue.append(job)

    def leave_processor(self, job):
        self.processors[job.processor] = None
        job.processor = None

    def put_on(self, job, index):
        self.queue.remove(job)
        self.processors[index] = job
        job.processor = index
        job.state = "running"
        job.on_processor = 0
        self.log("job %d on processor %d" % (job.number, index + 1))

    def counting_rank(self, job):
        if not self.lend:
            return job.rank
        best = job.rank
        seen = {job}
        todo = [job]
        while todo:
            for lock in todo.pop().locks:
                for waiter in lock.line:
                    if waiter not in seen:
                        seen.add(waiter)
                        todo.append(waiter)
                        best = max(best, waiter.rank)
        return best

    def next_job(self):
        if not self.queue:
            return None
        if self.policy == "rank":
            return max(self.queue, key=self.counting_rank)  # first of best
        return self.queue[0]

    # --- locks and boxes

    def release(self, lock):
        lock.holder.locks.remove(lock)
        lock.holder = None
        if lock.line:
            job = lock.line.pop(0)
            lock.holder = job
            job.locks.append(lock)
            self.make_ready(job)

    def settle(self, box):
        gets, puts = box.lines["get"], box.lines["put"]
        while True:
            if gets and box.content >= gets[0][1]:
                job, pieces = gets.pop(0)
                box.content -= pieces
            elif puts and box.content + puts[0][1] <= box.size:
                job, pieces = puts.pop(0)
                box.content += pieces
            else:
                return
            self.make_ready(job)

    def finish(self, job, state):
        """Do what has to be done for a job that is over."""
        job.state = state
        job.over_at = self.time
        job.waits_for = None
        del self.alive[job.number]
        for lock in list(job.locks):
            self.release(lock)
        parent = job.parent
        if parent:
            parent.open_children -= 1
            if (parent.open_children == 0 and parent.state == "waiting"
                    and parent.waits_for == ("jobs",)):
                self.make_ready(parent)

    def kill(self, job):
        box = None
        if job.waits_for and job.waits_for[0] == "lock":
            job.waits_for[1].line.remove(job)
        elif job.waits_for and job.waits_for[0] == "box":
            _, box, side, pieces = job.waits_for
            box.lines[side].remove((job, pieces))
        elif job.state == "ready":
            self.queue.remove(job)
        elif job.state == "running":
            self.leave_processor(job)
        job.state = "killed"
        if box:
            self.settle(box)
        self.finish(job, "killed")

    # --- steps

    def block(self, job, state):
        self.leave_processor(job)
        job.state = state

    def wait_for(self, job, what, text):
        self.block(job, "waiting")
        job.waits_for = what
        self.log("job %d waits for %s" % (job.number, text))

    def fail(self, job, reason):
        self.log("job %d fails: %s" % (job.number, reason))
        self.leave_processor(job)
        self.finish(job, "failed")

    def do_step(self, job):
        step = job.cursor.next_step()
        if step is None:
            self.log("job %d ends" % job.number)
            self.leave_processor(job)
            self.finish(job, "ended")
            return
        word, args = step
        if word == "work":
            job.work_left = args[0]
        elif word == "sleep":
            self.block(job, "sleeping")
            job.wake = self.time + args[0]
            self.log("job %d sleeps until %d" % (job.number, job.wake))
        elif word == "lock":
            self.take_lock(job, self.locks[args[0]])
        elif word == "unlock":
            lock = self.locks[args[0]]
            if lock.holder is job:
                self.release(lock)
            else:
                self.fail(job, "does not have lock " + lock.name)
        elif word in ("get", "put"):
            self.use_box(job, self.boxes[args[0]], word, args[1])
        elif word == "start":
            child = self.new_job(self.programs[args[0]], job.rank, job)
            self.log("job %d starts job %d (%s)"
                     % (job.number, child.number, args[0]))
        elif word == "wait":
            if job.open_children:
                self.wait_for(job, ("jobs",), "its jobs")
        else:
            job.rank = args[0]

    def take_lock(self, job, lock):
        if lock.holder is None:
            lock.holder = job
            job.locks.append(lock)
        elif lock.holder is job:
            self.fail(job, "has lock %s already" % lock.name)
        else:
            lock.line.append(job)
            self.wait_for(job, ("lock", lock), "lock " + lock.name)

    def use_box(self, job, box, side, pieces):
        if side == "get":
            possible = box.content >= pieces
            change = -pieces
        else:
            possible = box.content + pieces <= box.size
            change = pieces
        if box.lines[side] or not possible:
            box.lines[side].append((job, pieces))
            self.wait_for(job, ("box", box, side, pieces), "box " + box.name)
        else:
            box.content += change
            self.settle(box)

    # --- time

    def tick(self):
        for program, rank in self.planned.pop(self.time, ()):
            job = self.new_job(program, rank)
            self.log("job %d is %s" % (job.number, program.name))
        for job in self.alive.values():
            if job.state == "sleeping" and job.wake == self.time:
                self.make_ready(job)
        self.preempt()
        for index in range(len(self.processors)):
            self.serve(index)
        self.record()
        self.time += 1
        for index, job in enumerate(self.processors):
            if job:
                job.work_left -= 1
                job.on_processor += 1
                self.busy[index] += 1

    def preempt(self):
        if self.policy == "turns" and self.queue:
            for job in list(self.processors):
                if job and job.on_processor >= self.slice:
                    self.leave_processor(job)
                    self.make_ready(job)
        elif self.policy == "rank":
            while self.queue and all(self.processors):
                candidate = self.next_job()
                lowest = min(reversed(self.processors), key=self.counting_rank)
                if self.counting_rank(candidate) <= self.counting_rank(lowest):
                    return
                index = lowest.processor
                self.leave_processor(lowest)
                self.make_ready(lowest)
                self.put_on(candidate, index)

    def serve(self, index):
        while True:
            job = self.processors[index]
            if job is None:
                job = self.next_job()
                if job is None:
                    return
                self.put_on(job, index)
            while self.processors[index] is job:
                if job.work_left > 0:
                    return
                self.do_step(job)

    def record(self):
        marks = {}
        for job in self.alive.values():
            job.ticks[job.state] += 1
            if job.state == "running":
                marks[job.number] = str(job.processor + 1)
            else:
                marks[job.number] = MARKS[job.state]
        self.history.append(marks)

    def set_processors(self, count):
        for job in self.processors[count:]:
            if job:
                self.leave_processor(job)
                self.make_ready(job)
        self.processors = (self.processors + [None] * count)[:count]


# ----------------------------------------------------------------- printing

def numbers(jobs):
    return ", ".join(str(job.number) for job in jobs)


def show(machine):
    out = machine.output
    out.append("time %d, %s" % (machine.time, machine.policy))
    for index, job in enumerate(machine.processors, 1):
        if job:
            out.append("processor %d: job %d (%s), %d left"
                       % (index, job.number, job.program.name, job.work_left))
        else:
            out.append("processor %d: free" % index)
    if machine.queue:
        out.append("ready: " + numbers(machine.queue))
    by_state = {"sleeping": [], "waiting": [], "frozen": []}
    for job in machine.alive.values():
        if job.state == "sleeping":
            by_state["sleeping"].append("%d until %d" % (job.number, job.wake))
        elif job.state == "waiting":
            what = job.waits_for
            text = ("its jobs" if what[0] == "jobs"
                    else "%s %s" % (what[0], what[1].name))
            by_state["waiting"].append("%d for %s" % (job.number, text))
        elif job.state == "frozen":
            by_state["frozen"].append(str(job.number))
    for state, entries in by_state.items():
        if entries:
            out.append("%s: %s" % (state, ", ".join(entries)))


def chart(machine, count):
    if machine.time == 0:
        raise Error("no ticks yet")
    columns = list(machine.history)[-count:]
    first = machine.time - len(columns)
    machine.output.append("ticks %d to %d" % (first, machine.time - 1))
    present = sorted(set().union(*columns))
    if not present:
        machine.output.append("no jobs")
        return
    labels = ["%d %s" % (n, machine.jobs[n - 1].program.name) for n in present]
    width = max(map(len, labels))
    for label, job_number in zip(labels, present):
        marks = "".join(column.get(job_number, " ") for column in columns)
        machine.output.append("%s |%s|" % (label.ljust(width), marks))


def waited_for(job):
    """The jobs that a waiting job waits for directly."""
    if job.state != "waiting":
        return []
    if job.waits_for[0] == "lock":
        return [job.waits_for[1].holder]
    if job.waits_for[0] == "jobs":
        return [child for child in job.children if not child.over]
    return []


def in_circle(job):
    seen = set()
    todo = list(waited_for(job))
    while todo:
        other = todo.pop()
        if other is job:
            return True
        if other not in seen:
            seen.add(other)
            todo.extend(waited_for(other))
    return False


def waits(machine):
    waiting = [j for j in machine.alive.values() if j.state == "waiting"]
    for job in waiting:
        what = job.waits_for
        if what[0] == "lock":
            text = "lock %s of job %d" % (what[1].name, what[1].holder.number)
        elif what[0] == "box":
            text = "box %s to %s %d" % (what[1].name, what[2], what[3])
        else:
            text = "jobs " + numbers(waited_for(job))
        machine.output.append("job %d waits for %s" % (job.number, text))
    circle = [job for job in waiting if in_circle(job)]
    if circle:
        machine.output.append("in a circle: " + numbers(circle))
    if not waiting:
        machine.output.append("no job waits")


def things(machine):
    for lock in machine.locks.values():
        if lock.holder is None:
            text = "free"
        else:
            text = "job %d" % lock.holder.number
            if lock.line:
                text += ", then " + numbers(lock.line)
        machine.output.append("lock %s: %s" % (lock.name, text))
    for box in machine.boxes.values():
        text = "box %s: %d of %d" % (box.name, box.content, box.size)
        for side, line in box.lines.items():
            if line:
                text += ", to %s: %s" % (side, ", ".join(
                    "%d (%d)" % (job.number, n) for job, n in line))
        machine.output.append(text)
    if not machine.locks and not machine.boxes:
        machine.output.append("no locks or boxes")


def listing(machine, program):
    machine.output.append("program " + program.name)
    depth = 1
    for word, args in program.steps:
        if word == "again":
            depth -= 1
        machine.output.append("  " * depth + " ".join([word, *map(str, args)]))
        if word == "repeat":
            depth += 1
    machine.output.append("end")
    machine.output.append("work %d, with its jobs %d"
                          % (program.work, program.total_work))


def report(machine):
    out = machine.output
    over = sum(job.over for job in machine.jobs)
    out.append("time %d, %d jobs, %d over"
               % (machine.time, len(machine.jobs), over))
    for job in machine.jobs:
        state = job.state
        if job.over:
            state += " at %d" % job.over_at
        ticks = job.ticks
        out.append(
            "job %d %s: %s, from %d, rank %d, worked %d, ready %d, slept %d, "
            "waited %d, frozen %d"
            % (job.number, job.program.name, state, job.began, job.rank,
               ticks["running"], ticks["ready"], ticks["sleeping"],
               ticks["waiting"], ticks["frozen"]))
    for index in range(len(machine.processors)):
        busy = machine.busy[index]
        share = busy * 100 // machine.time if machine.time else 0
        out.append("processor %d: %d ticks, %d%%" % (index + 1, busy, share))
    for program in machine.programs.values():
        mine = [job for job in machine.jobs if job.program is program]
        times = [j.over_at - j.began for j in mine if j.state == "ended"]
        mean = sum(times) // len(times) if times else "-"
        out.append("program %s: %d jobs, %d ended, mean time %s"
                   % (program.name, len(mine), len(times), mean))


# -------------------------------------------------------------- interpreter

class Interpreter:
    def __init__(self):
        self.output = []
        self.machine = Machine(self.output)

    def error(self, line_number, message):
        self.output.append("line %d: %s" % (line_number, message))

    def run(self, source):
        lines = iter([
            (n, text.split()) for n, text
            in enumerate(source.split("\n"), 1)
            if text.strip() and not text.strip().startswith("#")
        ])
        for line_number, words in lines:
            command, fields = words[0], words[1:]
            block, ended = [], True
            if command == "program":
                ended = False
                for entry in lines:
                    if entry[1] == ["end"]:
                        ended = True
                        break
                    block.append(entry)
            try:
                if command not in COMMAND_FIELDS:
                    raise Error("unknown command " + command)
                args = parse_fields(fields, COMMAND_FIELDS[command])
                if command == "program":
                    if not ended:
                        raise Error("program without end")
                    self.add_program(args[0], block)
                else:
                    getattr(self, "do_" + command)(*args)
            except Error as error:
                self.error(line_number, str(error))

    # --- definitions

    def add_program(self, program_name, block):
        machine = self.machine
        if program_name in machine.programs:
            raise Error("program %s is there already" % program_name)
        if not block:
            raise Error("program has no steps")
        steps = []
        errors = []
        repeats = []  # lines of the repeats that are open
        for line_number, words in block:
            word, fields = words[0], words[1:]
            if word == "repeat":
                repeats.append(line_number)
            try:
                if word not in STEP_FIELDS:
                    raise Error("unknown step " + word)
                args = parse_fields(fields, STEP_FIELDS[word])
                self.check_step(word, args, repeats)
                steps.append((word, args))
                if word == "again":
                    repeats.pop()
            except Error as error:
                errors.append((line_number, str(error)))
        errors += [(n, "repeat without again") for n in repeats]
        for line_number, message in errors:
            self.error(line_number, message)
        if not errors:
            machine.programs[program_name] = Program(program_name, steps,
                                                     machine.programs)

    def check_step(self, word, args, repeats):
        machine = self.machine
        if word in ("lock", "unlock") and args[0] not in machine.locks:
            raise Error("no lock " + args[0])
        if word in ("get", "put"):
            box = machine.boxes.get(args[0])
            if box is None:
                raise Error("no box " + args[0])
            if args[1] > box.size:
                raise Error("box %s holds only %d" % (box.name, box.size))
        if word == "start":
            self.program(args[0])
        if word == "again" and not repeats:
            raise Error("again without repeat")

    def program(self, program_name):
        if program_name not in self.machine.programs:
            raise Error("no program " + program_name)
        return self.machine.programs[program_name]

    def job(self, job_number):
        if job_number > len(self.machine.jobs):
            raise Error("no job %d" % job_number)
        return self.machine.jobs[job_number - 1]

    def do_processors(self, count):
        self.machine.set_processors(count)

    def do_policy(self, word):
        self.machine.policy = word

    def do_slice(self, count):
        self.machine.slice = count

    def do_lend(self, word):
        self.machine.lend = word == "on"

    def do_log(self, word):
        self.machine.logging = word == "on"

    def do_lock(self, lock_name):
        if lock_name in self.machine.locks:
            raise Error("lock %s is there already" % lock_name)
        self.machine.locks[lock_name] = Lock(lock_name)

    def do_box(self, box_name, size, content):
        if box_name in self.machine.boxes:
            raise Error("box %s is there already" % box_name)
        if content > size:
            raise Error("box %s holds only %d" % (box_name, size))
        self.machine.boxes[box_name] = Box(box_name, size, content)

    # --- jobs

    def do_start(self, program_name, rank):
        job = self.machine.new_job(self.program(program_name), rank)
        self.output.append("job %d is %s" % (job.number, program_name))

    def do_later(self, time, program_name, rank):
        program = self.program(program_name)
        if time < self.machine.time:
            raise Error("time %d is over" % time)
        self.machine.planned.setdefault(time, []).append((program, rank))

    def do_kill(self, job_number):
        job = self.job(job_number)
        if job.over:
            raise Error("job %d is %s" % (job.number, job.state))
        self.machine.kill(job)

    def do_freeze(self, job_number):
        job = self.job(job_number)
        if job.state not in ("ready", "running"):
            raise Error("job %d is %s" % (job.number, job.state))
        if job.state == "ready":
            self.machine.queue.remove(job)
        else:
            self.machine.leave_processor(job)
        job.state = "frozen"

    def do_thaw(self, job_number):
        job = self.job(job_number)
        if job.state != "frozen":
            raise Error("job %d is %s" % (job.number, job.state))
        self.machine.make_ready(job)

    # --- time and printing

    def do_run(self, count):
        for _ in range(count):
            self.machine.tick()

    def do_until(self, job_number, count):
        job = self.job(job_number)
        if job.over:
            raise Error("job %d is %s" % (job.number, job.state))
        for _ in range(count):
            self.machine.tick()
            if job.over:
                self.output.append("job %d %s at %d"
                                   % (job.number, job.state, job.over_at))
                return
        self.output.append("job %d is %s at %d"
                           % (job.number, job.state, self.machine.time))

    def do_show(self):
        show(self.machine)

    def do_chart(self, count):
        chart(self.machine, count)

    def do_waits(self):
        waits(self.machine)

    def do_things(self):
        things(self.machine)

    def do_listing(self, program_name):
        listing(self.machine, self.program(program_name))

    def do_report(self):
        report(self.machine)


def main():
    interpreter = Interpreter()
    interpreter.run(sys.stdin.read())
    for line in interpreter.output:
        print(line)


if __name__ == "__main__":
    main()
