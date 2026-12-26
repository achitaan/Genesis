"""Simulate how the processors of a computer are shared by jobs.

Commands are read from standard input, results and error messages are printed
to standard output.

The program has these parts, from the bottom up:
  fields       checking the fields of commands and steps
  programs     the steps of a program and the parser for them
  resources    locks and boxes
  jobs         one job with its state and its history
  Simulator    the queue, the processors and the course of time
  Interpreter  the commands and everything that they print
"""

import heapq
import re
import sys
from collections import OrderedDict, deque
from dataclasses import dataclass, field

MAX_PROCESSORS = 8
MAX_CHART = 60


class CommandError(Exception):
    """An error message for the user."""


# ---------------------------------------------------------------- fields

def bad_field(word):
    return CommandError(f"bad field {word}")


def name_field(word):
    if not re.fullmatch(r"[a-z][a-z0-9]{0,11}", word):
        raise bad_field(word)
    return word


def number_field(low, high):
    def check(word):
        if not re.fullmatch(r"[0-9]+", word) or not low <= int(word) <= high:
            raise bad_field(word)
        return int(word)
    return check


def choice_field(*choices):
    def check(word):
        if word not in choices:
            raise bad_field(word)
        return word
    return check


job_field = number_field(1, 99999)
rank_field = number_field(1, 9)
time_field = number_field(0, 1000000)
switch_field = choice_field("on", "off")


def check_fields(words, checks):
    """Check the words one by one and return their values."""
    if len(words) != len(checks):
        raise CommandError("wrong number of fields")
    return [check(word) for word, check in zip(words, checks)]


def comma_list(items):
    return ", ".join(str(item) for item in items)


# -------------------------------------------------------------- programs

@dataclass
class Step:
    word: str
    values: list
    repeat_index: int = None    # for again: where its repeat is

    def __str__(self):
        return " ".join([self.word] + [str(value) for value in self.values])


@dataclass
class Program:
    name: str
    steps: list
    own_work: int       # ticks of work of one job of this program
    total_work: int     # the same with all jobs that it starts

    def listing(self):
        lines = [f"program {self.name}"]
        depth = 1
        for step in self.steps:
            if step.word == "again":
                depth -= 1
            lines.append("  " * depth + str(step))
            if step.word == "repeat":
                depth += 1
        lines.append("end")
        lines.append(f"work {self.own_work}, with its jobs {self.total_work}")
        return lines


STEP_FIELDS = {
    "work": [number_field(1, 10000)],
    "sleep": [number_field(1, 10000)],
    "lock": [name_field],
    "unlock": [name_field],
    "get": [name_field, number_field(1, 1000)],
    "put": [name_field, number_field(1, 1000)],
    "start": [name_field],
    "wait": [],
    "rank": [rank_field],
    "repeat": [number_field(1, 100)],
    "again": [],
}


class ProgramParser:
    """Reads the steps of a program and collects the errors in them."""

    def __init__(self, simulator):
        self.simulator = simulator
        self.steps = []
        self.errors = []            # pairs (line number, message)
        self.open_repeats = []      # pairs (line number, index of the step)

    def parse(self, name, block):
        """Return the program, or None if there are errors."""
        for line in block:
            try:
                self.read_step(line)
            except CommandError as error:
                self.errors.append((line.number, str(error)))
        for line_number, _ in self.open_repeats:
            self.errors.append((line_number, "repeat without again"))
        if self.errors:
            return None
        return Program(name, self.steps, *self.count_work())

    def read_step(self, line):
        word, *fields = line.words
        if word == "repeat":
            # It counts as a repeat even if there is an error in it.
            self.open_repeats.append((line.number, len(self.steps)))
        if word not in STEP_FIELDS:
            raise CommandError(f"unknown step {word}")
        values = check_fields(fields, STEP_FIELDS[word])
        step = Step(word, values)
        self.check_names(step)
        if word == "again":
            if not self.open_repeats:
                raise CommandError("again without repeat")
            _, step.repeat_index = self.open_repeats.pop()
        self.steps.append(step)

    def check_names(self, step):
        if step.word in ("lock", "unlock"):
            self.simulator.find_lock(step.values[0])
        elif step.word in ("get", "put"):
            box = self.simulator.find_box(step.values[0])
            if step.values[1] > box.size:
                raise CommandError(f"box {box.name} holds only {box.size}")
        elif step.word == "start":
            self.simulator.find_program(step.values[0])

    def count_work(self):
        """Return the ticks of work without and with the started jobs."""
        own = total = 0
        times = [1]
        for step in self.steps:
            if step.word == "repeat":
                times.append(times[-1] * step.values[0])
            elif step.word == "again":
                times.pop()
            elif step.word == "work":
                own += times[-1] * step.values[0]
                total += times[-1] * step.values[0]
            elif step.word == "start":
                started = self.simulator.find_program(step.values[0])
                total += times[-1] * started.total_work
        return own, total


# ------------------------------------------------------------- resources

@dataclass(eq=False)
class Lock:
    name: str
    owner: object = None
    line: deque = field(default_factory=deque)

    def __str__(self):
        return f"lock {self.name}"


@dataclass(eq=False)
class Box:
    name: str
    size: int
    content: int
    # The jobs waiting to get and to put; each one knows its own amount.
    lines: dict = field(
        default_factory=lambda: {"get": deque(), "put": deque()})

    def __str__(self):
        return f"box {self.name}"

    def has_room_for(self, action, amount):
        if action == "get":
            return amount <= self.content
        return self.content + amount <= self.size

    def move(self, action, amount):
        self.content += amount if action == "put" else -amount


# ------------------------------------------------------------------ jobs

READY = "ready"
RUNNING = "running"
SLEEPING = "sleeping"
WAITING = "waiting"
FROZEN = "frozen"
ENDED = "ended"
FAILED = "failed"
KILLED = "killed"

OVER_STATES = {ENDED, FAILED, KILLED}

# The marks of the chart; for a running job it is the processor's number.
STATE_MARKS = {READY: ".", SLEEPING: "-", WAITING: "w", FROZEN: "f"}


class Job:
    """One job; it is compared and hashed by identity.

    The history is kept as spans of ticks with the same mark. A state that
    begins and ends at the same time covers no tick, so that only the state
    that a job has at the end of a tick counts.
    """

    def __init__(self, number, program, rank, parent, now):
        self.number = number
        self.program = program
        self.rank = rank
        self.parent = parent
        self.children = []
        self.live_children = 0

        self.position = 0           # index of the next step
        self.loops = []             # times left for every repeat it is in
        self.work_left = 0

        self.state = None
        self.processor = None       # while running
        self.placed_at = None       # while running
        self.wake_time = None       # while sleeping
        self.waits_for = None       # Lock, Box or None (for its jobs)
        self.box_action = None      # "get" or "put", while waiting for a box
        self.amount = None          # while waiting for a box
        self.locks = OrderedDict()  # as keys, in the order it got them

        self.began_at = now
        self.over_at = None
        self.mark = None
        self.mark_since = now
        self.mark_ticks = {}
        self.spans = deque()        # (first tick, tick after the last, mark)

    @property
    def is_over(self):
        return self.state in OVER_STATES

    def set_state(self, state, now, mark=None):
        self.close_span(now)
        self.state = state
        self.mark = mark or STATE_MARKS.get(state)
        if self.is_over:
            self.over_at = now

    def close_span(self, now):
        """Write the ticks since the last change into the history."""
        ticks = now - self.mark_since
        if ticks and self.mark is not None:
            self.mark_ticks[self.mark] = (
                self.mark_ticks.get(self.mark, 0) + ticks)
            self.spans.append((self.mark_since, now, self.mark))
            # Only the ticks that a chart can show are still needed.
            while self.spans[0][1] <= now - MAX_CHART:
                self.spans.popleft()
        self.mark_since = now

    def marks(self, first, end):
        """Return the marks of the ticks from first up to before end."""
        marks = [" "] * (end - first)
        for start, stop, mark in self.spans:
            for tick in range(max(start, first), min(stop, end)):
                marks[tick - first] = mark
        return "".join(marks)

    def worked_ticks(self):
        return sum(ticks for mark, ticks in self.mark_ticks.items()
                   if mark.isdigit())

    def waiting_reason(self):
        return "its jobs" if self.waits_for is None else str(self.waits_for)

    def jobs_waited_for(self):
        """The jobs that must do something before this one can go on."""
        if self.state != WAITING or isinstance(self.waits_for, Box):
            return []
        if isinstance(self.waits_for, Lock):
            return [self.waits_for.owner]
        return [child for child in self.children if not child.is_over]


# ------------------------------------------------------------- simulator

@dataclass
class Processor:
    number: int
    job: Job = None
    earlier_ticks: int = 0      # of work done by jobs that have left it

    def worked_ticks(self, now):
        current = now - self.job.placed_at if self.job else 0
        return self.earlier_ticks + current


class Simulator:
    def __init__(self):
        self.now = 0
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.log_on = False
        self.output = []

        self.locks = {}
        self.boxes = {}
        self.programs = {}
        self.jobs = []
        self.queue = OrderedDict()      # the ready jobs, as keys
        self.all_processors = [Processor(number + 1)
                               for number in range(MAX_PROCESSORS)]
        self.processor_count = 1
        self.planned = []       # heap of (time, order, program, rank)
        self.plan_count = 0
        self.sleepers = []      # heap of (time, job number); may be outdated
        self.changed = False    # did a job do a step or change its state?

    # ---- finding things

    def find_lock(self, name):
        if name not in self.locks:
            raise CommandError(f"no lock {name}")
        return self.locks[name]

    def find_box(self, name):
        if name not in self.boxes:
            raise CommandError(f"no box {name}")
        return self.boxes[name]

    def find_program(self, name):
        if name not in self.programs:
            raise CommandError(f"no program {name}")
        return self.programs[name]

    def find_job(self, number):
        if number > len(self.jobs):
            raise CommandError(f"no job {number}")
        return self.jobs[number - 1]

    @property
    def processors(self):
        return self.all_processors[:self.processor_count]

    def jobs_in_state(self, state):
        return [job for job in self.jobs if job.state == state]

    def log(self, message):
        if self.log_on:
            self.output.append(f"{self.now}: {message}")

    # ---- changes of state

    def change_state(self, job, state, mark=None):
        self.changed = True
        job.set_state(state, self.now, mark)

    def begin_job(self, program, rank, parent=None):
        job = Job(len(self.jobs) + 1, program, rank, parent, self.now)
        self.jobs.append(job)
        if parent is not None:
            parent.children.append(job)
            parent.live_children += 1
        self.make_ready(job)
        return job

    def make_ready(self, job):
        self.change_state(job, READY)
        self.queue[job] = None

    def place(self, job, processor):
        del self.queue[job]
        processor.job = job
        job.processor = processor
        job.placed_at = self.now
        self.change_state(job, RUNNING, mark=str(processor.number))
        self.log(f"job {job.number} on processor {processor.number}")

    def leave_processor(self, job):
        processor = job.processor
        processor.earlier_ticks += self.now - job.placed_at
        processor.job = None
        job.processor = None

    def release_lock(self, lock):
        """Free a lock, or give it to the first job in its line."""
        del lock.owner.locks[lock]
        lock.owner = None
        if lock.line:
            self.give_lock(lock, lock.line.popleft())
            self.make_ready(lock.owner)

    @staticmethod
    def give_lock(lock, job):
        lock.owner = job
        job.locks[lock] = None

    def serve_box(self, box):
        """Serve the jobs in the lines of a box as long as possible."""
        served = True
        while served:
            served = False
            for action in ("get", "put"):
                line = box.lines[action]
                if line and box.has_room_for(action, line[0].amount):
                    job = line.popleft()
                    box.move(action, job.amount)
                    self.make_ready(job)
                    served = True
                    break

    def finish(self, job, state):
        """The job, which has left its place already, is over."""
        self.change_state(job, state)
        for lock in list(job.locks):
            self.release_lock(lock)
        parent = job.parent
        if parent is not None:
            parent.live_children -= 1
            if (parent.state == WAITING and parent.waits_for is None
                    and parent.live_children == 0):
                self.make_ready(parent)

    def leave_place(self, job):
        """Take the job out of the queue, a line or off its processor."""
        if job.state == READY:
            del self.queue[job]
        elif job.state == RUNNING:
            self.leave_processor(job)
        elif job.state == WAITING:
            if isinstance(job.waits_for, Lock):
                job.waits_for.line.remove(job)
            elif isinstance(job.waits_for, Box):
                job.waits_for.lines[job.box_action].remove(job)

    def kill(self, job):
        self.leave_place(job)
        box = job.waits_for if job.state == WAITING else None
        if isinstance(box, Box):
            self.serve_box(box)
        self.finish(job, KILLED)

    def freeze(self, job):
        self.leave_place(job)
        self.change_state(job, FROZEN)

    def set_processor_count(self, count):
        for processor in self.processors[count:]:
            self.preempt(processor)
        self.processor_count = count

    def preempt(self, processor):
        """Send the job on this processor, if any, back to the queue."""
        job = processor.job
        if job is not None:
            self.leave_processor(job)
            self.make_ready(job)

    def plan(self, time, program, rank):
        self.plan_count += 1
        heapq.heappush(self.planned, (time, self.plan_count, program, rank))

    # ---- choosing jobs

    def rank_that_counts(self, job):
        if not self.lend or not job.locks:
            return job.rank
        seen = {job}
        to_visit = [job]
        while to_visit:
            for lock in to_visit.pop().locks:
                for waiting in lock.line:
                    if waiting not in seen:
                        seen.add(waiting)
                        to_visit.append(waiting)
        return max(member.rank for member in seen)

    def next_job(self):
        """Return the job to be put on a processor next, or None."""
        if not self.queue:
            return None
        if self.policy == "rank":
            # max returns the first one in the queue of several equal ones.
            return max(self.queue, key=self.rank_that_counts)
        return next(iter(self.queue))

    # ---- the course of time

    def run(self, ticks, watched=None):
        """Do so many ticks, but only until the watched job is over."""
        end = self.now + ticks
        while self.now < end and not (watched and watched.is_over):
            self.changed = False
            self.begin_planned_jobs()
            self.wake_sleepers()
            if self.policy == "turns":
                self.end_turns()
            elif self.policy == "rank":
                self.make_room_for_ranks()
            for processor in self.processors:
                self.use_processor(processor)
            # If nothing has changed in this tick, nothing will change in the
            # next ones either, up to the next event that is known already.
            if self.changed:
                next_time = self.now + 1
            else:
                next_time = min(end, self.next_event_time(end))
            for processor in self.processors:
                if processor.job is not None:
                    processor.job.work_left -= next_time - self.now
            self.now = next_time

    def next_event_time(self, latest):
        times = [latest]
        if self.planned:
            times.append(self.planned[0][0])
        if self.sleepers:
            times.append(self.sleepers[0][0])
        for processor in self.processors:
            job = processor.job
            if job is not None:
                times.append(self.now + job.work_left)
                if self.policy == "turns" and self.queue:
                    times.append(job.placed_at + self.slice)
        return min(times)

    def begin_planned_jobs(self):
        while self.planned and self.planned[0][0] <= self.now:
            _, _, program, rank = heapq.heappop(self.planned)
            job = self.begin_job(program, rank)
            self.log(f"job {job.number} is {program.name}")

    def wake_sleepers(self):
        while self.sleepers and self.sleepers[0][0] <= self.now:
            time, number = heapq.heappop(self.sleepers)
            job = self.jobs[number - 1]
            if job.state == SLEEPING and job.wake_time == time:
                self.make_ready(job)

    def end_turns(self):
        if not self.queue:
            return
        for processor in self.processors:
            job = processor.job
            if job and self.now - job.placed_at >= self.slice:
                self.preempt(processor)

    def make_room_for_ranks(self):
        if any(processor.job is None for processor in self.processors):
            return
        while self.queue:
            candidate = self.next_job()
            lowest = min(self.processors, key=lambda processor: (
                self.rank_that_counts(processor.job), -processor.number))
            if (self.rank_that_counts(candidate)
                    <= self.rank_that_counts(lowest.job)):
                return
            self.preempt(lowest)
            self.place(candidate, lowest)

    def use_processor(self, processor):
        """Do steps on this processor until a job works or none is ready."""
        while True:
            if processor.job is None:
                job = self.next_job()
                if job is None:
                    return
                self.place(job, processor)
            job = processor.job
            while job.state == RUNNING:
                if job.work_left > 0:
                    return
                self.do_step(job)

    # ---- the steps of a job

    def do_step(self, job):
        self.changed = True
        steps = job.program.steps
        if job.position == len(steps):
            self.log(f"job {job.number} ends")
            self.leave_processor(job)
            self.finish(job, ENDED)
            return
        step = steps[job.position]
        job.position += 1
        getattr(self, f"step_{step.word}")(job, step)

    def step_work(self, job, step):
        job.work_left = step.values[0]

    def step_sleep(self, job, step):
        job.wake_time = self.now + step.values[0]
        self.log(f"job {job.number} sleeps until {job.wake_time}")
        self.leave_processor(job)
        self.change_state(job, SLEEPING)
        heapq.heappush(self.sleepers, (job.wake_time, job.number))

    def step_lock(self, job, step):
        lock = self.locks[step.values[0]]
        if lock.owner is None:
            self.give_lock(lock, job)
        elif lock.owner is job:
            self.fail(job, f"has {lock} already")
        else:
            lock.line.append(job)
            self.start_waiting(job, lock)

    def step_unlock(self, job, step):
        lock = self.locks[step.values[0]]
        if lock.owner is job:
            self.release_lock(lock)
        else:
            self.fail(job, f"does not have {lock}")

    def step_get(self, job, step):
        self.use_box(job, step)

    def step_put(self, job, step):
        self.use_box(job, step)

    def use_box(self, job, step):
        name, amount = step.values
        box = self.boxes[name]
        line = box.lines[step.word]
        if not line and box.has_room_for(step.word, amount):
            box.move(step.word, amount)
            self.serve_box(box)
        else:
            job.box_action = step.word
            job.amount = amount
            line.append(job)
            self.start_waiting(job, box)

    def step_start(self, job, step):
        program = self.programs[step.values[0]]
        child = self.begin_job(program, job.rank, parent=job)
        self.log(f"job {job.number} starts job {child.number} "
                 f"({program.name})")

    def step_wait(self, job, step):
        if job.live_children:
            self.start_waiting(job, None)

    def step_rank(self, job, step):
        job.rank = step.values[0]

    def step_repeat(self, job, step):
        job.loops.append(step.values[0])

    def step_again(self, job, step):
        job.loops[-1] -= 1
        if job.loops[-1]:
            job.position = step.repeat_index + 1
        else:
            job.loops.pop()

    def start_waiting(self, job, reason):
        job.waits_for = reason
        self.log(f"job {job.number} waits for {job.waiting_reason()}")
        self.leave_processor(job)
        self.change_state(job, WAITING)

    def fail(self, job, reason):
        self.log(f"job {job.number} fails: {reason}")
        self.leave_processor(job)
        self.finish(job, FAILED)


# -------------------------------------------------------------- commands

@dataclass
class Line:
    number: int
    words: list


def read_lines(source):
    """Return all lines that are not to be ignored."""
    lines = []
    for number, raw in enumerate(source.split("\n"), 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(number, words))
    return lines


class Interpreter:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.output = []
        self.simulator = Simulator()
        self.simulator.output = self.output     # for the log
        # word: (checks for the fields, function)
        self.commands = {
            "processors": ([number_field(1, MAX_PROCESSORS)],
                           self.simulator.set_processor_count),
            "policy": ([choice_field("first", "turns", "rank")],
                       self.do_policy),
            "slice": ([number_field(1, 100)], self.do_slice),
            "lend": ([switch_field], self.do_lend),
            "log": ([switch_field], self.do_log),
            "lock": ([name_field], self.do_lock),
            "box": ([name_field, number_field(1, 1000),
                     number_field(0, 1000)], self.do_box),
            "start": ([name_field, rank_field], self.do_start),
            "later": ([time_field, name_field, rank_field], self.do_later),
            "kill": ([job_field], self.do_kill),
            "freeze": ([job_field], self.do_freeze),
            "thaw": ([job_field], self.do_thaw),
            "run": ([number_field(1, 100000)], self.simulator.run),
            "until": ([job_field, number_field(1, 100000)], self.do_until),
            "show": ([], self.do_show),
            "chart": ([number_field(1, MAX_CHART)], self.do_chart),
            "waits": ([], self.do_waits),
            "things": ([], self.do_things),
            "listing": ([name_field], self.do_listing),
            "report": ([], self.do_report),
        }

    def run(self):
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            try:
                self.execute(line)
            except CommandError as error:
                self.report_error(line.number, error)
        return self.output

    def report_error(self, line_number, message):
        self.output.append(f"line {line_number}: {message}")

    def execute(self, line):
        word, *fields = line.words
        if word == "program":
            # The block is taken first: it is skipped if the fields are wrong.
            block = self.take_block()
            self.do_program(*check_fields(fields, [name_field]), block)
        elif word in self.commands:
            checks, function = self.commands[word]
            function(*check_fields(fields, checks))
        else:
            raise CommandError(f"unknown command {word}")

    def take_block(self):
        """Take the lines up to the next end; return None without an end."""
        start = self.position
        while self.position < len(self.lines):
            self.position += 1
            if self.lines[self.position - 1].words == ["end"]:
                return self.lines[start:self.position - 1]
        return None

    # ---- settings and definitions

    def do_policy(self, policy):
        self.simulator.policy = policy

    def do_slice(self, ticks):
        self.simulator.slice = ticks

    def do_lend(self, switch):
        self.simulator.lend = switch == "on"

    def do_log(self, switch):
        self.simulator.log_on = switch == "on"

    def do_lock(self, name):
        if name in self.simulator.locks:
            raise CommandError(f"lock {name} is there already")
        self.simulator.locks[name] = Lock(name)

    def do_box(self, name, size, content):
        if name in self.simulator.boxes:
            raise CommandError(f"box {name} is there already")
        if content > size:
            raise CommandError(f"box {name} holds only {size}")
        self.simulator.boxes[name] = Box(name, size, content)

    def do_program(self, name, block):
        if block is None:
            raise CommandError("program without end")
        if name in self.simulator.programs:
            raise CommandError(f"program {name} is there already")
        if not block:
            raise CommandError("program has no steps")
        parser = ProgramParser(self.simulator)
        program = parser.parse(name, block)
        if program is None:
            for line_number, message in parser.errors:
                self.report_error(line_number, message)
        else:
            self.simulator.programs[name] = program

    # ---- jobs and time

    def do_start(self, program_name, rank):
        program = self.simulator.find_program(program_name)
        job = self.simulator.begin_job(program, rank)
        self.output.append(f"job {job.number} is {program.name}")

    def do_later(self, time, program_name, rank):
        program = self.simulator.find_program(program_name)
        if time < self.simulator.now:
            raise CommandError(f"time {time} is over")
        self.simulator.plan(time, program, rank)

    def find_job_in(self, number, states):
        """Get a job which must be in one of these states."""
        job = self.simulator.find_job(number)
        if job.state not in states:
            raise CommandError(f"job {number} is {job.state}")
        return job

    def find_live_job(self, number):
        return self.find_job_in(
            number, {READY, RUNNING, SLEEPING, WAITING, FROZEN})

    def do_kill(self, number):
        self.simulator.kill(self.find_live_job(number))

    def do_freeze(self, number):
        self.simulator.freeze(self.find_job_in(number, {READY, RUNNING}))

    def do_thaw(self, number):
        self.simulator.make_ready(self.find_job_in(number, {FROZEN}))

    def do_until(self, number, ticks):
        job = self.find_live_job(number)
        self.simulator.run(ticks, watched=job)
        if job.is_over:
            self.output.append(f"job {number} {job.state} at {job.over_at}")
        else:
            self.output.append(
                f"job {number} is {job.state} at {self.simulator.now}")

    # ---- output

    def do_show(self):
        simulator = self.simulator
        self.output.append(f"time {simulator.now}, {simulator.policy}")
        for processor in simulator.processors:
            job = processor.job
            use = "free" if job is None else (
                f"job {job.number} ({job.program.name}), "
                f"{job.work_left} left")
            self.output.append(f"processor {processor.number}: {use}")
        groups = [
            ("ready", [job.number for job in simulator.queue]),
            ("sleeping", [f"{job.number} until {job.wake_time}"
                          for job in simulator.jobs_in_state(SLEEPING)]),
            ("waiting", [f"{job.number} for {job.waiting_reason()}"
                         for job in simulator.jobs_in_state(WAITING)]),
            ("frozen", [job.number
                        for job in simulator.jobs_in_state(FROZEN)]),
        ]
        for title, items in groups:
            if items:
                self.output.append(f"{title}: {comma_list(items)}")

    def do_chart(self, ticks):
        now = self.simulator.now
        if now == 0:
            raise CommandError("no ticks yet")
        first = max(0, now - ticks)
        self.output.append(f"ticks {first} to {now - 1}")
        rows = []
        for job in self.simulator.jobs:
            job.close_span(now)
            marks = job.marks(first, now)
            if marks.strip():
                rows.append((f"{job.number} {job.program.name}", marks))
        width = max((len(title) for title, _ in rows), default=0)
        for title, marks in rows:
            self.output.append(f"{title:<{width}} |{marks}|")
        if not rows:
            self.output.append("no jobs")

    def do_waits(self):
        waiting = self.simulator.jobs_in_state(WAITING)
        for job in waiting:
            reason = job.waits_for
            if isinstance(reason, Lock):
                what = f"{reason} of job {reason.owner.number}"
            elif isinstance(reason, Box):
                what = f"{reason} to {job.box_action} {job.amount}"
            else:
                children = [child.number for child in job.jobs_waited_for()]
                what = f"jobs {comma_list(children)}"
            self.output.append(f"job {job.number} waits for {what}")
        if not waiting:
            self.output.append("no job waits")
        circle = [job.number for job in waiting if waits_for_itself(job)]
        if circle:
            self.output.append(f"in a circle: {comma_list(circle)}")

    def do_things(self):
        simulator = self.simulator
        for lock in simulator.locks.values():
            text = f"{lock}: "
            text += f"job {lock.owner.number}" if lock.owner else "free"
            if lock.line:
                text += f", then {comma_list(job.number for job in lock.line)}"
            self.output.append(text)
        for box in simulator.boxes.values():
            text = f"{box}: {box.content} of {box.size}"
            for action, line in box.lines.items():
                if line:
                    jobs = [f"{job.number} ({job.amount})" for job in line]
                    text += f", to {action}: {comma_list(jobs)}"
            self.output.append(text)
        if not simulator.locks and not simulator.boxes:
            self.output.append("no locks or boxes")

    def do_listing(self, program_name):
        self.output += self.simulator.find_program(program_name).listing()

    def do_report(self):
        simulator = self.simulator
        now = simulator.now
        jobs = simulator.jobs
        over = sum(job.is_over for job in jobs)
        self.output.append(f"time {now}, {len(jobs)} jobs, {over} over")
        for job in jobs:
            self.output.append(self.job_report(job))
        for processor in simulator.processors:
            ticks = processor.worked_ticks(now)
            share = ticks * 100 // now if now else 0
            self.output.append(
                f"processor {processor.number}: {ticks} ticks, {share}%")
        for program in simulator.programs.values():
            own_jobs = [job for job in jobs if job.program is program]
            times = [job.over_at - job.began_at for job in own_jobs
                     if job.state == ENDED]
            mean = sum(times) // len(times) if times else "-"
            self.output.append(
                f"program {program.name}: {len(own_jobs)} jobs, "
                f"{len(times)} ended, mean time {mean}")

    def job_report(self, job):
        job.close_span(self.simulator.now)
        state = f"{job.state} at {job.over_at}" if job.is_over else job.state
        ready, slept, waited, frozen = (
            job.mark_ticks.get(STATE_MARKS[idle_state], 0)
            for idle_state in (READY, SLEEPING, WAITING, FROZEN))
        return (f"job {job.number} {job.program.name}: {state}, "
                f"from {job.began_at}, rank {job.rank}, "
                f"worked {job.worked_ticks()}, ready {ready}, slept {slept}, "
                f"waited {waited}, frozen {frozen}")


def waits_for_itself(job):
    seen = set()
    to_visit = job.jobs_waited_for()
    while to_visit:
        other = to_visit.pop()
        if other is job:
            return True
        if other not in seen:
            seen.add(other)
            to_visit += other.jobs_waited_for()
    return False


def main():
    for text in Interpreter(read_lines(sys.stdin.read())).run():
        print(text)


if __name__ == "__main__":
    main()
