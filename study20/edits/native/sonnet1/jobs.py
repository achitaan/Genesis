"""Simulate how the processors of a computer are shared by jobs."""

import sys

NAME_LENGTH = 12
MOST_PROCESSORS = 8

# The fields of every command, named by their form.
FORMS = {
    "processors": "PROCESSORS",
    "policy": "POLICY",
    "slice": "SLICE",
    "lend": "SWITCH",
    "log": "SWITCH",
    "lock": "NAME",
    "box": "NAME SIZE CONTENT",
    "program": "NAME",
    "start": "PROGRAM RANK",
    "later": "TIME PROGRAM RANK",
    "kill": "JOB",
    "free": "JOB LOCK",
    "freeze": "JOB",
    "thaw": "JOB",
    "run": "TICKS",
    "until": "JOB TICKS",
    "show": "",
    "chart": "WIDTH",
    "waits": "",
    "things": "",
    "listing": "PROGRAM",
    "report": "",
}

# The fields of every step of a program.
STEP_FORMS = {
    "work": "LENGTH",
    "sleep": "LENGTH",
    "lock": "LOCK",
    "share": "LOCK",
    "unlock": "LOCK",
    "get": "BOX PIECES",
    "put": "BOX PIECES",
    "start": "PROGRAM",
    "wait": "",
    "rank": "RANK",
    "repeat": "TIMES",
    "again": "",
}

NAME_FIELDS = ["NAME", "LOCK", "BOX", "PROGRAM"]

WORD_FIELDS = {
    "POLICY": ["first", "turns", "rank"],
    "SWITCH": ["on", "off"],
    "ALL": ["all"],
}

NUMBER_FIELDS = {
    "PROCESSORS": (1, MOST_PROCESSORS),
    "SLICE": (1, 100),
    "SIZE": (1, 1000),
    "CONTENT": (0, 1000),
    "RANK": (1, 9),
    "TIME": (0, 1000000),
    "JOB": (1, 99999),
    "TICKS": (1, 100000),
    "WIDTH": (1, 60),
    "LENGTH": (1, 10000),
    "PIECES": (1, 1000),
    "TIMES": (1, 100),
}

# The states of a job.
READY = "ready"
RUNNING = "running"
SLEEPING = "sleeping"
WAITING = "waiting"
FROZEN = "frozen"
ENDED = "ended"
FAILED = "failed"
KILLED = "killed"

# The marks of a chart; a job on a processor has the number of it instead.
MARKS = {READY: ".", SLEEPING: "-", WAITING: "w", FROZEN: "f"}


class CommandError(Exception):
    """A command cannot be done; the message says why."""


# ---------------------------------------------------------------- fields


def in_range(field: str, low: int, high: int) -> bool:
    if not field.isdigit():
        return False
    digits = field.lstrip("0")
    return len(digits) <= 9 and low <= int(field) <= high


def is_name(field: str) -> bool:
    if len(field) > NAME_LENGTH or not "a" <= field[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" for c in field)


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort in WORD_FIELDS:
        return field in WORD_FIELDS[sort]
    low, high = NUMBER_FIELDS[sort]
    return in_range(field, low, high)


def check_form(form: str, args: list[str]) -> None:
    """Check the number of the fields and then every single one."""
    sorts = form.split()
    if len(sorts) != len(args):
        raise CommandError("wrong number of fields")
    for sort, field in zip(sorts, args):
        if not field_is_right(sort, field):
            raise CommandError(f"bad field {field}")


# ---------------------------------------------------------------- things


class Step:
    """A step of a program; name and number are its fields, if it has them."""

    def __init__(self, word: str, name: str, number: int) -> None:
        self.word = word
        self.name = name
        self.number = number

    def text(self) -> str:
        parts = [self.word]
        if self.name:
            parts.append(self.name)
        if self.number > 0:
            parts.append(str(self.number))
        return " ".join(parts)


class Program:
    def __init__(self, name: str, steps: list[Step]) -> None:
        self.name = name
        self.steps = steps
        self.own_work = 0
        self.all_work = 0


class Job:
    def __init__(self, number: int, program: Program, rank: int, begin: int) -> None:
        self.number = number
        self.program = program
        self.rank = rank
        self.begin = begin
        self.end = 0
        self.state = READY
        self.parent: Job | None = None
        self.children: list[Job] = []
        self.locks: list[Lock] = []
        # Where it is in its program: the next step, and for every repeat
        # around it the place of its first step and the rounds left.
        self.position = 0
        self.loop_starts: list[int] = []
        self.loop_rounds: list[int] = []
        self.work_left = 0
        self.wake_time = 0
        self.ticks_on_processor = 0
        # What it is waiting for; none of them means its children.
        self.wanted_lock: Lock | None = None
        self.wants_to_share = False
        self.wanted_box: Box | None = None
        self.wanted_pieces = 0
        self.wants_to_get = False
        # One mark for every tick from its begin on.
        self.marks: list[str] = []
        self.ticks_worked = 0
        # How often it was put back from a processor to the queue.
        self.times_pushed_off = 0
        self.ticks_in_state = {READY: 0, SLEEPING: 0, WAITING: 0, FROZEN: 0}

    def is_over(self) -> bool:
        return self.state in (ENDED, FAILED, KILLED)

    def open_children(self) -> list["Job"]:
        return [child for child in self.children if not child.is_over()]

    def waits_for_children(self) -> bool:
        return self.state == WAITING and self.wanted_lock is None and self.wanted_box is None


class Lock:
    def __init__(self, name: str) -> None:
        self.name = name
        # The jobs that have it, in the order in which they got it; more
        # than one only if it is shared.
        self.owners: list[Job] = []
        self.shared = False
        self.line: list[Job] = []

    def can_be_had(self, share: bool) -> bool:
        """Tell if one more job can have it, alone or shared."""
        return not self.owners or (share and self.shared)


class Box:
    def __init__(self, name: str, size: int, content: int) -> None:
        self.name = name
        self.size = size
        self.content = content
        self.getters: list[Job] = []
        self.putters: list[Job] = []


class Processor:
    def __init__(self, number: int) -> None:
        self.number = number
        self.job: Job | None = None
        self.ticks = 0


class Plan:
    """A job that is planned for a later time."""

    def __init__(self, time: int, program: Program, rank: int) -> None:
        self.time = time
        self.program = program
        self.rank = rank


def job_numbers(jobs: list[Job]) -> str:
    return ", ".join(str(job.number) for job in jobs)


# ---------------------------------------------------------------- computer


class Computer:
    def __init__(self) -> None:
        self.time = 0
        self.policy = "first"
        self.slice = 3
        self.lend = False
        self.log = False
        # All processors that can be there; only the first ones are in use.
        self.all_processors = [Processor(i + 1) for i in range(MOST_PROCESSORS)]
        self.processors = self.all_processors[:1]
        self.locks: dict[str, Lock] = {}
        self.boxes: dict[str, Box] = {}
        self.programs: dict[str, Program] = {}
        self.jobs: list[Job] = []
        self.active: list[Job] = []
        self.queue: list[Job] = []
        self.plans: list[Plan] = []
        self.output: list[str] = []

    def say(self, text: str) -> None:
        self.output.append(text)

    def note(self, text: str) -> None:
        """Print a line of the log."""
        if self.log:
            self.say(f"{self.time}: {text}")

    # ------------------------------------------------------------ jobs

    def new_job(self, program: Program, rank: int) -> Job:
        job = Job(len(self.jobs) + 1, program, rank, self.time)
        self.jobs.append(job)
        self.active.append(job)
        self.make_ready(job)
        return job

    def make_ready(self, job: Job) -> None:
        job.state = READY
        job.wanted_lock = None
        job.wanted_box = None
        self.queue.append(job)

    def push_off(self, job: Job) -> None:
        """Put a job that loses its processor back into the queue."""
        job.times_pushed_off += 1
        self.make_ready(job)

    def leave_processor(self, job: Job) -> None:
        for processor in self.processors:
            if processor.job is job:
                processor.job = None

    def rank_that_counts(self, job: Job) -> int:
        if not self.lend or not job.locks:
            return job.rank
        highest = job.rank
        seen = {job.number}
        found = [job]
        for holder in found:
            for lock in holder.locks:
                for other in lock.line:
                    if other.number not in seen:
                        seen.add(other.number)
                        found.append(other)
                        highest = max(highest, other.rank)
        return highest

    def next_job(self) -> Job:
        """Return the job of the queue whose turn it is; there must be one."""
        best = self.queue[0]
        if self.policy == "rank":
            best_rank = self.rank_that_counts(best)
            for job in self.queue:
                rank = self.rank_that_counts(job)
                if rank > best_rank:
                    best = job
                    best_rank = rank
        return best

    def put_on_processor(self, job: Job, processor: Processor) -> None:
        self.queue.remove(job)
        job.state = RUNNING
        job.ticks_on_processor = 0
        processor.job = job
        self.note(f"job {job.number} on processor {processor.number}")

    def finish(self, job: Job, state: str) -> None:
        """Do what is to be done when a job is over, for any reason."""
        job.state = state
        job.end = self.time
        self.active.remove(job)
        while job.locks:
            self.give_back(job, job.locks[0])
        parent = job.parent
        if parent is not None and parent.waits_for_children() and not parent.open_children():
            self.make_ready(parent)

    def give_lock(self, job: Job, lock: Lock, share: bool) -> None:
        lock.owners.append(job)
        lock.shared = share
        job.locks.append(lock)

    def give_back(self, job: Job, lock: Lock) -> None:
        job.locks.remove(lock)
        lock.owners.remove(job)
        self.serve_lock(lock)

    def serve_lock(self, lock: Lock) -> None:
        """Let jobs in the line of a lock have it as long as possible."""
        while lock.line and lock.can_be_had(lock.line[0].wants_to_share):
            job = lock.line.pop(0)
            self.give_lock(job, lock, job.wants_to_share)
            self.make_ready(job)

    def serve_box(self, box: Box) -> None:
        """Let jobs in the lines of a box get and put as long as possible."""
        while True:
            if box.getters and box.getters[0].wanted_pieces <= box.content:
                job = box.getters.pop(0)
                box.content -= job.wanted_pieces
            elif box.putters and box.content + box.putters[0].wanted_pieces <= box.size:
                job = box.putters.pop(0)
                box.content += job.wanted_pieces
            else:
                return
            self.make_ready(job)

    # ------------------------------------------------------------ steps

    def do_steps(self, job: Job) -> None:
        """Do steps until the job has work to do or is not running any more."""
        steps = job.program.steps
        while job.state == RUNNING and job.work_left == 0:
            if job.position == len(steps):
                self.note(f"job {job.number} ends")
                self.finish(job, ENDED)
                return
            step = steps[job.position]
            job.position += 1
            self.do_step(job, step)

    def do_step(self, job: Job, step: Step) -> None:
        if step.word == "work":
            job.work_left = step.number
        elif step.word == "sleep":
            job.state = SLEEPING
            job.wake_time = self.time + step.number
            self.note(f"job {job.number} sleeps until {job.wake_time}")
        elif step.word == "lock":
            self.take_lock(job, self.locks[step.name], False)
        elif step.word == "share":
            self.take_lock(job, self.locks[step.name], True)
        elif step.word == "unlock":
            lock = self.locks[step.name]
            if lock in job.locks:
                self.give_back(job, lock)
            else:
                self.fail(job, f"does not have lock {lock.name}")
        elif step.word == "get":
            self.use_box(job, self.boxes[step.name], step.number, True)
        elif step.word == "put":
            self.use_box(job, self.boxes[step.name], step.number, False)
        elif step.word == "start":
            child = self.new_job(self.programs[step.name], job.rank)
            child.parent = job
            job.children.append(child)
            self.note(f"job {job.number} starts job {child.number} ({step.name})")
        elif step.word == "wait":
            if job.open_children():
                job.state = WAITING
                self.note(f"job {job.number} waits for its jobs")
        elif step.word == "rank":
            job.rank = step.number
        elif step.word == "repeat":
            job.loop_starts.append(job.position)
            job.loop_rounds.append(step.number)
        elif step.word == "again":
            job.loop_rounds[-1] -= 1
            if job.loop_rounds[-1] > 0:
                job.position = job.loop_starts[-1]
            else:
                job.loop_starts.pop()
                job.loop_rounds.pop()

    def fail(self, job: Job, reason: str) -> None:
        self.note(f"job {job.number} fails: {reason}")
        self.finish(job, FAILED)

    def take_lock(self, job: Job, lock: Lock, share: bool) -> None:
        if lock in job.locks:
            self.fail(job, f"has lock {lock.name} already")
        elif lock.can_be_had(share) and not (share and lock.line):
            self.give_lock(job, lock, share)
        else:
            job.state = WAITING
            job.wanted_lock = lock
            job.wants_to_share = share
            lock.line.append(job)
            self.note(f"job {job.number} waits for lock {lock.name}")

    def use_box(self, job: Job, box: Box, pieces: int, getting: bool) -> None:
        line = box.getters if getting else box.putters
        change = -pieces if getting else pieces
        if not line and 0 <= box.content + change <= box.size:
            box.content += change
            self.serve_box(box)
            return
        job.state = WAITING
        job.wanted_box = box
        job.wanted_pieces = pieces
        job.wants_to_get = getting
        line.append(job)
        self.note(f"job {job.number} waits for box {box.name}")

    # ------------------------------------------------------------ ticks

    def tick(self) -> None:
        self.begin_planned_jobs()
        self.wake_sleeping_jobs()
        if self.policy == "turns":
            self.end_turns()
        elif self.policy == "rank":
            self.prefer_higher_ranks()
        for processor in self.processors:
            self.use_processor(processor)
        self.count_tick()
        self.time += 1

    def begin_planned_jobs(self) -> None:
        due = [plan for plan in self.plans if plan.time == self.time]
        if not due:
            return
        self.plans = [plan for plan in self.plans if plan.time != self.time]
        for plan in due:
            job = self.new_job(plan.program, plan.rank)
            self.note(f"job {job.number} is {plan.program.name}")

    def wake_sleeping_jobs(self) -> None:
        for job in self.active:
            if job.state == SLEEPING and job.wake_time == self.time:
                self.make_ready(job)

    def end_turns(self) -> None:
        if not self.queue:
            return
        for processor in self.processors:
            job = processor.job
            if job is not None and job.ticks_on_processor >= self.slice:
                processor.job = None
                self.push_off(job)

    def prefer_higher_ranks(self) -> None:
        while self.queue:
            lowest: Processor | None = None
            lowest_rank = 0
            for processor in self.processors:
                job = processor.job
                if job is None:
                    return
                rank = self.rank_that_counts(job)
                if lowest is None or rank <= lowest_rank:
                    lowest = processor
                    lowest_rank = rank
            best = self.next_job()
            if lowest is None or self.rank_that_counts(best) <= lowest_rank:
                return
            if lowest.job is not None:
                self.push_off(lowest.job)
            self.put_on_processor(best, lowest)

    def use_processor(self, processor: Processor) -> None:
        """Give the processor a job that has work for this tick, if possible."""
        while True:
            if processor.job is None:
                if not self.queue:
                    return
                self.put_on_processor(self.next_job(), processor)
            job = processor.job
            if job is not None:
                self.do_steps(job)
                if job.state == RUNNING:
                    return
                processor.job = None

    def count_tick(self) -> None:
        for processor in self.processors:
            job = processor.job
            if job is not None:
                processor.ticks += 1
                job.work_left -= 1
                job.ticks_on_processor += 1
                job.ticks_worked += 1
                job.marks.append(str(processor.number))
        for job in self.active:
            if job.state != RUNNING:
                job.ticks_in_state[job.state] += 1
                job.marks.append(MARKS[job.state])

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        """Do any command but program."""
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        form = FORMS[command]
        if command == "kill" and len(args) == 2:
            form = "JOB ALL"
        check_form(form, args)

        if command == "processors":
            self.set_processors(int(args[0]))
        elif command == "policy":
            self.policy = args[0]
        elif command == "slice":
            self.slice = int(args[0])
        elif command == "lend":
            self.lend = args[0] == "on"
        elif command == "log":
            self.log = args[0] == "on"
        elif command == "lock":
            self.add_lock(args[0])
        elif command == "box":
            self.add_box(args[0], int(args[1]), int(args[2]))
        elif command == "start":
            job = self.new_job(self.find_program(args[0]), int(args[1]))
            self.say(f"job {job.number} is {job.program.name}")
        elif command == "later":
            self.plan(int(args[0]), self.find_program(args[1]), int(args[2]))
        elif command == "kill":
            job = self.find_job(int(args[0]))
            if len(args) == 2:
                self.kill_family(job)
            else:
                self.kill(job)
        elif command == "free":
            self.free(self.find_job(int(args[0])), args[1])
        elif command == "freeze":
            self.freeze(self.find_job(int(args[0])))
        elif command == "thaw":
            self.thaw(self.find_job(int(args[0])))
        elif command == "run":
            for _ in range(int(args[0])):
                self.tick()
        elif command == "until":
            self.run_until(self.find_job(int(args[0])), int(args[1]))
        elif command == "show":
            self.show()
        elif command == "chart":
            self.chart(int(args[0]))
        elif command == "waits":
            self.show_waits()
        elif command == "things":
            self.show_things()
        elif command == "listing":
            self.show_program(self.find_program(args[0]))
        elif command == "report":
            self.report()

    def find_program(self, name: str) -> Program:
        if name not in self.programs:
            raise CommandError(f"no program {name}")
        return self.programs[name]

    def find_job(self, number: int) -> Job:
        if number > len(self.jobs):
            raise CommandError(f"no job {number}")
        return self.jobs[number - 1]

    def set_processors(self, count: int) -> None:
        removed = self.processors[count:]
        self.processors = self.all_processors[:count]
        for processor in removed:
            job = processor.job
            if job is not None:
                processor.job = None
                self.push_off(job)

    def add_lock(self, name: str) -> None:
        if name in self.locks:
            raise CommandError(f"lock {name} is there already")
        self.locks[name] = Lock(name)

    def add_box(self, name: str, size: int, content: int) -> None:
        if name in self.boxes:
            raise CommandError(f"box {name} is there already")
        if content > size:
            raise CommandError(f"box {name} holds only {size}")
        self.boxes[name] = Box(name, size, content)

    def plan(self, time: int, program: Program, rank: int) -> None:
        if time < self.time:
            raise CommandError(f"time {time} is over")
        self.plans.append(Plan(time, program, rank))

    def check_not_over(self, job: Job) -> None:
        if job.is_over():
            raise CommandError(f"job {job.number} is {job.state}")

    def kill(self, job: Job) -> None:
        self.check_not_over(job)
        if job.state == READY:
            self.queue.remove(job)
        elif job.state == RUNNING:
            self.leave_processor(job)
        elif job.state == WAITING:
            self.leave_line(job)
        self.finish(job, KILLED)

    def kill_family(self, job: Job) -> None:
        """Kill the job and all jobs that come from it."""
        self.check_not_over(job)
        family = [job]
        for member in family:
            family.extend(member.children)
        open_jobs = [member for member in family if not member.is_over()]
        open_jobs.sort(key=lambda member: member.number)
        for member in open_jobs:
            self.kill(member)
        self.say(f"{len(open_jobs)} jobs killed")

    def free(self, job: Job, name: str) -> None:
        if name not in self.locks:
            raise CommandError(f"no lock {name}")
        lock = self.locks[name]
        if lock not in job.locks:
            raise CommandError(f"job {job.number} does not have lock {name}")
        self.give_back(job, lock)

    def leave_line(self, job: Job) -> None:
        lock = job.wanted_lock
        box = job.wanted_box
        if lock is not None:
            lock.line.remove(job)
            self.serve_lock(lock)
        elif box is not None:
            line = box.getters if job.wants_to_get else box.putters
            line.remove(job)
            self.serve_box(box)

    def freeze(self, job: Job) -> None:
        if job.state == READY:
            self.queue.remove(job)
        elif job.state == RUNNING:
            self.leave_processor(job)
        else:
            raise CommandError(f"job {job.number} is {job.state}")
        job.state = FROZEN

    def thaw(self, job: Job) -> None:
        if job.state != FROZEN:
            raise CommandError(f"job {job.number} is {job.state}")
        self.make_ready(job)

    def run_until(self, job: Job, most: int) -> None:
        self.check_not_over(job)
        for _ in range(most):
            self.tick()
            if job.is_over():
                self.say(f"job {job.number} {job.state} at {job.end}")
                return
        self.say(f"job {job.number} is {job.state} at {self.time}")

    # ------------------------------------------------------------ programs

    def add_program(self, args: list[str], block: list[tuple[int, str]], closed: bool) -> None:
        check_form(FORMS["program"], args)
        if not closed:
            raise CommandError("program without end")
        name = args[0]
        if name in self.programs:
            raise CommandError(f"program {name} is there already")
        if not block:
            raise CommandError("program has no steps")

        steps: list[Step] = []
        open_repeats: list[int] = []
        has_errors = False
        for number, line in block:
            words = line.split()
            if words[0] == "repeat":
                open_repeats.append(number)
            try:
                steps.append(self.read_step(words, len(open_repeats)))
                if words[0] == "again":
                    open_repeats.pop()
            except CommandError as error:
                self.say(f"line {number}: {error}")
                has_errors = True
        for number in open_repeats:
            self.say(f"line {number}: repeat without again")
            has_errors = True
        if not has_errors:
            program = Program(name, steps)
            self.measure(program)
            self.programs[name] = program

    def read_step(self, words: list[str], open_repeats: int) -> Step:
        word = words[0]
        if word not in STEP_FORMS:
            raise CommandError(f"unknown step {word}")
        form = STEP_FORMS[word]
        check_form(form, words[1:])
        name = ""
        number = 0
        for sort, field in zip(form.split(), words[1:]):
            if sort in NAME_FIELDS:
                name = field
            else:
                number = int(field)
        if "LOCK" in form and name not in self.locks:
            raise CommandError(f"no lock {name}")
        if "BOX" in form:
            if name not in self.boxes:
                raise CommandError(f"no box {name}")
            if number > self.boxes[name].size:
                raise CommandError(f"box {name} holds only {self.boxes[name].size}")
        if "PROGRAM" in form and name not in self.programs:
            raise CommandError(f"no program {name}")
        if word == "again" and open_repeats == 0:
            raise CommandError("again without repeat")
        return Step(word, name, number)

    def measure(self, program: Program) -> None:
        """Calculate how much work a job of the program does."""
        rounds = [1]
        for step in program.steps:
            if step.word == "repeat":
                rounds.append(rounds[-1] * step.number)
            elif step.word == "again":
                rounds.pop()
            elif step.word == "work":
                program.own_work += rounds[-1] * step.number
                program.all_work += rounds[-1] * step.number
            elif step.word == "start":
                program.all_work += rounds[-1] * self.programs[step.name].all_work

    def show_program(self, program: Program) -> None:
        self.say(f"program {program.name}")
        depth = 1
        for step in program.steps:
            if step.word == "again":
                depth -= 1
            self.say("  " * depth + step.text())
            if step.word == "repeat":
                depth += 1
        self.say("end")
        self.say(f"work {program.own_work}, with its jobs {program.all_work}")

    # ------------------------------------------------------------ questions

    def jobs_in_state(self, state: str) -> list[Job]:
        return [job for job in self.active if job.state == state]

    def say_list(self, title: str, parts: list[str]) -> None:
        if parts:
            self.say(f"{title}: " + ", ".join(parts))

    def show(self) -> None:
        self.say(f"time {self.time}, {self.policy}")
        for processor in self.processors:
            job = processor.job
            if job is None:
                self.say(f"processor {processor.number}: free")
            else:
                self.say(f"processor {processor.number}: job {job.number}"
                         f" ({job.program.name}), {job.work_left} left")
        self.say_list("ready", [str(job.number) for job in self.queue])
        self.say_list("sleeping", [f"{job.number} until {job.wake_time}"
                                   for job in self.jobs_in_state(SLEEPING)])
        self.say_list("waiting", [f"{job.number} for {self.wanted_thing(job)}"
                                  for job in self.jobs_in_state(WAITING)])
        self.say_list("frozen", [str(job.number) for job in self.jobs_in_state(FROZEN)])

    def wanted_thing(self, job: Job) -> str:
        if job.wanted_lock is not None:
            return f"lock {job.wanted_lock.name}"
        if job.wanted_box is not None:
            return f"box {job.wanted_box.name}"
        return "its jobs"

    def chart(self, width: int) -> None:
        if self.time == 0:
            raise CommandError("no ticks yet")
        first = max(0, self.time - width)
        self.say(f"ticks {first} to {self.time - 1}")
        titles: list[str] = []
        rows: list[str] = []
        for job in self.jobs:
            if job.begin + len(job.marks) <= first or not job.marks:
                continue
            before = " " * max(0, job.begin - first)
            marks = "".join(job.marks[max(0, first - job.begin):])
            titles.append(f"{job.number} {job.program.name}")
            rows.append((before + marks).ljust(self.time - first))
        if not titles:
            self.say("no jobs")
            return
        longest = max(len(title) for title in titles)
        for title, row in zip(titles, rows):
            self.say(f"{title.ljust(longest)} |{row}|")

    def waited_for(self, job: Job) -> list[Job]:
        """Return the jobs for which this one waits directly."""
        if job.wanted_lock is not None:
            return job.wanted_lock.owners[:]
        if job.waits_for_children():
            return job.open_children()
        return []

    def waits_for_itself(self, job: Job) -> bool:
        seen: set[int] = set()
        found = self.waited_for(job)
        while found:
            other = found.pop()
            if other is job:
                return True
            if other.number not in seen:
                seen.add(other.number)
                found.extend(self.waited_for(other))
        return False

    def show_waits(self) -> None:
        waiting = self.jobs_in_state(WAITING)
        if not waiting:
            self.say("no job waits")
        for job in waiting:
            others = job_numbers(self.waited_for(job))
            text = f"job {job.number} waits for "
            if job.wanted_lock is not None:
                word = "jobs" if len(job.wanted_lock.owners) > 1 else "job"
                text += f"lock {job.wanted_lock.name} of {word} {others}"
            elif job.wanted_box is not None:
                action = "get" if job.wants_to_get else "put"
                text += f"box {job.wanted_box.name} to {action} {job.wanted_pieces}"
            else:
                text += f"jobs {others}"
            self.say(text)
        circle = [job for job in waiting if self.waits_for_itself(job)]
        if circle:
            self.say("in a circle: " + job_numbers(circle))

    def show_things(self) -> None:
        if not self.locks and not self.boxes:
            self.say("no locks or boxes")
        for lock in self.locks.values():
            text = f"lock {lock.name}: {self.holders(lock)}"
            if lock.line:
                text += ", then " + self.lock_line(lock.line)
            self.say(text)
        for box in self.boxes.values():
            text = f"box {box.name}: {box.content} of {box.size}"
            if box.getters:
                text += ", to get: " + self.wanted_pieces(box.getters)
            if box.putters:
                text += ", to put: " + self.wanted_pieces(box.putters)
            self.say(text)

    def holders(self, lock: Lock) -> str:
        if not lock.owners:
            return "free"
        if lock.shared:
            return "shared by " + job_numbers(lock.owners)
        return "job " + job_numbers(lock.owners)

    def lock_line(self, line: list[Job]) -> str:
        parts: list[str] = []
        for job in line:
            mark = " (share)" if job.wants_to_share else ""
            parts.append(f"{job.number}{mark}")
        return ", ".join(parts)

    def wanted_pieces(self, line: list[Job]) -> str:
        return ", ".join(f"{job.number} ({job.wanted_pieces})" for job in line)

    def report(self) -> None:
        over = len(self.jobs) - len(self.active)
        self.say(f"time {self.time}, {len(self.jobs)} jobs, {over} over")
        for job in self.jobs:
            state = f"{job.state} at {job.end}" if job.is_over() else job.state
            ticks = job.ticks_in_state
            pushed = ""
            if job.times_pushed_off > 0:
                pushed = f", pushed off {job.times_pushed_off} times"
            self.say(f"job {job.number} {job.program.name}: {state}, from {job.begin},"
                     f" rank {job.rank}, worked {job.ticks_worked}, ready {ticks[READY]},"
                     f" slept {ticks[SLEEPING]}, waited {ticks[WAITING]},"
                     f" frozen {ticks[FROZEN]}{pushed}")
        for processor in self.processors:
            share = 0 if self.time == 0 else processor.ticks * 100 // self.time
            self.say(f"processor {processor.number}: {processor.ticks} ticks, {share}%")
        for program in self.programs.values():
            jobs = [job for job in self.jobs if job.program is program]
            times = [job.end - job.begin for job in jobs if job.state == ENDED]
            mean = str(sum(times) // len(times)) if times else "-"
            self.say(f"program {program.name}: {len(jobs)} jobs, {len(times)} ended,"
                     f" mean time {mean}")


# ---------------------------------------------------------------- input


def is_ignored(line: str) -> bool:
    text = line.strip()
    return text == "" or text.startswith("#")


def main() -> None:
    computer = Computer()
    lines = sys.stdin.read().split("\n")
    position = 0
    while position < len(lines):
        line = lines[position]
        position += 1
        if is_ignored(line):
            continue
        number = position
        words = line.split()
        try:
            if words[0] == "program":
                block: list[tuple[int, str]] = []
                closed = False
                while position < len(lines) and not closed:
                    line = lines[position]
                    position += 1
                    if line.strip() == "end":
                        closed = True
                    elif not is_ignored(line):
                        block.append((position, line))
                computer.add_program(words[1:], block, closed)
            else:
                computer.execute(words)
        except CommandError as error:
            computer.say(f"line {number}: {error}")
    for line in computer.output:
        print(line)


main()
