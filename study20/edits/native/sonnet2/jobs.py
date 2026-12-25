"""Simulate how the processors of a computer are shared by jobs."""

import sys

MAX_NAME = 12
MAX_PROCESSORS = 8

READY = "ready"
RUNNING = "running"
SLEEPING = "sleeping"
WAITING = "waiting"
FROZEN = "frozen"
ENDED = "ended"
FAILED = "failed"
KILLED = "killed"

# The marks of a chart for the jobs that are not on a processor.
MARKS = {READY: ".", SLEEPING: "-", WAITING: "w", FROZEN: "f"}


class CommandError(Exception):
    """A command that cannot be done; the text is the message for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- input


class Line:
    def __init__(self, number: int, words: list[str]) -> None:
        self.number = number
        self.words = words


def read_lines(text: str) -> list[Line]:
    """Return the lines that count, without blank ones and comments."""
    lines: list[Line] = []
    for number, raw in enumerate(text.split("\n"), 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(number, words))
    return lines


def is_number(text: str) -> bool:
    return text != "" and all("0" <= c <= "9" for c in text)


def is_name(text: str) -> bool:
    if not 1 <= len(text) <= MAX_NAME or not "a" <= text[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" for c in text)


class Field:
    """The form of one field: a name, a number in a range, or one of some words."""

    def __init__(self, low: int = 0, high: int = 0, words: str = "") -> None:
        self.low = low
        self.high = high
        self.words = words.split()

    def accepts(self, text: str) -> bool:
        if self.words:
            return text in self.words
        if self.high > 0:
            return is_number(text) and self.low <= int(text) <= self.high
        return is_name(text)


def check_fields(form: list[Field], given: list[str]) -> None:
    if len(given) != len(form):
        raise CommandError("wrong number of fields")
    for field, text in zip(form, given):
        if not field.accepts(text):
            raise CommandError(f"bad field {text}")


NAME = Field()
JOB = Field(1, 99999)
RANK = Field(1, 9)
SWITCH = Field(words="on off")

COMMAND_FORMS = {
    "processors": [Field(1, MAX_PROCESSORS)],
    "policy": [Field(words="first turns rank")],
    "slice": [Field(1, 100)],
    "lend": [SWITCH],
    "log": [SWITCH],
    "lock": [NAME],
    "box": [NAME, Field(1, 1000), Field(0, 1000)],
    "program": [NAME],
    "start": [NAME, RANK],
    "later": [Field(0, 1000000), NAME, RANK],
    "kill": [JOB],
    "free": [JOB, NAME],
    "freeze": [JOB],
    "thaw": [JOB],
    "run": [Field(1, 100000)],
    "until": [JOB, Field(1, 100000)],
    "show": [],
    "chart": [Field(1, 60)],
    "waits": [],
    "things": [],
    "listing": [NAME],
    "report": [],
}

# The form of a kill that has a second field.
KILL_ALL_FORM = [JOB, Field(words="all")]

STEP_FORMS = {
    "work": [Field(1, 10000)],
    "sleep": [Field(1, 10000)],
    "lock": [NAME],
    "share": [NAME],
    "unlock": [NAME],
    "get": [NAME, Field(1, 1000)],
    "put": [NAME, Field(1, 1000)],
    "start": [NAME],
    "wait": [],
    "rank": [RANK],
    "repeat": [Field(1, 100)],
    "again": [],
}


# ---------------------------------------------------------------- programs


class Step:
    """One step of a program: its word, and the name and number it may have."""

    def __init__(self, word: str, name: str, number: int) -> None:
        self.word = word
        self.name = name
        self.number = number

    def text(self) -> str:
        parts = [self.word]
        if self.name != "":
            parts.append(self.name)
        if self.number > 0:
            parts.append(str(self.number))
        return " ".join(parts)


def make_step(words: list[str]) -> Step:
    name = ""
    number = 0
    for text in words[1:]:
        if is_number(text):
            number = int(text)
        else:
            name = text
    return Step(words[0], name, number)


class Program:
    def __init__(self, name: str) -> None:
        self.name = name
        self.steps: list[Step] = []
        self.own_work = 0
        self.all_work = 0

    def measure(self, programs: dict[str, "Program"]) -> None:
        """Add up the ticks of work, own ones and those with all started jobs."""
        times = [1]
        for step in self.steps:
            if step.word == "repeat":
                times.append(times[-1] * step.number)
            elif step.word == "again":
                times.pop()
            elif step.word == "work":
                self.own_work += times[-1] * step.number
                self.all_work += times[-1] * step.number
            elif step.word == "start":
                self.all_work += times[-1] * programs[step.name].all_work

    def print_listing(self) -> None:
        print(f"program {self.name}")
        depth = 1
        for step in self.steps:
            if step.word == "again":
                depth -= 1
            print("  " * depth + step.text())
            if step.word == "repeat":
                depth += 1
        print("end")
        print(f"work {self.own_work}, with its jobs {self.all_work}")


# ---------------------------------------------------------------- jobs, locks and boxes


class Loop:
    """A repeat that a job is in: where it begins and how often it is still done."""

    def __init__(self, start: int, left: int) -> None:
        self.start = start
        self.left = left


class Job:
    def __init__(self, number: int, program: Program, rank: int, begin: int) -> None:
        self.number = number
        self.program = program
        self.rank = rank
        self.begin = begin
        self.end = 0
        self.state = READY
        self.position = 0
        self.loops: list[Loop] = []
        self.work_left = 0
        self.wake_time = 0
        self.parent: Job | None = None
        self.children: list[Job] = []
        self.locks: list[Lock] = []
        # What it waits for; if it is waiting and both are None, for its children.
        self.wanted_lock: Lock | None = None
        self.wanted_box: Box | None = None
        self.wanted_step = Step("wait", "", 0)
        # How often it was put back from a processor to the queue.
        self.pushed_off = 0
        # One character for each tick since it began.
        self.marks: list[str] = []
        self.worked = 0
        self.ticks_in = {READY: 0, SLEEPING: 0, WAITING: 0, FROZEN: 0}

    def title(self) -> str:
        return f"{self.number} {self.program.name}"

    def is_over(self) -> bool:
        return self.state in (ENDED, FAILED, KILLED)

    def open_children(self) -> list["Job"]:
        return [child for child in self.children if not child.is_over()]

    def goal(self) -> str:
        """Tell what a waiting job waits for."""
        if self.wanted_lock is not None:
            return f"lock {self.wanted_lock.name}"
        if self.wanted_box is not None:
            return f"box {self.wanted_box.name}"
        return "its jobs"

    def waited_jobs(self) -> list["Job"]:
        """Return the jobs for which this one waits directly."""
        if self.state != WAITING or self.wanted_box is not None:
            return []
        if self.wanted_lock is not None:
            return list(self.wanted_lock.holders)
        return self.open_children()

    def waits_for_itself(self) -> bool:
        seen: set[int] = set()
        pending = self.waited_jobs()
        while pending:
            job = pending.pop()
            if job is self:
                return True
            if job.number not in seen:
                seen.add(job.number)
                pending.extend(job.waited_jobs())
        return False

    def mark_at(self, time: int) -> str:
        index = time - self.begin
        return self.marks[index] if 0 <= index < len(self.marks) else " "


class Lock:
    def __init__(self, name: str) -> None:
        self.name = name
        # Those who have it, in the order in which they got it.
        self.holders: list[Job] = []
        # Tells, while somebody has it, if they share it.
        self.shared = False
        self.line: list[Job] = []

    def can_be_had(self, share: bool) -> bool:
        """Tell if a job can have it now, to share it or alone."""
        return not self.holders or (share and self.shared)

    def give_to(self, job: Job, share: bool) -> None:
        self.shared = share
        self.holders.append(job)
        job.locks.append(self)


class Box:
    def __init__(self, name: str, size: int, content: int) -> None:
        self.name = name
        self.size = size
        self.content = content
        self.to_get: list[Job] = []
        self.to_put: list[Job] = []


class Processor:
    def __init__(self, number: int) -> None:
        self.number = number
        self.job: Job | None = None
        self.job_ticks = 0
        self.ticks_used = 0


class Plan:
    """A job that is to begin at a later time."""

    def __init__(self, time: int, program: Program, rank: int) -> None:
        self.time = time
        self.program = program
        self.rank = rank


# ---------------------------------------------------------------- machine


class Machine:
    """The state of the computer, and what happens in every tick."""

    def __init__(self) -> None:
        self.time = 0
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.log = False
        # Processors that are taken away keep their count of ticks.
        self.all_processors = [Processor(n) for n in range(1, MAX_PROCESSORS + 1)]
        self.processors = self.all_processors[:1]
        self.locks: dict[str, Lock] = {}
        self.boxes: dict[str, Box] = {}
        self.programs: dict[str, Program] = {}
        self.jobs: list[Job] = []
        self.live_jobs: list[Job] = []
        self.queue: list[Job] = []
        self.plans: list[Plan] = []

    def note(self, text: str) -> None:
        if self.log:
            print(f"{self.time}: {text}")

    # Changes of state

    def new_job(self, program: Program, rank: int) -> Job:
        job = Job(len(self.jobs) + 1, program, rank, self.time)
        self.jobs.append(job)
        self.live_jobs.append(job)
        self.queue.append(job)
        return job

    def make_ready(self, job: Job) -> None:
        job.state = READY
        job.wanted_lock = None
        job.wanted_box = None
        self.queue.append(job)

    def leave_processor(self, job: Job) -> None:
        for processor in self.processors:
            if processor.job is job:
                processor.job = None

    def push_off(self, job: Job) -> None:
        """Put a job from its processor back to the queue."""
        job.pushed_off += 1
        self.make_ready(job)

    def set_processors(self, count: int) -> None:
        for processor in self.processors[count:]:
            job = processor.job
            if job is not None:
                processor.job = None
                self.push_off(job)
        self.processors = self.all_processors[:count]

    def finish(self, job: Job, state: str) -> None:
        """End a job that is in no line and no queue any more."""
        job.state = state
        job.end = self.time
        self.live_jobs.remove(job)
        self.leave_processor(job)
        for lock in list(job.locks):
            self.release_lock(lock, job)
        parent = job.parent
        if parent is None or parent.state != WAITING:
            return
        if parent.goal() == "its jobs" and not parent.open_children():
            self.make_ready(parent)

    def kill(self, job: Job) -> None:
        box = job.wanted_box
        if job.state == READY:
            self.queue.remove(job)
        elif job.wanted_lock is not None:
            lock = job.wanted_lock
            lock.line.remove(job)
            self.serve_lock(lock)
        elif box is not None:
            line = box.to_get if job.wanted_step.word == "get" else box.to_put
            line.remove(job)
            self.serve_box(box)
        self.finish(job, KILLED)

    def freeze(self, job: Job) -> None:
        if job.state == READY:
            self.queue.remove(job)
        else:
            self.leave_processor(job)
        job.state = FROZEN

    # Locks and boxes

    def release_lock(self, lock: Lock, job: Job) -> None:
        """Take the lock from a job that has it."""
        lock.holders.remove(job)
        job.locks.remove(lock)
        self.serve_lock(lock)

    def serve_lock(self, lock: Lock) -> None:
        """Let the first ones in the line have the lock, as long as they can."""
        while lock.line:
            job = lock.line[0]
            share = job.wanted_step.word == "share"
            if not lock.can_be_had(share):
                return
            lock.line.pop(0)
            lock.give_to(job, share)
            self.make_ready(job)

    def serve_box(self, box: Box) -> None:
        """Let the first ones in the lines get and put, as long as it is possible."""
        while True:
            if box.to_get and box.to_get[0].wanted_step.number <= box.content:
                job = box.to_get.pop(0)
                box.content -= job.wanted_step.number
            elif box.to_put and box.to_put[0].wanted_step.number <= box.size - box.content:
                job = box.to_put.pop(0)
                box.content += job.wanted_step.number
            else:
                return
            self.make_ready(job)

    # The queue

    def counting_rank(self, job: Job) -> int:
        """Return the rank that counts: with lend on, also of those waiting for its locks."""
        rank = job.rank
        if not self.lend:
            return rank
        seen = {job.number}
        pending = [job]
        while pending:
            for lock in pending.pop().locks:
                for other in lock.line:
                    if other.number not in seen:
                        seen.add(other.number)
                        rank = max(rank, other.rank)
                        pending.append(other)
        return rank

    def next_job(self) -> Job:
        """Return the job of the queue, which is not empty, that comes next."""
        best = self.queue[0]
        if self.policy == "rank":
            best_rank = self.counting_rank(best)
            for job in self.queue:
                rank = self.counting_rank(job)
                if rank > best_rank:
                    best = job
                    best_rank = rank
        return best

    def put_on(self, processor: Processor, job: Job) -> None:
        self.queue.remove(job)
        job.state = RUNNING
        processor.job = job
        processor.job_ticks = 0
        self.note(f"job {job.number} on processor {processor.number}")

    # The ticks

    def tick(self) -> None:
        self.begin_planned()
        self.wake_sleepers()
        if self.policy == "turns":
            self.end_turns()
        elif self.policy == "rank":
            self.push_out_low_ranks()
        for processor in self.processors:
            self.use_processor(processor)
        self.count_tick()
        self.time += 1

    def begin_planned(self) -> None:
        due = [plan for plan in self.plans if plan.time == self.time]
        if not due:
            return
        self.plans = [plan for plan in self.plans if plan.time != self.time]
        for plan in due:
            job = self.new_job(plan.program, plan.rank)
            self.note(f"job {job.number} is {plan.program.name}")

    def wake_sleepers(self) -> None:
        for job in self.live_jobs:
            if job.state == SLEEPING and job.wake_time == self.time:
                self.make_ready(job)

    def end_turns(self) -> None:
        if not self.queue:
            return
        for processor in self.processors:
            job = processor.job
            if job is not None and processor.job_ticks >= self.slice:
                processor.job = None
                self.push_off(job)

    def push_out_low_ranks(self) -> None:
        while self.queue:
            lowest = self.processors[0]
            lowest_rank = 10
            for processor in self.processors:
                if processor.job is None:
                    return
                rank = self.counting_rank(processor.job)
                if rank <= lowest_rank:
                    lowest = processor
                    lowest_rank = rank
            job = self.next_job()
            if self.counting_rank(job) <= lowest_rank:
                return
            loser = lowest.job
            if loser is not None:
                self.push_off(loser)
            self.put_on(lowest, job)

    def use_processor(self, processor: Processor) -> None:
        """Give the processor jobs until one of them has work for this tick."""
        while True:
            if processor.job is None:
                if not self.queue:
                    return
                self.put_on(processor, self.next_job())
            job = processor.job
            if job is None:
                return
            while job.state == RUNNING and job.work_left == 0:
                self.do_step(job)
            if job.state == RUNNING:
                return
            processor.job = None

    def count_tick(self) -> None:
        for processor in self.processors:
            job = processor.job
            if job is not None:
                job.work_left -= 1
                job.worked += 1
                job.marks.append(str(processor.number))
                processor.job_ticks += 1
                processor.ticks_used += 1
        for job in self.live_jobs:
            if job.state != RUNNING:
                job.marks.append(MARKS[job.state])
                job.ticks_in[job.state] += 1

    # The steps

    def do_step(self, job: Job) -> None:
        if job.position == len(job.program.steps):
            self.note(f"job {job.number} ends")
            self.finish(job, ENDED)
            return
        step = job.program.steps[job.position]
        job.position += 1
        if step.word == "work":
            job.work_left = step.number
        elif step.word == "sleep":
            job.state = SLEEPING
            job.wake_time = self.time + step.number
            self.note(f"job {job.number} sleeps until {job.wake_time}")
        elif step.word == "lock" or step.word == "share":
            self.do_lock(job, self.locks[step.name], step)
        elif step.word == "unlock":
            self.do_unlock(job, self.locks[step.name])
        elif step.word == "get" or step.word == "put":
            self.do_box_step(job, self.boxes[step.name], step)
        elif step.word == "start":
            self.do_start(job, self.programs[step.name])
        elif step.word == "wait":
            if job.open_children():
                self.wait(job)
        elif step.word == "rank":
            job.rank = step.number
        elif step.word == "repeat":
            job.loops.append(Loop(job.position, step.number - 1))
        elif step.word == "again":
            loop = job.loops[-1]
            if loop.left > 0:
                loop.left -= 1
                job.position = loop.start
            else:
                job.loops.pop()

    def wait(self, job: Job) -> None:
        job.state = WAITING
        self.note(f"job {job.number} waits for {job.goal()}")

    def fail(self, job: Job, reason: str) -> None:
        self.note(f"job {job.number} fails: {reason}")
        self.finish(job, FAILED)

    def do_lock(self, job: Job, lock: Lock, step: Step) -> None:
        share = step.word == "share"
        if lock in job.locks:
            self.fail(job, f"has lock {lock.name} already")
        elif lock.can_be_had(share) and not lock.line:
            lock.give_to(job, share)
        else:
            lock.line.append(job)
            job.wanted_lock = lock
            job.wanted_step = step
            self.wait(job)

    def do_unlock(self, job: Job, lock: Lock) -> None:
        if lock in job.locks:
            self.release_lock(lock, job)
        else:
            self.fail(job, f"does not have lock {lock.name}")

    def do_box_step(self, job: Job, box: Box, step: Step) -> None:
        if step.word == "get":
            line = box.to_get
            possible = step.number <= box.content
            change = -step.number
        else:
            line = box.to_put
            possible = step.number <= box.size - box.content
            change = step.number
        if possible and not line:
            box.content += change
            self.serve_box(box)
        else:
            line.append(job)
            job.wanted_box = box
            job.wanted_step = step
            self.wait(job)

    def do_start(self, parent: Job, program: Program) -> None:
        child = self.new_job(program, parent.rank)
        child.parent = parent
        parent.children.append(child)
        self.note(f"job {parent.number} starts job {child.number} ({program.name})")


# ---------------------------------------------------------------- commands


def number_list(jobs: list[Job]) -> str:
    return ", ".join(str(job.number) for job in jobs)


def line_list(jobs: list[Job]) -> str:
    """Write the line of a lock, with a mark at those that want to share."""
    texts: list[str] = []
    for job in jobs:
        share = " (share)" if job.wanted_step.word == "share" else ""
        texts.append(f"{job.number}{share}")
    return ", ".join(texts)


def wish_list(jobs: list[Job]) -> str:
    return ", ".join(f"{job.number} ({job.wanted_step.number})" for job in jobs)


class Simulator:
    """Carries out the commands."""

    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        self.next_line = 0
        self.machine = Machine()
        self.programs = self.machine.programs
        self.handlers = {
            "processors": self.set_processors,
            "policy": self.set_policy,
            "slice": self.set_slice,
            "lend": self.set_lend,
            "log": self.set_log,
            "lock": self.add_lock,
            "box": self.add_box,
            "start": self.start_job,
            "later": self.plan_job,
            "kill": self.kill_job,
            "free": self.free_lock,
            "freeze": self.freeze_job,
            "thaw": self.thaw_job,
            "run": self.run_ticks,
            "until": self.run_until,
            "show": self.show_state,
            "chart": self.show_chart,
            "waits": self.show_waits,
            "things": self.show_things,
            "listing": self.show_listing,
            "report": self.show_report,
        }

    def run(self) -> None:
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            try:
                self.execute(line)
            except CommandError as error:
                print(f"line {line.number}: {error.message}")

    def execute(self, line: Line) -> None:
        command = line.words[0]
        fields = line.words[1:]
        if command not in COMMAND_FORMS:
            raise CommandError(f"unknown command {command}")
        if command == "program":
            block, finished = self.read_block()
            check_fields(COMMAND_FORMS[command], fields)
            if not finished:
                raise CommandError("program without end")
            self.add_program(fields[0], block)
            return
        form = COMMAND_FORMS[command]
        if command == "kill" and len(fields) == 2:
            form = KILL_ALL_FORM
        check_fields(form, fields)
        self.handlers[command](fields)

    def read_block(self) -> tuple[list[Line], bool]:
        """Take the lines up to the next end; also tell if there is one."""
        block: list[Line] = []
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            if line.words == ["end"]:
                return block, True
            block.append(line)
        return block, False

    def get_program(self, name: str) -> Program:
        if name not in self.programs:
            raise CommandError(f"no program {name}")
        return self.programs[name]

    def get_job(self, field: str) -> Job:
        number = int(field)
        if number > len(self.machine.jobs):
            raise CommandError(f"no job {number}")
        return self.machine.jobs[number - 1]

    # Settings and things

    def set_processors(self, fields: list[str]) -> None:
        self.machine.set_processors(int(fields[0]))

    def set_policy(self, fields: list[str]) -> None:
        self.machine.policy = fields[0]

    def set_slice(self, fields: list[str]) -> None:
        self.machine.slice = int(fields[0])

    def set_lend(self, fields: list[str]) -> None:
        self.machine.lend = fields[0] == "on"

    def set_log(self, fields: list[str]) -> None:
        self.machine.log = fields[0] == "on"

    def add_lock(self, fields: list[str]) -> None:
        name = fields[0]
        if name in self.machine.locks:
            raise CommandError(f"lock {name} is there already")
        self.machine.locks[name] = Lock(name)

    def add_box(self, fields: list[str]) -> None:
        name = fields[0]
        size = int(fields[1])
        content = int(fields[2])
        if name in self.machine.boxes:
            raise CommandError(f"box {name} is there already")
        if content > size:
            raise CommandError(f"box {name} holds only {size}")
        self.machine.boxes[name] = Box(name, size, content)

    # Programs

    def add_program(self, name: str, block: list[Line]) -> None:
        if name in self.programs:
            raise CommandError(f"program {name} is there already")
        if not block:
            raise CommandError("program has no steps")
        program = Program(name)
        repeats: list[int] = []
        correct = True
        for line in block:
            word = line.words[0]
            try:
                if word == "repeat":
                    repeats.append(line.number)
                self.check_step(line.words)
                if word == "again":
                    if not repeats:
                        raise CommandError("again without repeat")
                    repeats.pop()
                program.steps.append(make_step(line.words))
            except CommandError as error:
                print(f"line {line.number}: {error.message}")
                correct = False
        for number in repeats:
            print(f"line {number}: repeat without again")
        if correct and not repeats:
            program.measure(self.programs)
            self.programs[name] = program

    def check_step(self, words: list[str]) -> None:
        word = words[0]
        if word not in STEP_FORMS:
            raise CommandError(f"unknown step {word}")
        check_fields(STEP_FORMS[word], words[1:])
        if word == "lock" or word == "share" or word == "unlock":
            if words[1] not in self.machine.locks:
                raise CommandError(f"no lock {words[1]}")
        elif word == "get" or word == "put":
            if words[1] not in self.machine.boxes:
                raise CommandError(f"no box {words[1]}")
            size = self.machine.boxes[words[1]].size
            if int(words[2]) > size:
                raise CommandError(f"box {words[1]} holds only {size}")
        elif word == "start":
            self.get_program(words[1])

    def show_listing(self, fields: list[str]) -> None:
        self.get_program(fields[0]).print_listing()

    # Jobs

    def start_job(self, fields: list[str]) -> None:
        program = self.get_program(fields[0])
        job = self.machine.new_job(program, int(fields[1]))
        print(f"job {job.number} is {program.name}")

    def plan_job(self, fields: list[str]) -> None:
        program = self.get_program(fields[1])
        time = int(fields[0])
        if time < self.machine.time:
            raise CommandError(f"time {time} is over")
        self.machine.plans.append(Plan(time, program, int(fields[2])))

    def kill_job(self, fields: list[str]) -> None:
        job = self.get_job(fields[0])
        if job.is_over():
            raise CommandError(f"job {job.number} is {job.state}")
        if len(fields) == 2:
            self.kill_with_descendants(job)
        else:
            self.machine.kill(job)

    def kill_with_descendants(self, first: Job) -> None:
        """Kill a job and all that come from it and are not over, by number."""
        family = [first]
        # The list grows while it is gone through, down to the last generation.
        place = 0
        while place < len(family):
            family.extend(family[place].children)
            place += 1
        numbers = sorted(job.number for job in family if not job.is_over())
        for number in numbers:
            self.machine.kill(self.machine.jobs[number - 1])
        print(f"{len(numbers)} jobs killed")

    def free_lock(self, fields: list[str]) -> None:
        job = self.get_job(fields[0])
        name = fields[1]
        if name not in self.machine.locks:
            raise CommandError(f"no lock {name}")
        lock = self.machine.locks[name]
        if lock not in job.locks:
            raise CommandError(f"job {job.number} does not have lock {name}")
        self.machine.release_lock(lock, job)

    def freeze_job(self, fields: list[str]) -> None:
        job = self.get_job(fields[0])
        if job.state != READY and job.state != RUNNING:
            raise CommandError(f"job {job.number} is {job.state}")
        self.machine.freeze(job)

    def thaw_job(self, fields: list[str]) -> None:
        job = self.get_job(fields[0])
        if job.state != FROZEN:
            raise CommandError(f"job {job.number} is {job.state}")
        self.machine.make_ready(job)

    # Time

    def run_ticks(self, fields: list[str]) -> None:
        for _ in range(int(fields[0])):
            self.machine.tick()

    def run_until(self, fields: list[str]) -> None:
        job = self.get_job(fields[0])
        if job.is_over():
            raise CommandError(f"job {job.number} is {job.state}")
        for _ in range(int(fields[1])):
            self.machine.tick()
            if job.is_over():
                print(f"job {job.number} {job.state} at {job.end}")
                return
        print(f"job {job.number} is {job.state} at {self.machine.time}")

    # Reports

    def show_state(self, fields: list[str]) -> None:
        machine = self.machine
        print(f"time {machine.time}, {machine.policy}")
        for processor in machine.processors:
            job = processor.job
            if job is None:
                print(f"processor {processor.number}: free")
            else:
                print(
                    f"processor {processor.number}: job {job.number} "
                    f"({job.program.name}), {job.work_left} left"
                )
        if machine.queue:
            print(f"ready: {number_list(machine.queue)}")
        sleeping = self.jobs_in_state(SLEEPING)
        if sleeping:
            texts = [f"{job.number} until {job.wake_time}" for job in sleeping]
            print(f"sleeping: {', '.join(texts)}")
        waiting = self.jobs_in_state(WAITING)
        if waiting:
            texts = [f"{job.number} for {job.goal()}" for job in waiting]
            print(f"waiting: {', '.join(texts)}")
        frozen = self.jobs_in_state(FROZEN)
        if frozen:
            print(f"frozen: {number_list(frozen)}")

    def jobs_in_state(self, state: str) -> list[Job]:
        return [job for job in self.machine.live_jobs if job.state == state]

    def show_chart(self, fields: list[str]) -> None:
        end = self.machine.time
        if end == 0:
            raise CommandError("no ticks yet")
        start = max(0, end - int(fields[0]))
        print(f"ticks {start} to {end - 1}")
        shown = [
            job for job in self.machine.jobs if job.marks and job.begin + len(job.marks) > start
        ]
        if not shown:
            print("no jobs")
            return
        width = max(len(job.title()) for job in shown)
        for job in shown:
            marks = "".join(job.mark_at(time) for time in range(start, end))
            print(f"{job.title().ljust(width)} |{marks}|")

    def show_waits(self, fields: list[str]) -> None:
        waiting = self.jobs_in_state(WAITING)
        if not waiting:
            print("no job waits")
            return
        for job in waiting:
            text = f"job {job.number} waits for "
            if job.wanted_box is not None:
                step = job.wanted_step
                text += f"{job.goal()} to {step.word} {step.number}"
            elif job.wanted_lock is not None:
                holders = job.waited_jobs()
                of_what = "jobs" if len(holders) > 1 else "job"
                text += f"{job.goal()} of {of_what} {number_list(holders)}"
            else:
                text += f"jobs {number_list(job.waited_jobs())}"
            print(text)
        circle = [job for job in waiting if job.waits_for_itself()]
        if circle:
            print(f"in a circle: {number_list(circle)}")

    def show_things(self, fields: list[str]) -> None:
        machine = self.machine
        if not machine.locks and not machine.boxes:
            print("no locks or boxes")
        for lock in machine.locks.values():
            text = f"lock {lock.name}: "
            if not lock.holders:
                text += "free"
            elif lock.shared:
                text += f"shared by {number_list(lock.holders)}"
            else:
                text += f"job {lock.holders[0].number}"
            if lock.line:
                text += f", then {line_list(lock.line)}"
            print(text)
        for box in machine.boxes.values():
            text = f"box {box.name}: {box.content} of {box.size}"
            if box.to_get:
                text += f", to get: {wish_list(box.to_get)}"
            if box.to_put:
                text += f", to put: {wish_list(box.to_put)}"
            print(text)

    def show_report(self, fields: list[str]) -> None:
        machine = self.machine
        over = sum(1 for job in machine.jobs if job.is_over())
        print(f"time {machine.time}, {len(machine.jobs)} jobs, {over} over")
        for job in machine.jobs:
            state = f"{job.state} at {job.end}" if job.is_over() else job.state
            pushed = f", pushed off {job.pushed_off} times" if job.pushed_off > 0 else ""
            print(
                f"job {job.title()}: {state}, from {job.begin}, rank {job.rank}, "
                f"worked {job.worked}, ready {job.ticks_in[READY]}, "
                f"slept {job.ticks_in[SLEEPING]}, waited {job.ticks_in[WAITING]}, "
                f"frozen {job.ticks_in[FROZEN]}{pushed}"
            )
        for processor in machine.processors:
            used = processor.ticks_used
            share = 0 if machine.time == 0 else used * 100 // machine.time
            print(f"processor {processor.number}: {used} ticks, {share}%")
        for program in self.programs.values():
            jobs = [job for job in machine.jobs if job.program is program]
            times = [job.end - job.begin for job in jobs if job.state == ENDED]
            mean = str(sum(times) // len(times)) if times else "-"
            print(
                f"program {program.name}: {len(jobs)} jobs, "
                f"{len(times)} ended, mean time {mean}"
            )


def main() -> None:
    Simulator(read_lines(sys.stdin.read())).run()


if __name__ == "__main__":
    main()
