"""Simulate how the processors of a computer are shared by jobs."""

import re
import sys
from collections import deque

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
NUMBER_RE = re.compile(r"[0-9]+\Z")
OVER_STATES = ("ended", "failed", "killed")
MARKS = {"ready": ".", "sleeping": "-", "waiting": "w", "frozen": "f"}
CHART_WIDTH = 60

# The forms of the fields; a form with ? before it can be missing at the end.
FORMS = {
    "processors": ("n:1:8",),
    "policy": ("first|turns|rank",),
    "slice": ("n:1:100",),
    "lend": ("on|off",),
    "log": ("on|off",),
    "lock": ("name",),
    "box": ("name", "n:1:1000", "n:0:1000"),
    "program": ("name",),
    "start": ("name", "n:1:9"),
    "later": ("n:0:1000000", "name", "n:1:9"),
    "kill": ("n:1:99999", "?all"),
    "free": ("n:1:99999", "name"),
    "freeze": ("n:1:99999",),
    "thaw": ("n:1:99999",),
    "run": ("n:1:100000",),
    "until": ("n:1:99999", "n:1:100000"),
    "show": (),
    "chart": ("n:1:60",),
    "waits": (),
    "things": (),
    "listing": ("name",),
    "report": (),
}

STEP_FORMS = {
    "work": ("n:1:10000",),
    "sleep": ("n:1:10000",),
    "lock": ("name",),
    "share": ("name",),
    "unlock": ("name",),
    "get": ("name", "n:1:1000"),
    "put": ("name", "n:1:1000"),
    "start": ("name",),
    "wait": (),
    "rank": ("n:1:9",),
    "repeat": ("n:1:100",),
    "again": (),
}


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def read_fields(forms, fields):
    """Check the fields against their forms; numbers become ints and missing
    fields None."""
    needed = sum(not form.startswith("?") for form in forms)
    if not needed <= len(fields) <= len(forms):
        raise CommandError("wrong number of fields")
    values = []
    for form, field in zip(forms, fields):
        form = form.lstrip("?")
        if form == "name":
            if not NAME_RE.match(field):
                raise CommandError("bad field " + field)
            values.append(field)
        elif form.startswith("n:"):
            _, low, high = form.split(":")
            if not NUMBER_RE.match(field) or not int(low) <= int(field) <= int(high):
                raise CommandError("bad field " + field)
            values.append(int(field))
        else:
            if field not in form.split("|"):
                raise CommandError("bad field " + field)
            values.append(field)
    values += [None] * (len(forms) - len(fields))
    return values


def number_list(jobs):
    return ", ".join(str(job.number) for job in jobs)


class Step:
    def __init__(self, kind):
        self.kind = kind
        self.name = ""
        self.number = 0
        self.match = -1  # the step after a repeat's again, or an again's repeat
        self.depth = 0

    def text(self):
        if self.kind in ("work", "sleep", "rank", "repeat"):
            return "%s %d" % (self.kind, self.number)
        if self.kind in ("lock", "share", "unlock", "start"):
            return "%s %s" % (self.kind, self.name)
        if self.kind in ("get", "put"):
            return "%s %s %d" % (self.kind, self.name, self.number)
        return self.kind


class Program:
    def __init__(self, name, steps):
        self.name = name
        self.steps = steps
        self.work = 0
        self.total_work = 0

    def add_up_work(self, programs):
        times = [1]
        for step in self.steps:
            if step.kind == "repeat":
                times.append(times[-1] * step.number)
            elif step.kind == "again":
                times.pop()
            elif step.kind == "work":
                self.work += times[-1] * step.number
                self.total_work += times[-1] * step.number
            elif step.kind == "start":
                self.total_work += times[-1] * programs[step.name].total_work


class Lock:
    def __init__(self, name):
        self.name = name
        self.holders = []  # in the order in which they got it
        self.shared = False  # do the holders share it, or has one it alone?
        self.line = []

    def is_open_to(self, sharing):
        """Can a job have the lock now, shared or alone?"""
        return not self.holders or (sharing and self.shared)


class Box:
    def __init__(self, name, size, content):
        self.name = name
        self.size = size
        self.content = content
        self.getters = []  # pairs of job and number of pieces
        self.putters = []


class Job:
    def __init__(self, number, program, rank, time):
        self.number = number
        self.program = program
        self.rank = rank
        self.state = "ready"
        self.start_time = time
        self.end_time = 0
        self.position = 0
        self.loops = []
        self.work_left = 0
        self.processor = 0
        self.since = 0
        self.wake = 0
        self.lock = None
        self.sharing = False  # does it want to share the lock it waits for?
        self.box = None
        self.getting = True
        self.amount = 0
        self.held = []
        self.parent = None
        self.children = []
        self.worked = 0
        self.ready = 0
        self.slept = 0
        self.waited = 0
        self.frozen = 0
        self.pushed_off = 0

    def is_over(self):
        return self.state in OVER_STATES

    def children_over(self):
        return all(child.is_over() for child in self.children)


class Machine:
    def __init__(self):
        self.output = []
        self.time = 0
        self.processor_count = 1
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.log = False
        self.locks = {}
        self.boxes = {}
        self.programs = {}
        self.jobs = []
        self.live = []
        self.queue = []
        self.processors = [None] * 9
        self.busy = [0] * 9
        self.planned = {}
        self.history = deque(maxlen=CHART_WIDTH)

    def say(self, text):
        self.output.append(text)

    def note(self, text):
        if self.log:
            self.say("%d: %s" % (self.time, text))

    # ------------------------------------------------------------ jobs

    def make_ready(self, job):
        job.state = "ready"
        self.queue.append(job)

    def new_job(self, program, rank):
        job = Job(len(self.jobs) + 1, program, rank, self.time)
        self.jobs.append(job)
        self.live.append(job)
        self.queue.append(job)
        return job

    def leave_processor(self, job):
        if job.processor:
            self.processors[job.processor] = None
            job.processor = 0

    def give_lock(self, job, lock, sharing):
        lock.holders.append(job)
        lock.shared = sharing
        job.held.append(lock)

    def release(self, job, lock):
        job.held.remove(lock)
        lock.holders.remove(job)
        self.settle_lock(lock)

    def settle_lock(self, lock):
        """Let the jobs in the line of a lock go on as far as possible."""
        while lock.line and lock.is_open_to(lock.line[0].sharing):
            job = lock.line.pop(0)
            job.lock = None
            self.give_lock(job, lock, job.sharing)
            self.make_ready(job)

    def finish(self, job, state):
        """What is done when a job is over."""
        self.leave_processor(job)
        job.state = state
        job.end_time = self.time
        self.live.remove(job)
        for lock in list(job.held):
            self.release(job, lock)
        parent = job.parent
        if parent is not None and parent.state == "waiting" and parent.lock is None:
            if parent.box is None and parent.children_over():
                self.make_ready(parent)

    def settle_box(self, box):
        """Let the jobs in the lines of a box go on as far as possible."""
        while True:
            if box.getters and box.getters[0].amount <= box.content:
                job = box.getters.pop(0)
                box.content -= job.amount
            elif box.putters and box.putters[0].amount <= box.size - box.content:
                job = box.putters.pop(0)
                box.content += job.amount
            else:
                return
            job.box = None
            self.make_ready(job)

    def effective_rank(self, job):
        if not self.lend:
            return job.rank
        best = job.rank
        seen = {job.number}
        todo = [job]
        while todo:
            current = todo.pop()
            for lock in current.held:
                for waiter in lock.line:
                    if waiter.number not in seen:
                        seen.add(waiter.number)
                        todo.append(waiter)
                        best = max(best, waiter.rank)
        return best

    def next_in_queue(self):
        if self.policy != "rank":
            return self.queue[0]
        best = self.queue[0]
        best_rank = self.effective_rank(best)
        for job in self.queue[1:]:
            rank = self.effective_rank(job)
            if rank > best_rank:
                best = job
                best_rank = rank
        return best

    def put_on(self, job, processor):
        self.queue.remove(job)
        job.state = "running"
        job.processor = processor
        job.since = self.time
        self.processors[processor] = job
        self.note("job %d on processor %d" % (job.number, processor))

    def preempt(self, job):
        """Put a job back from its processor to the queue."""
        job.pushed_off += 1
        self.leave_processor(job)
        self.make_ready(job)

    # ------------------------------------------------------------ steps

    def wait_for(self, job, what):
        job.state = "waiting"
        self.leave_processor(job)
        self.note("job %d waits for %s" % (job.number, what))

    def fail(self, job, message):
        self.note("job %d fails: %s" % (job.number, message))
        self.finish(job, "failed")

    def do_step(self, job, step):
        kind = step.kind
        if kind == "work":
            job.work_left = step.number
        elif kind == "repeat":
            job.loops.append(step.number)
        elif kind == "again":
            job.loops[-1] -= 1
            if job.loops[-1] > 0:
                job.position = step.match + 1
            else:
                job.loops.pop()
        elif kind == "sleep":
            job.state = "sleeping"
            job.wake = self.time + step.number
            self.leave_processor(job)
            self.note("job %d sleeps until %d" % (job.number, job.wake))
        elif kind in ("lock", "share"):
            self.do_lock(job, self.locks[step.name], kind == "share")
        elif kind == "unlock":
            lock = self.locks[step.name]
            if lock not in job.held:
                self.fail(job, "does not have lock " + lock.name)
            else:
                self.release(job, lock)
        elif kind in ("get", "put"):
            self.do_box(job, self.boxes[step.name], kind == "get", step.number)
        elif kind == "start":
            child = self.new_job(self.programs[step.name], job.rank)
            child.parent = job
            job.children.append(child)
            self.note("job %d starts job %d (%s)" % (job.number, child.number, step.name))
        elif kind == "wait":
            if not job.children_over():
                self.wait_for(job, "its jobs")
        else:
            job.rank = step.number

    def do_lock(self, job, lock, sharing):
        if lock in job.held:
            self.fail(job, "has lock %s already" % lock.name)
        elif not lock.line and lock.is_open_to(sharing):
            self.give_lock(job, lock, sharing)
        else:
            job.lock = lock
            job.sharing = sharing
            lock.line.append(job)
            self.wait_for(job, "lock " + lock.name)

    def do_box(self, job, box, getting, amount):
        line = box.getters if getting else box.putters
        room = box.content if getting else box.size - box.content
        if line or amount > room:
            job.box = box
            job.getting = getting
            job.amount = amount
            line.append(job)
            self.wait_for(job, "box " + box.name)
            return
        if getting:
            box.content -= amount
        else:
            box.content += amount
        job.amount = amount
        self.settle_box(box)

    def do_steps(self, job):
        """Do the steps of a running job until it works or stops running."""
        steps = job.program.steps
        while job.state == "running" and job.work_left == 0:
            if job.position >= len(steps):
                self.note("job %d ends" % job.number)
                self.finish(job, "ended")
                return
            step = steps[job.position]
            job.position += 1
            self.do_step(job, step)

    # ------------------------------------------------------------ time

    def begin_planned(self):
        for program, rank in self.planned.pop(self.time, []):
            job = self.new_job(program, rank)
            self.note("job %d is %s" % (job.number, program.name))

    def wake_sleepers(self):
        for job in self.live:
            if job.state == "sleeping" and job.wake == self.time:
                self.make_ready(job)

    def take_turns(self):
        if not self.queue:
            return
        for number in range(1, self.processor_count + 1):
            job = self.processors[number]
            if job is not None and self.time - job.since >= self.slice:
                self.preempt(job)

    def push_out_lower_ranks(self):
        while self.queue:
            lowest = None
            lowest_rank = 10
            for number in range(1, self.processor_count + 1):
                job = self.processors[number]
                if job is None:
                    return
                rank = self.effective_rank(job)
                if rank <= lowest_rank:
                    lowest = job
                    lowest_rank = rank
            chosen = self.next_in_queue()
            if self.effective_rank(chosen) <= lowest_rank:
                return
            processor = lowest.processor
            self.preempt(lowest)
            self.put_on(chosen, processor)

    def tick(self):
        self.begin_planned()
        self.wake_sleepers()
        if self.policy == "turns":
            self.take_turns()
        elif self.policy == "rank":
            self.push_out_lower_ranks()
        for number in range(1, self.processor_count + 1):
            while True:
                if self.processors[number] is None:
                    if not self.queue:
                        break
                    self.put_on(self.next_in_queue(), number)
                job = self.processors[number]
                self.do_steps(job)
                if job.state == "running":
                    break
        self.record_tick()
        self.time += 1

    def record_tick(self):
        """Count the tick for all jobs that are there, and do their work."""
        marks = {}
        for job in self.live:
            if job.state == "running":
                marks[job.number] = str(job.processor)
                job.worked += 1
                job.work_left -= 1
                self.busy[job.processor] += 1
                continue
            marks[job.number] = MARKS[job.state]
            if job.state == "ready":
                job.ready += 1
            elif job.state == "sleeping":
                job.slept += 1
            elif job.state == "waiting":
                job.waited += 1
            else:
                job.frozen += 1
        self.history.append(marks)

    # ------------------------------------------------------------ commands

    def set_processors(self, count):
        for number in range(count + 1, self.processor_count + 1):
            job = self.processors[number]
            if job is not None:
                self.preempt(job)
        self.processor_count = count

    def find_program(self, name):
        if name not in self.programs:
            raise CommandError("no program " + name)
        return self.programs[name]

    def find_job(self, number):
        if number > len(self.jobs):
            raise CommandError("no job %d" % number)
        return self.jobs[number - 1]

    def find_lock(self, name):
        if name not in self.locks:
            raise CommandError("no lock " + name)
        return self.locks[name]

    def refuse_state(self, job):
        raise CommandError("job %d is %s" % (job.number, job.state))

    def kill(self, job):
        if job.is_over():
            self.refuse_state(job)
        lock = job.lock
        box = job.box
        if job.state == "ready":
            self.queue.remove(job)
        if lock is not None:
            lock.line.remove(job)
            job.lock = None
        if box is not None:
            line = box.getters if job.getting else box.putters
            line.remove(job)
            job.box = None
        self.leave_processor(job)
        job.state = "killed"
        if lock is not None:
            self.settle_lock(lock)
        if box is not None:
            self.settle_box(box)
        self.finish(job, "killed")

    def kill_family(self, job):
        """Kill a job and all jobs that come from it."""
        if job.is_over():
            self.refuse_state(job)
        family = [job]
        for member in family:
            family.extend(member.children)
        victims = sorted((member for member in family if not member.is_over()),
                         key=lambda member: member.number)
        for victim in victims:
            self.kill(victim)
        self.say("%d jobs killed" % len(victims))

    def free(self, job, lock):
        """Take a lock from a job, which is not told."""
        if lock not in job.held:
            raise CommandError("job %d does not have lock %s" % (job.number, lock.name))
        self.release(job, lock)

    def freeze(self, job):
        if job.state not in ("ready", "running"):
            self.refuse_state(job)
        if job.state == "ready":
            self.queue.remove(job)
        self.leave_processor(job)
        job.state = "frozen"

    def thaw(self, job):
        if job.state != "frozen":
            self.refuse_state(job)
        self.make_ready(job)

    def run_until(self, job, limit):
        if job.is_over():
            self.refuse_state(job)
        for _ in range(limit):
            self.tick()
            if job.is_over():
                self.say("job %d %s at %d" % (job.number, job.state, job.end_time))
                return
        self.say("job %d is %s at %d" % (job.number, job.state, self.time))

    def show(self):
        self.say("time %d, %s" % (self.time, self.policy))
        for number in range(1, self.processor_count + 1):
            job = self.processors[number]
            if job is None:
                self.say("processor %d: free" % number)
            else:
                self.say("processor %d: job %d (%s), %d left"
                         % (number, job.number, job.program.name, job.work_left))
        if self.queue:
            self.say("ready: " + number_list(self.queue))
        sleeping = ["%d until %d" % (job.number, job.wake)
                    for job in self.live if job.state == "sleeping"]
        if sleeping:
            self.say("sleeping: " + ", ".join(sleeping))
        waiting = []
        for job in self.live:
            if job.state != "waiting":
                continue
            if job.lock is not None:
                what = "lock " + job.lock.name
            elif job.box is not None:
                what = "box " + job.box.name
            else:
                what = "its jobs"
            waiting.append("%d for %s" % (job.number, what))
        if waiting:
            self.say("waiting: " + ", ".join(waiting))
        frozen = [str(job.number) for job in self.live if job.state == "frozen"]
        if frozen:
            self.say("frozen: " + ", ".join(frozen))

    def chart(self, width):
        if self.time == 0:
            raise CommandError("no ticks yet")
        width = min(width, self.time)
        ticks = list(self.history)[-width:]
        self.say("ticks %d to %d" % (self.time - width, self.time - 1))
        present = set()
        for marks in ticks:
            present.update(marks)
        if not present:
            self.say("no jobs")
            return
        numbers = sorted(present)
        labels = ["%d %s" % (number, self.jobs[number - 1].program.name)
                  for number in numbers]
        longest = max(len(label) for label in labels)
        for number, label in zip(numbers, labels):
            line = "".join(marks.get(number, " ") for marks in ticks)
            self.say("%s |%s|" % (label.ljust(longest), line))

    def waits_for(self, job):
        """The jobs that a job waits for directly."""
        if job.state != "waiting":
            return []
        if job.lock is not None:
            return list(job.lock.holders)
        if job.box is not None:
            return []
        return [child for child in job.children if not child.is_over()]

    def in_circle(self, job):
        seen = set()
        todo = self.waits_for(job)
        while todo:
            current = todo.pop()
            if current is job:
                return True
            if current.number not in seen:
                seen.add(current.number)
                todo.extend(self.waits_for(current))
        return False

    def waits(self):
        waiting = [job for job in self.live if job.state == "waiting"]
        if not waiting:
            self.say("no job waits")
            return
        for job in waiting:
            start = "job %d waits for " % job.number
            if job.lock is not None:
                holders = job.lock.holders
                word = "job" if len(holders) == 1 else "jobs"
                self.say(start + "lock %s of %s %s"
                         % (job.lock.name, word, number_list(holders)))
            elif job.box is not None:
                direction = "get" if job.getting else "put"
                self.say(start + "box %s to %s %d" % (job.box.name, direction, job.amount))
            else:
                self.say(start + "jobs " + number_list(self.waits_for(job)))
        circle = [str(job.number) for job in waiting if self.in_circle(job)]
        if circle:
            self.say("in a circle: " + ", ".join(circle))

    def things(self):
        for lock in self.locks.values():
            if not lock.holders:
                text = "lock %s: free" % lock.name
            elif lock.shared:
                text = "lock %s: shared by %s" % (lock.name, number_list(lock.holders))
            else:
                text = "lock %s: job %s" % (lock.name, number_list(lock.holders))
            if lock.line:
                entries = [str(job.number) + (" (share)" if job.sharing else "")
                           for job in lock.line]
                text += ", then " + ", ".join(entries)
            self.say(text)
        for box in self.boxes.values():
            text = "box %s: %d of %d" % (box.name, box.content, box.size)
            for title, line in (("get", box.getters), ("put", box.putters)):
                if line:
                    entries = ["%d (%d)" % (job.number, job.amount) for job in line]
                    text += ", to %s: %s" % (title, ", ".join(entries))
            self.say(text)
        if not self.locks and not self.boxes:
            self.say("no locks or boxes")

    def listing(self, program):
        self.say("program " + program.name)
        for step in program.steps:
            self.say("  " * (step.depth + 1) + step.text())
        self.say("end")
        self.say("work %d, with its jobs %d" % (program.work, program.total_work))

    def report(self):
        over = len(self.jobs) - len(self.live)
        self.say("time %d, %d jobs, %d over" % (self.time, len(self.jobs), over))
        totals = {name: [0, 0, 0] for name in self.programs}
        for job in self.jobs:
            state = job.state
            if job.is_over():
                state += " at %d" % job.end_time
            text = ("job %d %s: %s, from %d, rank %d, worked %d, ready %d, "
                    "slept %d, waited %d, frozen %d"
                    % (job.number, job.program.name, state, job.start_time, job.rank,
                       job.worked, job.ready, job.slept, job.waited, job.frozen))
            if job.pushed_off:
                text += ", pushed off %d times" % job.pushed_off
            self.say(text)
            total = totals[job.program.name]
            total[0] += 1
            if job.state == "ended":
                total[1] += 1
                total[2] += job.end_time - job.start_time
        for number in range(1, self.processor_count + 1):
            share = self.busy[number] * 100 // self.time if self.time else 0
            self.say("processor %d: %d ticks, %d%%" % (number, self.busy[number], share))
        for name, total in totals.items():
            jobs, ended, length = total
            mean = str(length // ended) if ended else "-"
            self.say("program %s: %d jobs, %d ended, mean time %s" % (name, jobs, ended, mean))

    def execute(self, command, values):
        if command == "processors":
            self.set_processors(values[0])
        elif command == "policy":
            self.policy = values[0]
        elif command == "slice":
            self.slice = values[0]
        elif command == "lend":
            self.lend = values[0] == "on"
        elif command == "log":
            self.log = values[0] == "on"
        elif command == "lock":
            if values[0] in self.locks:
                raise CommandError("lock %s is there already" % values[0])
            self.locks[values[0]] = Lock(values[0])
        elif command == "box":
            name, size, content = values
            if name in self.boxes:
                raise CommandError("box %s is there already" % name)
            if content > size:
                raise CommandError("box %s holds only %d" % (name, size))
            self.boxes[name] = Box(name, size, content)
        elif command == "start":
            program = self.find_program(values[0])
            job = self.new_job(program, values[1])
            self.say("job %d is %s" % (job.number, program.name))
        elif command == "later":
            time, name, rank = values
            program = self.find_program(name)
            if time < self.time:
                raise CommandError("time %d is over" % time)
            self.planned.setdefault(time, []).append((program, rank))
        elif command == "kill":
            job = self.find_job(values[0])
            if values[1] == "all":
                self.kill_family(job)
            else:
                self.kill(job)
        elif command == "free":
            self.free(self.find_job(values[0]), self.find_lock(values[1]))
        elif command == "freeze":
            self.freeze(self.find_job(values[0]))
        elif command == "thaw":
            self.thaw(self.find_job(values[0]))
        elif command == "run":
            for _ in range(values[0]):
                self.tick()
        elif command == "until":
            self.run_until(self.find_job(values[0]), values[1])
        elif command == "show":
            self.show()
        elif command == "chart":
            self.chart(values[0])
        elif command == "waits":
            self.waits()
        elif command == "things":
            self.things()
        elif command == "listing":
            self.listing(self.find_program(values[0]))
        else:
            self.report()


class Reader:
    """Reads the input lines and gives the commands to the machine."""

    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.machine = Machine()

    def error(self, number, message):
        self.machine.say("line %d: %s" % (number, message))

    def read_block(self):
        block = []
        while self.position < len(self.lines):
            number, words = self.lines[self.position]
            self.position += 1
            if words == ["end"]:
                return block, True
            block.append((number, words))
        return block, False

    def run(self):
        while self.position < len(self.lines):
            number, words = self.lines[self.position]
            self.position += 1
            command = words[0]
            try:
                if command == "program":
                    self.add_program(words[1:])
                elif command not in FORMS:
                    raise CommandError("unknown command " + command)
                else:
                    self.machine.execute(command, read_fields(FORMS[command], words[1:]))
            except CommandError as error:
                self.error(number, error.message)

    def add_program(self, fields):
        block, ended = self.read_block()
        name = read_fields(FORMS["program"], fields)[0]
        if not ended:
            raise CommandError("program without end")
        if name in self.machine.programs:
            raise CommandError("program %s is there already" % name)
        if not block:
            raise CommandError("program has no steps")
        steps = self.read_steps(block)
        if steps is not None:
            program = Program(name, steps)
            program.add_up_work(self.machine.programs)
            self.machine.programs[name] = program

    def read_steps(self, block):
        """The steps of a program, or None if a line has an error."""
        steps = []
        open_repeats = []  # pairs of line number and position of the step
        failed = False
        for number, words in block:
            kind = words[0]
            try:
                step = self.read_step(kind, words[1:])
                if kind == "again":
                    if not open_repeats:
                        raise CommandError("again without repeat")
                    start = open_repeats.pop()[1]
                    step.match = start
                    if start >= 0:
                        steps[start].match = len(steps)
                step.depth = len(open_repeats)
                if kind == "repeat":
                    open_repeats.append((number, len(steps)))
                steps.append(step)
            except CommandError as error:
                failed = True
                self.error(number, error.message)
                if kind == "repeat":
                    open_repeats.append((number, -1))
        for number, _ in open_repeats:
            failed = True
            self.error(number, "repeat without again")
        if failed:
            return None
        return steps

    def read_step(self, kind, fields):
        if kind not in STEP_FORMS:
            raise CommandError("unknown step " + kind)
        values = read_fields(STEP_FORMS[kind], fields)
        step = Step(kind)
        if kind in ("work", "sleep", "rank", "repeat"):
            step.number = values[0]
        elif kind in ("lock", "share", "unlock"):
            step.name = values[0]
            self.machine.find_lock(step.name)
        elif kind in ("get", "put"):
            step.name, step.number = values
            box = self.machine.boxes.get(step.name)
            if box is None:
                raise CommandError("no box " + step.name)
            if step.number > box.size:
                raise CommandError("box %s holds only %d" % (box.name, box.size))
        elif kind == "start":
            step.name = values[0]
            self.machine.find_program(step.name)
        return step


def main():
    lines = []
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if words and not words[0].startswith("#"):
            lines.append((number, words))
    reader = Reader(lines)
    reader.run()
    for text in reader.machine.output:
        print(text)


if __name__ == "__main__":
    main()
