"""Simulate how the processors of a computer are shared by jobs.

Commands are read from standard input, one per line; the answers are printed.
The simulation itself is in the class Machine, the commands are in Console.
"""

import re
import sys
from collections import Counter, deque
from dataclasses import dataclass, field

CHART_LIMIT = 60

READY = "ready"
RUNNING = "running"
SLEEPING = "sleeping"
WAITING = "waiting"
FROZEN = "frozen"
ENDED = "ended"
FAILED = "failed"
KILLED = "killed"
OVER = (ENDED, FAILED, KILLED)

# The marks of chart for all states but running, which has the processor.
MARKS = {READY: ".", SLEEPING: "-", WAITING: "w", FROZEN: "f"}


class CommandError(Exception):
    """A command failed; the text is the message to print."""


# ---------------------------------------------------------------- fields

NAME_PATTERN = re.compile(r"[a-z][a-z0-9]{0,11}")


def name(text):
    if not NAME_PATTERN.fullmatch(text):
        raise ValueError(text)
    return text


def number(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def choice(*words):
    def parse(text):
        if text not in words:
            raise ValueError(text)
        return text
    return parse


def parse_fields(parsers, words):
    if len(words) != len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for parser, word in zip(parsers, words):
        try:
            values.append(parser(word))
        except ValueError:
            raise CommandError(f"bad field {word}") from None
    return values


# ---------------------------------------------------------------- programs

@dataclass
class Step:
    word: str
    args: list
    depth: int = 0      # how many repeats it is inside of
    partner: int = -1   # for repeat and again: the place of the other one

    def __str__(self):
        return " ".join([self.word, *map(str, self.args)])


@dataclass(eq=False)
class Program:
    name: str
    steps: list
    own_work: int = 0
    all_work: int = 0   # with all jobs that it starts

    def measure(self, programs):
        """Calculate the ticks of work; all programs it starts are known."""
        times = 1
        for step in self.steps:
            if step.word == "repeat":
                times *= step.args[0]
            elif step.word == "again":
                times //= self.steps[step.partner].args[0]
            elif step.word == "work":
                self.own_work += times * step.args[0]
            elif step.word == "start":
                self.all_work += times * programs[step.args[0]].all_work
        self.all_work += self.own_work


STEP_FIELDS = {
    "work": (number(1, 10000),),
    "sleep": (number(1, 10000),),
    "lock": (name,),
    "unlock": (name,),
    "get": (name, number(1, 1000)),
    "put": (name, number(1, 1000)),
    "start": (name,),
    "wait": (),
    "rank": (number(1, 9),),
    "repeat": (number(1, 100),),
    "again": (),
}


class ProgramReader:
    """Reads the lines of a program block and collects their errors."""

    def __init__(self, machine):
        self.machine = machine
        self.steps = []
        self.errors = []            # (line number, message)
        self.open_repeats = []      # (line number, place in steps)

    def read(self, lines):
        for line_number, words in lines:
            if words[0] == "repeat":
                # It counts as a repeat even if something is wrong with it.
                self.open_repeats.append((line_number, len(self.steps)))
            try:
                self._read_step(words)
            except CommandError as error:
                self.errors.append((line_number, str(error)))
        for line_number, _ in self.open_repeats:
            self.errors.append((line_number, "repeat without again"))
        return self.steps

    def _read_step(self, words):
        word = words[0]
        if word not in STEP_FIELDS:
            raise CommandError(f"unknown step {word}")
        args = parse_fields(STEP_FIELDS[word], words[1:])
        self._check_things(word, args)
        step = Step(word, args, len(self.open_repeats))
        if word == "repeat":
            step.depth -= 1
        elif word == "again":
            if not self.open_repeats:
                raise CommandError("again without repeat")
            _, step.partner = self.open_repeats.pop()
            step.depth -= 1
            if not self.errors:
                self.steps[step.partner].partner = len(self.steps)
        self.steps.append(step)

    def _check_things(self, word, args):
        machine = self.machine
        if word in ("lock", "unlock") and args[0] not in machine.locks:
            raise CommandError(f"no lock {args[0]}")
        if word in ("get", "put"):
            box_name, pieces = args
            if box_name not in machine.boxes:
                raise CommandError(f"no box {box_name}")
            size = machine.boxes[box_name].size
            if pieces > size:
                raise CommandError(f"box {box_name} holds only {size}")
        if word == "start" and args[0] not in machine.programs:
            raise CommandError(f"no program {args[0]}")


# ---------------------------------------------------------------- machine

@dataclass(eq=False)
class Lock:
    name: str
    holder: "Job" = None
    line: list = field(default_factory=list)


@dataclass(eq=False)
class Box:
    name: str
    size: int
    content: int
    # the lines of (job, pieces) for each direction
    lines: dict = field(default_factory=lambda: {"get": [], "put": []})

    def has_what_it_takes(self, direction, pieces):
        room = self.content if direction == "get" else self.size - self.content
        return pieces <= room

    def move(self, direction, pieces):
        self.content += pieces if direction == "put" else -pieces


@dataclass(eq=False)
class BoxWait:
    """What a job in a line of a box waits for."""
    box: Box
    direction: str
    pieces: int


class ChildrenWait:
    """What a job at the step wait waits for."""


@dataclass(eq=False)
class Job:
    number: int
    program: Program
    rank: int
    begin: int
    parent: "Job" = None
    state: str = READY
    end: int = None
    children: list = field(default_factory=list)
    locks: list = field(default_factory=list)   # in the order it got them
    place: int = 0                              # of the next step
    rounds: list = field(default_factory=list)  # left for each open repeat
    work_left: int = 0
    wake_time: int = None
    waits_for: object = None                    # Lock, BoxWait, ChildrenWait
    turn_ticks: int = 0             # since it was put on its processor
    ticks: Counter = field(default_factory=Counter)     # by state

    @property
    def is_over(self):
        return self.state in OVER

    def open_children(self):
        return [child for child in self.children if not child.is_over]

    def blockers(self):
        """The jobs for which this one waits directly."""
        if self.state != WAITING:
            return []
        if isinstance(self.waits_for, Lock):
            return [self.waits_for.holder]
        if isinstance(self.waits_for, ChildrenWait):
            return self.open_children()
        return []

    def waits_in_circle(self):
        seen = set()
        stack = self.blockers()
        while stack:
            job = stack.pop()
            if job is self:
                return True
            if job not in seen:
                seen.add(job)
                stack.extend(job.blockers())
        return False


class Machine:
    def __init__(self, log):
        self._write_log = log
        self.logging = False
        self.time = 0
        self.policy = "first"
        self.slice = 3
        self.lending = False
        self.locks = {}
        self.boxes = {}
        self.programs = {}
        self.jobs = []
        self.live = []                  # the jobs not over, by number
        self.queue = []
        self.processors = [None]        # the job on each one
        self.busy_ticks = Counter()     # by index of the processor
        self.planned = {}               # time -> [(program, rank)]
        # one dictionary {job: mark} for each of the last ticks
        self.chart = deque(maxlen=CHART_LIMIT)
        self._steps = {
            "work": self._step_work,
            "sleep": self._step_sleep,
            "lock": self._step_lock,
            "unlock": self._step_unlock,
            "get": lambda job, *args: self._step_box(job, "get", *args),
            "put": lambda job, *args: self._step_box(job, "put", *args),
            "start": self._step_start,
            "wait": self._step_wait,
            "rank": self._step_rank,
            "repeat": self._step_repeat,
            "again": self._step_again,
        }

    def _log(self, text):
        if self.logging:
            self._write_log(f"{self.time}: {text}")

    # ---- changes from outside

    def begin_job(self, program, rank, parent=None):
        job = Job(len(self.jobs) + 1, program, rank, self.time, parent)
        self.jobs.append(job)
        self.live.append(job)
        if parent:
            parent.children.append(job)
        self.queue.append(job)
        return job

    def plan_job(self, time, program, rank):
        self.planned.setdefault(time, []).append((program, rank))

    def set_processors(self, count):
        removed = self.processors[count:]
        self.processors = self.processors[:count]
        self.processors += [None] * (count - len(self.processors))
        for job in removed:
            if job:
                self._make_ready(job)

    def kill(self, job):
        waited_for = job.waits_for
        self._withdraw(job)
        if isinstance(waited_for, Lock):
            waited_for.line.remove(job)
        elif isinstance(waited_for, BoxWait):
            line = waited_for.box.lines[waited_for.direction]
            line.remove((job, waited_for.pieces))
            self._serve_box(waited_for.box)
        self._finish(job, KILLED)

    def freeze(self, job):
        self._withdraw(job)
        job.state = FROZEN

    def thaw(self, job):
        self._make_ready(job)

    def _withdraw(self, job):
        """Take a job out of the queue or off its processor."""
        if job.state == READY:
            self.queue.remove(job)
        elif job.state == RUNNING:
            self.processors[self.processors.index(job)] = None

    # ---- changes of state

    def _make_ready(self, job):
        job.state = READY
        job.waits_for = None
        self.queue.append(job)

    def _wait(self, job, thing, text):
        job.state = WAITING
        job.waits_for = thing
        self._log(f"job {job.number} waits for {text}")

    def _finish(self, job, state):
        job.state = state
        job.waits_for = None
        job.end = self.time
        self.live.remove(job)
        for lock in list(job.locks):
            self._give_back(job, lock)
        parent = job.parent
        if (parent and isinstance(parent.waits_for, ChildrenWait)
                and not parent.open_children()):
            self._make_ready(parent)

    def _give_back(self, job, lock):
        job.locks.remove(lock)
        lock.holder = None
        if lock.line:
            heir = lock.line.pop(0)
            lock.holder = heir
            heir.locks.append(lock)
            self._make_ready(heir)

    def _serve_box(self, box):
        """Let the jobs in the lines of the box go on as long as possible."""
        served = True
        while served:
            served = False
            for direction in ("get", "put"):
                line = box.lines[direction]
                if line and box.has_what_it_takes(direction, line[0][1]):
                    job, pieces = line.pop(0)
                    box.move(direction, pieces)
                    self._make_ready(job)
                    served = True
                    break

    # ---- choosing jobs

    def _rank_that_counts(self, job):
        """The rank of the job, or of those that wait for its locks."""
        if not self.lending or not job.locks:
            return job.rank
        seen = {job}
        stack = [job]
        while stack:
            for lock in stack.pop().locks:
                for waiting in lock.line:
                    if waiting not in seen:
                        seen.add(waiting)
                        stack.append(waiting)
        return max(member.rank for member in seen)

    def _next_job(self):
        """The next job of the queue, which must not be empty."""
        if self.policy == "rank":
            return max(self.queue, key=self._rank_that_counts)
        return self.queue[0]

    def _put_on(self, index, job):
        self.queue.remove(job)
        self.processors[index] = job
        job.state = RUNNING
        job.turn_ticks = 0
        self._log(f"job {job.number} on processor {index + 1}")

    def _take_off(self, index):
        job = self.processors[index]
        self.processors[index] = None
        self._make_ready(job)

    # ---- one tick

    def tick(self):
        for program, rank in self.planned.pop(self.time, ()):
            job = self.begin_job(program, rank)
            self._log(f"job {job.number} is {program.name}")
        for job in self.live:
            if job.state == SLEEPING and job.wake_time <= self.time:
                self._make_ready(job)
        if self.policy == "turns":
            self._end_turns()
        elif self.policy == "rank":
            self._push_out_lower_ranks()
        for index in range(len(self.processors)):
            self._run_processor(index)
        self._count_tick()
        self.time += 1

    def _end_turns(self):
        if not self.queue:
            return
        for index, job in enumerate(self.processors):
            if job and job.turn_ticks >= self.slice:
                self._take_off(index)

    def _push_out_lower_ranks(self):
        while self.queue and None not in self.processors:
            job = self._next_job()
            ranks = [self._rank_that_counts(j) for j in self.processors]
            lowest = min(ranks)
            if self._rank_that_counts(job) <= lowest:
                return
            index = max(i for i, rank in enumerate(ranks) if rank == lowest)
            self._take_off(index)
            self._put_on(index, job)

    def _run_processor(self, index):
        """Find a job for the processor that has work for this tick."""
        while True:
            job = self.processors[index]
            if job is None:
                if not self.queue:
                    return
                job = self._next_job()
                self._put_on(index, job)
            while job.state == RUNNING and not job.work_left:
                self._do_step(job)
            if job.state == RUNNING:
                return
            self.processors[index] = None

    def _count_tick(self):
        marks = {}
        for job in self.live:
            job.ticks[job.state] += 1
            marks[job] = MARKS.get(job.state)
        for index, job in enumerate(self.processors):
            if job:
                marks[job] = str(index + 1)
                self.busy_ticks[index] += 1
                job.work_left -= 1
                job.turn_ticks += 1
        self.chart.append(marks)

    # ---- the steps of a job

    def _do_step(self, job):
        if job.place == len(job.program.steps):
            self._log(f"job {job.number} ends")
            self._finish(job, ENDED)
            return
        step = job.program.steps[job.place]
        job.place += 1
        self._steps[step.word](job, *step.args)

    def _fail(self, job, reason):
        self._log(f"job {job.number} fails: {reason}")
        self._finish(job, FAILED)

    def _step_work(self, job, ticks):
        job.work_left = ticks

    def _step_sleep(self, job, ticks):
        job.state = SLEEPING
        job.wake_time = self.time + ticks
        self._log(f"job {job.number} sleeps until {job.wake_time}")

    def _step_lock(self, job, lock_name):
        lock = self.locks[lock_name]
        if lock.holder is None:
            lock.holder = job
            job.locks.append(lock)
        elif lock.holder is job:
            self._fail(job, f"has lock {lock_name} already")
        else:
            lock.line.append(job)
            self._wait(job, lock, f"lock {lock_name}")

    def _step_unlock(self, job, lock_name):
        lock = self.locks[lock_name]
        if lock.holder is job:
            self._give_back(job, lock)
        else:
            self._fail(job, f"does not have lock {lock_name}")

    def _step_box(self, job, direction, box_name, pieces):
        box = self.boxes[box_name]
        line = box.lines[direction]
        if line or not box.has_what_it_takes(direction, pieces):
            line.append((job, pieces))
            self._wait(job, BoxWait(box, direction, pieces), f"box {box_name}")
        else:
            box.move(direction, pieces)
            self._serve_box(box)

    def _step_start(self, job, program_name):
        child = self.begin_job(self.programs[program_name], job.rank, job)
        self._log(f"job {job.number} starts job {child.number} "
                  f"({program_name})")

    def _step_wait(self, job):
        if job.open_children():
            self._wait(job, ChildrenWait(), "its jobs")

    def _step_rank(self, job, rank):
        job.rank = rank

    def _step_repeat(self, job, times):
        job.rounds.append(times)

    def _step_again(self, job):
        job.rounds[-1] -= 1
        if job.rounds[-1]:
            again = job.program.steps[job.place - 1]
            job.place = again.partner + 1
        else:
            job.rounds.pop()


# ---------------------------------------------------------------- commands

def numbers_text(jobs):
    return ", ".join(str(job.number) for job in jobs)


def line_text(line):
    return ", ".join(f"{job.number} ({pieces})" for job, pieces in line)


class Console:
    """The commands; the ones with a block get its lines as last argument."""

    def __init__(self):
        self.output = []
        self.machine = Machine(self._print)
        machine = self.machine
        job = number(1, 99999)
        rank = number(1, 9)
        ticks = number(1, 100000)
        switch = choice("on", "off")
        self.commands = {
            "processors": (machine.set_processors, (number(1, 8),)),
            "policy": (self.policy, (choice("first", "turns", "rank"),)),
            "slice": (self.slice, (number(1, 100),)),
            "lend": (self.lend, (switch,)),
            "log": (self.log, (switch,)),
            "lock": (self.lock, (name,)),
            "box": (self.box, (name, number(1, 1000), number(0, 1000))),
            "program": (self.program, (name,)),
            "start": (self.start, (name, rank)),
            "later": (self.later, (number(0, 1000000), name, rank)),
            "kill": (self.kill, (job,)),
            "freeze": (self.freeze, (job,)),
            "thaw": (self.thaw, (job,)),
            "run": (self.run, (ticks,)),
            "until": (self.until, (job, ticks)),
            "show": (self.show, ()),
            "chart": (self.chart, (number(1, CHART_LIMIT),)),
            "waits": (self.waits, ()),
            "things": (self.things, ()),
            "listing": (self.listing, (name,)),
            "report": (self.report, ()),
        }

    def _print(self, text):
        self.output.append(text)

    def _print_error(self, line_number, message):
        self._print(f"line {line_number}: {message}")

    # ---- reading the input

    def execute(self, text):
        """Do all commands of the text."""
        lines = [(line_number, line.split())
                 for line_number, line in enumerate(text.split("\n"), 1)]
        lines = [(line_number, words) for line_number, words in lines
                 if words and not words[0].startswith("#")]
        position = 0
        while position < len(lines):
            line_number, words = lines[position]
            position += 1
            block = None
            if words[0] == "program":
                start = position
                while position < len(lines) and lines[position][1] != ["end"]:
                    position += 1
                if position < len(lines):
                    block = lines[start:position]
                    position += 1
            try:
                self._do_command(words, block)
            except CommandError as error:
                self._print_error(line_number, error)

    def _do_command(self, words, block):
        word = words[0]
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        handler, parsers = self.commands[word]
        args = parse_fields(parsers, words[1:])
        if word == "program":
            if block is None:
                raise CommandError("program without end")
            args.append(block)
        handler(*args)

    def _program(self, key):
        if key not in self.machine.programs:
            raise CommandError(f"no program {key}")
        return self.machine.programs[key]

    def _job(self, job_number):
        if job_number > len(self.machine.jobs):
            raise CommandError(f"no job {job_number}")
        return self.machine.jobs[job_number - 1]

    def _job_not_in(self, job_number, states):
        """The job, if it is in none of these states."""
        job = self._job(job_number)
        if job.state in states:
            raise CommandError(f"job {job_number} is {job.state}")
        return job

    # ---- settings

    def policy(self, word):
        self.machine.policy = word

    def slice(self, ticks):
        self.machine.slice = ticks

    def lend(self, word):
        self.machine.lending = word == "on"

    def log(self, word):
        self.machine.logging = word == "on"

    # ---- adding things

    def lock(self, key):
        if key in self.machine.locks:
            raise CommandError(f"lock {key} is there already")
        self.machine.locks[key] = Lock(key)

    def box(self, key, size, content):
        if key in self.machine.boxes:
            raise CommandError(f"box {key} is there already")
        if content > size:
            raise CommandError(f"box {key} holds only {size}")
        self.machine.boxes[key] = Box(key, size, content)

    def program(self, key, block):
        programs = self.machine.programs
        if key in programs:
            raise CommandError(f"program {key} is there already")
        if not block:
            raise CommandError("program has no steps")
        reader = ProgramReader(self.machine)
        program = Program(key, reader.read(block))
        for line_number, message in reader.errors:
            self._print_error(line_number, message)
        if not reader.errors:
            program.measure(programs)
            programs[key] = program

    # ---- jobs

    def start(self, program_name, rank):
        job = self.machine.begin_job(self._program(program_name), rank)
        self._print(f"job {job.number} is {program_name}")

    def later(self, time, program_name, rank):
        program = self._program(program_name)
        if time < self.machine.time:
            raise CommandError(f"time {time} is over")
        self.machine.plan_job(time, program, rank)

    def kill(self, job_number):
        self.machine.kill(self._job_not_in(job_number, OVER))

    def freeze(self, job_number):
        states = OVER + (SLEEPING, WAITING, FROZEN)
        self.machine.freeze(self._job_not_in(job_number, states))

    def thaw(self, job_number):
        states = OVER + (READY, RUNNING, SLEEPING, WAITING)
        self.machine.thaw(self._job_not_in(job_number, states))

    # ---- time

    def run(self, ticks):
        for _ in range(ticks):
            self.machine.tick()

    def until(self, job_number, ticks):
        job = self._job_not_in(job_number, OVER)
        for _ in range(ticks):
            self.machine.tick()
            if job.is_over:
                self._print(f"job {job_number} {job.state} at {job.end}")
                return
        self._print(f"job {job_number} is {job.state} at {self.machine.time}")

    # ---- questions

    def show(self):
        machine = self.machine
        self._print(f"time {machine.time}, {machine.policy}")
        for index, job in enumerate(machine.processors, 1):
            text = "free"
            if job:
                text = (f"job {job.number} ({job.program.name}), "
                        f"{job.work_left} left")
            self._print(f"processor {index}: {text}")

        def in_state(state):
            return [job for job in machine.live if job.state == state]

        groups = [
            ("ready", numbers_text(machine.queue)),
            ("sleeping", ", ".join(f"{job.number} until {job.wake_time}"
                                   for job in in_state(SLEEPING))),
            ("waiting", ", ".join(f"{job.number} for {self._thing_text(job)}"
                                  for job in in_state(WAITING))),
            ("frozen", numbers_text(in_state(FROZEN))),
        ]
        for title, text in groups:
            if text:
                self._print(f"{title}: {text}")

    @staticmethod
    def _thing_text(job):
        thing = job.waits_for
        if isinstance(thing, Lock):
            return f"lock {thing.name}"
        if isinstance(thing, BoxWait):
            return f"box {thing.box.name}"
        return "its jobs"

    def chart(self, count):
        machine = self.machine
        if machine.time == 0:
            raise CommandError("no ticks yet")
        ticks = list(machine.chart)[-count:]
        self._print(f"ticks {machine.time - len(ticks)} to {machine.time - 1}")
        jobs = sorted(set().union(*ticks), key=lambda job: job.number)
        if not jobs:
            self._print("no jobs")
            return
        titles = [f"{job.number} {job.program.name}" for job in jobs]
        width = max(map(len, titles))
        for title, job in zip(titles, jobs):
            marks = "".join(tick.get(job, " ") for tick in ticks)
            self._print(f"{title:{width}} |{marks}|")

    def waits(self):
        waiting = [j for j in self.machine.live if j.state == WAITING]
        if not waiting:
            self._print("no job waits")
            return
        for job in waiting:
            thing = job.waits_for
            if isinstance(thing, Lock):
                text = f"lock {thing.name} of job {thing.holder.number}"
            elif isinstance(thing, BoxWait):
                text = (f"box {thing.box.name} to {thing.direction} "
                        f"{thing.pieces}")
            else:
                text = f"jobs {numbers_text(job.open_children())}"
            self._print(f"job {job.number} waits for {text}")
        circle = [job for job in waiting if job.waits_in_circle()]
        if circle:
            self._print(f"in a circle: {numbers_text(circle)}")

    def things(self):
        machine = self.machine
        for lock in machine.locks.values():
            text = f"job {lock.holder.number}" if lock.holder else "free"
            if lock.line:
                text += f", then {numbers_text(lock.line)}"
            self._print(f"lock {lock.name}: {text}")
        for box in machine.boxes.values():
            text = f"{box.content} of {box.size}"
            for direction, line in box.lines.items():
                if line:
                    text += f", to {direction}: {line_text(line)}"
            self._print(f"box {box.name}: {text}")
        if not machine.locks and not machine.boxes:
            self._print("no locks or boxes")

    def listing(self, key):
        program = self._program(key)
        self._print(f"program {key}")
        for step in program.steps:
            self._print("  " * (step.depth + 1) + str(step))
        self._print("end")
        self._print(f"work {program.own_work}, "
                    f"with its jobs {program.all_work}")

    def report(self):
        machine = self.machine
        jobs = machine.jobs
        over = len(jobs) - len(machine.live)
        self._print(f"time {machine.time}, {len(jobs)} jobs, {over} over")
        for job in jobs:
            at = f" at {job.end}" if job.is_over else ""
            ticks = job.ticks
            self._print(
                f"job {job.number} {job.program.name}: {job.state}{at}, "
                f"from {job.begin}, rank {job.rank}, "
                f"worked {ticks[RUNNING]}, ready {ticks[READY]}, "
                f"slept {ticks[SLEEPING]}, waited {ticks[WAITING]}, "
                f"frozen {ticks[FROZEN]}")
        for index in range(len(machine.processors)):
            busy = machine.busy_ticks[index]
            share = busy * 100 // machine.time if machine.time else 0
            self._print(f"processor {index + 1}: {busy} ticks, {share}%")
        for program in machine.programs.values():
            own = [job for job in jobs if job.program is program]
            times = [j.end - j.begin for j in own if j.state == ENDED]
            mean = sum(times) // len(times) if times else "-"
            self._print(f"program {program.name}: {len(own)} jobs, "
                        f"{len(times)} ended, mean time {mean}")


def main():
    console = Console()
    console.execute(sys.stdin.read())
    for line in console.output:
        print(line)


if __name__ == "__main__":
    main()
