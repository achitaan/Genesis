"""Simulate how the processors of a computer are shared by jobs."""
import sys

SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
CHART_WIDTH = 60
OVER = ["ended", "failed", "killed"]
STEP_FIELDS = {
    "work": 1, "sleep": 1, "lock": 1, "share": 1, "unlock": 1, "get": 2, "put": 2,
    "start": 1, "wait": 0, "rank": 1, "repeat": 1, "again": 0,
}
COMMAND_FIELDS = {
    "processors": 1, "policy": 1, "slice": 1, "lend": 1, "log": 1, "lock": 1,
    "box": 3, "program": 1, "start": 2, "later": 3, "kill": 1, "freeze": 1,
    "thaw": 1, "run": 1, "until": 2, "show": 0, "chart": 1, "waits": 0,
    "things": 0, "listing": 1, "report": 0, "free": 2,
}
# How many more fields a command can have.
OPTIONAL_FIELDS = {"kill": 1}


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


def is_name(field):
    if len(field) > 12 or field[0] not in SMALL:
        return False
    for ch in field:
        if ch not in SMALL and ch not in DIGITS:
            return False
    return True


def read_number(field, low, high):
    for ch in field:
        if ch not in DIGITS:
            raise Failure(f"bad field {field}")
    value = int(field)
    if value < low or value > high:
        raise Failure(f"bad field {field}")
    return value


def read_name(field):
    if not is_name(field):
        raise Failure(f"bad field {field}")
    return field


def read_word(field, words):
    if field not in words:
        raise Failure(f"bad field {field}")
    return field


class Step:
    def __init__(self, op, name, amount):
        self.op = op
        self.name = name
        self.amount = amount
        # For repeat: the step after its again. For again: the step after repeat.
        self.jump = 0
        self.empty = False

    def text(self):
        words = self.op
        if self.name != "":
            words += " " + self.name
        if self.amount > 0:
            words += " " + str(self.amount)
        return words


class Program:
    def __init__(self, name, steps):
        self.name = name
        self.steps = steps
        self.own_work = 0
        self.total_work = 0


class Lock:
    def __init__(self, name):
        self.name = name
        self.owners = []
        self.shared = False
        self.line = []

    def open_for(self, job):
        """Can the job, which wants the lock, have it beside its owners?"""
        return len(self.owners) == 0 or (self.shared and job.wants_share)

    def give_to(self, job):
        self.owners.append(job)
        self.shared = job.wants_share
        job.locks.append(self)


class Box:
    def __init__(self, name, size, content):
        self.name = name
        self.size = size
        self.content = content
        self.takers = []
        self.givers = []


class Job:
    def __init__(self, number, program, rank, parent, now):
        self.number = number
        self.program = program
        self.rank = rank
        self.parent = parent
        self.state = "ready"
        self.children = []
        self.locks = []
        self.position = 0
        self.left = 0
        self.repeats = []
        self.wake = 0
        self.wait_kind = ""
        self.wait_name = ""
        self.wants_share = False
        self.amount = 0
        self.began = now
        self.over_at = 0
        self.placed_at = 0
        self.processor = -1
        self.worked = 0
        self.readied = 0
        self.slept = 0
        self.waited = 0
        self.iced = 0
        self.pushed = 0

    def is_over(self):
        return self.state in OVER

    def children_over(self):
        for child in self.children:
            if not child.is_over():
                return False
        return True


class System:
    def __init__(self):
        self.time = 0
        self.processors = [None]
        self.busy = [0, 0, 0, 0, 0, 0, 0, 0]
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
        self.planned = {}
        self.sleepers = {}
        self.history = []

    # ------------------------------------------------------------ jobs

    def note(self, message):
        if self.log:
            print(f"{self.time}: {message}")

    def new_job(self, program, rank, parent):
        job = Job(len(self.jobs) + 1, program, rank, parent, self.time)
        self.jobs.append(job)
        self.live.append(job)
        self.queue.append(job)
        return job

    def make_ready(self, job):
        job.state = "ready"
        self.queue.append(job)

    def push_off(self, job):
        """Back to the queue for a job that had to leave its processor."""
        job.pushed += 1
        self.make_ready(job)

    def leave_processor(self, job):
        self.processors[job.processor] = None
        job.processor = -1

    def put_on(self, job, processor):
        self.processors[processor] = job
        job.processor = processor
        job.state = "running"
        job.placed_at = self.time
        self.note(f"job {job.number} on processor {processor + 1}")

    def effective_rank(self, job):
        if not self.lend:
            return job.rank
        best = job.rank
        seen = {job.number}
        todo = [job]
        while len(todo) > 0:
            current = todo.pop()
            for lock in current.locks:
                for other in lock.line:
                    if other.number not in seen:
                        seen.add(other.number)
                        todo.append(other)
                        best = max(best, other.rank)
        return best

    def next_index(self):
        if self.policy != "rank":
            return 0
        best = 0
        best_rank = 0
        for i, job in enumerate(self.queue):
            rank = self.effective_rank(job)
            if rank > best_rank:
                best = i
                best_rank = rank
        return best

    def finish(self, job, state):
        """A job is over: give back its locks and wake its parent."""
        job.state = state
        job.over_at = self.time
        self.live.remove(job)
        while len(job.locks) > 0:
            self.release(job, job.locks[0])
        parent = job.parent
        if parent is not None and parent.state == "waiting" and parent.wait_kind == "jobs":
            if parent.children_over():
                self.make_ready(parent)

    def release(self, job, lock):
        job.locks.remove(lock)
        lock.owners.remove(job)
        self.pass_on(lock)

    def pass_on(self, lock):
        """Give a lock to the first jobs in its line as long as possible."""
        while len(lock.line) > 0 and lock.open_for(lock.line[0]):
            heir = lock.line.pop(0)
            lock.give_to(heir)
            self.make_ready(heir)

    def settle(self, box):
        """Serve the lines of a box as long as possible."""
        while True:
            if len(box.takers) > 0 and box.takers[0].amount <= box.content:
                job = box.takers.pop(0)
                box.content -= job.amount
            elif len(box.givers) > 0 and box.content + box.givers[0].amount <= box.size:
                job = box.givers.pop(0)
                box.content += job.amount
            else:
                return
            self.make_ready(job)

    def block_on(self, job, kind, name, message):
        job.state = "waiting"
        job.wait_kind = kind
        job.wait_name = name
        self.note(f"job {job.number} waits for {message}")

    def fail_job(self, job, reason):
        self.note(f"job {job.number} fails: {reason}")
        self.finish(job, "failed")

    def do_step(self, job):
        """Do the next step of a running job."""
        steps = job.program.steps
        if job.position == len(steps):
            self.note(f"job {job.number} ends")
            self.finish(job, "ended")
            return
        step = steps[job.position]
        job.position += 1
        op = step.op
        if op == "work":
            job.left = step.amount
        elif op == "sleep":
            job.state = "sleeping"
            job.wake = self.time + step.amount
            if job.wake not in self.sleepers:
                self.sleepers[job.wake] = []
            self.sleepers[job.wake].append(job)
            self.note(f"job {job.number} sleeps until {job.wake}")
        elif op == "lock" or op == "share":
            self.use_lock(job, step)
        elif op == "unlock":
            lock = self.locks[step.name]
            if job in lock.owners:
                self.release(job, lock)
            else:
                self.fail_job(job, f"does not have lock {lock.name}")
        elif op == "get" or op == "put":
            self.use_box(job, step)
        elif op == "start":
            child = self.new_job(self.programs[step.name], job.rank, job)
            job.children.append(child)
            self.note(f"job {job.number} starts job {child.number} ({step.name})")
        elif op == "wait":
            if not job.children_over():
                self.block_on(job, "jobs", "", "its jobs")
        elif op == "rank":
            job.rank = step.amount
        elif op == "repeat":
            if step.empty:
                job.position = step.jump
            else:
                job.repeats.append(step.amount)
        else:
            job.repeats[-1] -= 1
            if job.repeats[-1] > 0:
                job.position = step.jump
            else:
                job.repeats.pop()

    def use_lock(self, job, step):
        lock = self.locks[step.name]
        job.wants_share = step.op == "share"
        if job in lock.owners:
            self.fail_job(job, f"has lock {lock.name} already")
        elif len(lock.line) == 0 and lock.open_for(job):
            lock.give_to(job)
        else:
            lock.line.append(job)
            self.block_on(job, "lock", lock.name, f"lock {lock.name}")

    def use_box(self, job, step):
        box = self.boxes[step.name]
        job.amount = step.amount
        if step.op == "get":
            if len(box.takers) == 0 and box.content >= step.amount:
                box.content -= step.amount
                self.settle(box)
                return
            box.takers.append(job)
        else:
            if len(box.givers) == 0 and box.content + step.amount <= box.size:
                box.content += step.amount
                self.settle(box)
                return
            box.givers.append(job)
        self.block_on(job, step.op, box.name, f"box {box.name}")

    # ------------------------------------------------------------ time

    def tick(self):
        now = self.time
        if now in self.planned:
            for program, rank in self.planned.pop(now):
                job = self.new_job(program, rank, None)
                self.note(f"job {job.number} is {program.name}")
        if now in self.sleepers:
            sleepers = self.sleepers.pop(now)
            for job in sorted(sleepers, key=lambda j: j.number):
                if job.state == "sleeping" and job.wake == now:
                    self.make_ready(job)
        if self.policy == "turns":
            self.take_turns()
        elif self.policy == "rank":
            self.preempt()
        for processor in range(len(self.processors)):
            self.serve(processor)
        self.time = now + 1
        self.account()

    def take_turns(self):
        if len(self.queue) == 0:
            return
        for job in list(self.processors):
            if job is not None and self.time - job.placed_at >= self.slice:
                self.leave_processor(job)
                self.push_off(job)

    def preempt(self):
        while len(self.queue) > 0:
            lowest = None
            lowest_rank = 10
            for job in self.processors:
                if job is None:
                    return
                rank = self.effective_rank(job)
                if rank <= lowest_rank:
                    lowest = job
                    lowest_rank = rank
            index = self.next_index()
            if self.effective_rank(self.queue[index]) <= lowest_rank:
                return
            chosen = self.queue.pop(index)
            processor = lowest.processor
            self.leave_processor(lowest)
            self.push_off(lowest)
            self.put_on(chosen, processor)

    def serve(self, processor):
        while True:
            if self.processors[processor] is None:
                if len(self.queue) == 0:
                    return
                self.put_on(self.queue.pop(self.next_index()), processor)
            job = self.processors[processor]
            while job.state == "running" and job.left == 0:
                self.do_step(job)
            if job.state == "running":
                return
            self.leave_processor(job)

    def account(self):
        marks = {}
        for job in self.live:
            state = job.state
            if state == "running":
                job.left -= 1
                job.worked += 1
                self.busy[job.processor] += 1
                marks[job.number] = str(job.processor + 1)
            elif state == "ready":
                job.readied += 1
                marks[job.number] = "."
            elif state == "sleeping":
                job.slept += 1
                marks[job.number] = "-"
            elif state == "waiting":
                job.waited += 1
                marks[job.number] = "w"
            else:
                job.iced += 1
                marks[job.number] = "f"
        self.history.append(marks)
        if len(self.history) > CHART_WIDTH:
            self.history.pop(0)

    # ------------------------------------------------------------ settings

    def change_processors(self, count):
        removed = []
        while len(self.processors) > count:
            job = self.processors.pop()
            if job is not None:
                job.processor = -1
                removed.append(job)
        removed.reverse()
        for job in removed:
            self.push_off(job)
        while len(self.processors) < count:
            self.processors.append(None)

    def find_program(self, name):
        if name not in self.programs:
            raise Failure(f"no program {name}")
        return self.programs[name]

    def find_job(self, number):
        if number > len(self.jobs):
            raise Failure(f"no job {number}")
        return self.jobs[number - 1]

    def find_lock(self, name):
        if name not in self.locks:
            raise Failure(f"no lock {name}")
        return self.locks[name]

    # ------------------------------------------------------------ commands

    def command(self, word, args):
        if word == "processors":
            self.change_processors(read_number(args[0], 1, 8))
        elif word == "policy":
            self.policy = read_word(args[0], ["first", "turns", "rank"])
        elif word == "slice":
            self.slice = read_number(args[0], 1, 100)
        elif word == "lend":
            self.lend = read_word(args[0], ["on", "off"]) == "on"
        elif word == "log":
            self.log = read_word(args[0], ["on", "off"]) == "on"
        elif word == "lock":
            name = read_name(args[0])
            if name in self.locks:
                raise Failure(f"lock {name} is there already")
            self.locks[name] = Lock(name)
        elif word == "box":
            self.add_box(args)
        elif word == "start":
            name = read_name(args[0])
            rank = read_number(args[1], 1, 9)
            job = self.new_job(self.find_program(name), rank, None)
            print(f"job {job.number} is {name}")
        elif word == "later":
            self.later(args)
        elif word == "kill":
            number = read_number(args[0], 1, 99999)
            if len(args) == 1:
                self.kill(self.find_job(number))
            else:
                read_word(args[1], ["all"])
                self.kill_all(self.find_job(number))
        elif word == "free":
            self.free(args)
        elif word == "freeze" or word == "thaw":
            job = self.find_job(read_number(args[0], 1, 99999))
            if word == "freeze":
                self.freeze(job)
            else:
                self.thaw(job)
        elif word == "run":
            for _ in range(read_number(args[0], 1, 100000)):
                self.tick()
        elif word == "until":
            self.until(args)
        elif word == "show":
            self.show()
        elif word == "chart":
            self.chart(read_number(args[0], 1, CHART_WIDTH))
        elif word == "waits":
            self.waits()
        elif word == "things":
            self.things()
        elif word == "listing":
            self.listing(self.find_program(read_name(args[0])))
        else:
            self.report()

    def add_box(self, args):
        name = read_name(args[0])
        size = read_number(args[1], 1, 1000)
        content = read_number(args[2], 0, 1000)
        if name in self.boxes:
            raise Failure(f"box {name} is there already")
        if content > size:
            raise Failure(f"box {name} holds only {size}")
        self.boxes[name] = Box(name, size, content)

    def later(self, args):
        time = read_number(args[0], 0, 1000000)
        name = read_name(args[1])
        rank = read_number(args[2], 1, 9)
        program = self.find_program(name)
        if time < self.time:
            raise Failure(f"time {time} is over")
        if time not in self.planned:
            self.planned[time] = []
        self.planned[time].append((program, rank))

    def kill(self, job):
        if job.is_over():
            raise Failure(f"job {job.number} is {job.state}")
        lock = None
        box = None
        if job.state == "ready":
            self.queue.remove(job)
        elif job.state == "running":
            self.leave_processor(job)
        elif job.state == "waiting":
            if job.wait_kind == "lock":
                lock = self.locks[job.wait_name]
                lock.line.remove(job)
            elif job.wait_kind == "get":
                box = self.boxes[job.wait_name]
                box.takers.remove(job)
            elif job.wait_kind == "put":
                box = self.boxes[job.wait_name]
                box.givers.remove(job)
        job.state = "killed"
        if lock is not None:
            self.pass_on(lock)
        if box is not None:
            self.settle(box)
        self.finish(job, "killed")

    def kill_all(self, first):
        """Kill a job and all jobs that come from it."""
        if first.is_over():
            raise Failure(f"job {first.number} is {first.state}")
        family = {first.number}
        victims = [first]
        # A job always has a greater number than its parent.
        for job in self.jobs[first.number:]:
            if job.parent is not None and job.parent.number in family:
                family.add(job.number)
                if not job.is_over():
                    victims.append(job)
        for job in victims:
            self.kill(job)
        print(f"{len(victims)} jobs killed")

    def free(self, args):
        number = read_number(args[0], 1, 99999)
        name = read_name(args[1])
        job = self.find_job(number)
        lock = self.find_lock(name)
        if job not in lock.owners:
            raise Failure(f"job {number} does not have lock {name}")
        self.release(job, lock)

    def freeze(self, job):
        if job.state == "ready":
            self.queue.remove(job)
        elif job.state == "running":
            self.leave_processor(job)
        else:
            raise Failure(f"job {job.number} is {job.state}")
        job.state = "frozen"

    def thaw(self, job):
        if job.state != "frozen":
            raise Failure(f"job {job.number} is {job.state}")
        self.make_ready(job)

    def until(self, args):
        number = read_number(args[0], 1, 99999)
        limit = read_number(args[1], 1, 100000)
        job = self.find_job(number)
        if job.is_over():
            raise Failure(f"job {number} is {job.state}")
        ticks = 0
        while ticks < limit and not job.is_over():
            self.tick()
            ticks += 1
        if job.is_over():
            print(f"job {number} {job.state} at {job.over_at}")
        else:
            print(f"job {number} is {job.state} at {self.time}")

    def show(self):
        print(f"time {self.time}, {self.policy}")
        for i, job in enumerate(self.processors):
            if job is None:
                print(f"processor {i + 1}: free")
            else:
                name = job.program.name
                print(f"processor {i + 1}: job {job.number} ({name}), {job.left} left")
        if len(self.queue) > 0:
            print("ready: " + ", ".join([str(job.number) for job in self.queue]))
        sleeping = []
        waiting = []
        frozen = []
        for job in self.live:
            if job.state == "sleeping":
                sleeping.append(f"{job.number} until {job.wake}")
            elif job.state == "waiting":
                target = "its jobs"
                if job.wait_kind == "lock":
                    target = "lock " + job.wait_name
                elif job.wait_kind != "jobs":
                    target = "box " + job.wait_name
                waiting.append(f"{job.number} for {target}")
            elif job.state == "frozen":
                frozen.append(str(job.number))
        if len(sleeping) > 0:
            print("sleeping: " + ", ".join(sleeping))
        if len(waiting) > 0:
            print("waiting: " + ", ".join(waiting))
        if len(frozen) > 0:
            print("frozen: " + ", ".join(frozen))

    def chart(self, width):
        if self.time == 0:
            raise Failure("no ticks yet")
        ticks = self.history[-width:]
        print(f"ticks {self.time - len(ticks)} to {self.time - 1}")
        present = set()
        for marks in ticks:
            for number in marks:
                present.add(number)
        if len(present) == 0:
            print("no jobs")
            return
        numbers = sorted(present)
        titles = [f"{n} {self.jobs[n - 1].program.name}" for n in numbers]
        longest = max([len(title) for title in titles])
        for i, number in enumerate(numbers):
            row = "".join([marks.get(number, " ") for marks in ticks])
            title = titles[i] + " " * (longest - len(titles[i]))
            print(f"{title} |{row}|")

    def waits_for(self, job):
        """The jobs that a waiting job waits for directly."""
        if job.state != "waiting":
            return []
        if job.wait_kind == "lock":
            return self.locks[job.wait_name].owners[:]
        if job.wait_kind == "jobs":
            return [child for child in job.children if not child.is_over()]
        return []

    def in_circle(self, start):
        seen = set()
        todo = self.waits_for(start)
        while len(todo) > 0:
            job = todo.pop()
            if job == start:
                return True
            if job.number not in seen:
                seen.add(job.number)
                for other in self.waits_for(job):
                    todo.append(other)
        return False

    def waits(self):
        found = False
        circle = []
        for job in self.live:
            if job.state != "waiting":
                continue
            found = True
            start = f"job {job.number} waits for "
            if job.wait_kind == "lock":
                numbers = [str(owner.number) for owner in self.waits_for(job)]
                noun = "job" if len(numbers) == 1 else "jobs"
                print(f"{start}lock {job.wait_name} of {noun} {', '.join(numbers)}")
            elif job.wait_kind == "jobs":
                numbers = [str(child.number) for child in self.waits_for(job)]
                print(start + "jobs " + ", ".join(numbers))
            else:
                print(f"{start}box {job.wait_name} to {job.wait_kind} {job.amount}")
            if self.in_circle(job):
                circle.append(str(job.number))
        if len(circle) > 0:
            print("in a circle: " + ", ".join(circle))
        if not found:
            print("no job waits")

    def things(self):
        for lock in self.locks.values():
            if len(lock.owners) == 0:
                print(f"lock {lock.name}: free")
                continue
            owners = ", ".join([str(j.number) for j in lock.owners])
            text = f"lock {lock.name}: "
            text += "shared by " if lock.shared else "job "
            text += owners
            if len(lock.line) > 0:
                items = [f"{j.number}{' (share)' if j.wants_share else ''}" for j in lock.line]
                text += ", then " + ", ".join(items)
            print(text)
        for box in self.boxes.values():
            text = f"box {box.name}: {box.content} of {box.size}"
            if len(box.takers) > 0:
                items = [f"{j.number} ({j.amount})" for j in box.takers]
                text += ", to get: " + ", ".join(items)
            if len(box.givers) > 0:
                items = [f"{j.number} ({j.amount})" for j in box.givers]
                text += ", to put: " + ", ".join(items)
            print(text)
        if len(self.locks) == 0 and len(self.boxes) == 0:
            print("no locks or boxes")

    def listing(self, program):
        print(f"program {program.name}")
        depth = 1
        for step in program.steps:
            if step.op == "again":
                depth -= 1
            print("  " * depth + step.text())
            if step.op == "repeat":
                depth += 1
        print("end")
        print(f"work {program.own_work}, with its jobs {program.total_work}")

    def report(self):
        over = len(self.jobs) - len(self.live)
        print(f"time {self.time}, {len(self.jobs)} jobs, {over} over")
        for job in self.jobs:
            state = job.state
            if job.is_over():
                state += f" at {job.over_at}"
            pushed = ""
            if job.pushed > 0:
                pushed = f", pushed off {job.pushed} times"
            print(
                f"job {job.number} {job.program.name}: {state}, from {job.began}, "
                f"rank {job.rank}, worked {job.worked}, ready {job.readied}, "
                f"slept {job.slept}, waited {job.waited}, frozen {job.iced}{pushed}"
            )
        for i in range(len(self.processors)):
            share = 0
            if self.time > 0:
                share = self.busy[i] * 100 // self.time
            print(f"processor {i + 1}: {self.busy[i]} ticks, {share}%")
        counts = {}
        ended = {}
        spent = {}
        for name in self.programs:
            counts[name] = 0
            ended[name] = 0
            spent[name] = 0
        for job in self.jobs:
            name = job.program.name
            counts[name] += 1
            if job.state == "ended":
                ended[name] += 1
                spent[name] += job.over_at - job.began
        for name in self.programs:
            mean = "-"
            if ended[name] > 0:
                mean = str(spent[name] // ended[name])
            print(
                f"program {name}: {counts[name]} jobs, {ended[name]} ended, "
                f"mean time {mean}"
            )

    # ------------------------------------------------------------ programs

    def parse_step(self, words):
        op = words[0]
        args = words[1:]
        if op not in STEP_FIELDS:
            raise Failure(f"unknown step {op}")
        if len(args) != STEP_FIELDS[op]:
            raise Failure("wrong number of fields")
        name = ""
        amount = 0
        if op == "work" or op == "sleep":
            amount = read_number(args[0], 1, 10000)
        elif op == "rank":
            amount = read_number(args[0], 1, 9)
        elif op == "repeat":
            amount = read_number(args[0], 1, 100)
        elif op == "lock" or op == "share" or op == "unlock":
            name = read_name(args[0])
            self.find_lock(name)
        elif op == "get" or op == "put":
            name = read_name(args[0])
            amount = read_number(args[1], 1, 1000)
            if name not in self.boxes:
                raise Failure(f"no box {name}")
            if amount > self.boxes[name].size:
                raise Failure(f"box {name} holds only {self.boxes[name].size}")
        elif op == "start":
            name = read_name(args[0])
            self.find_program(name)
        return Step(op, name, amount)

    def add_program(self, name, body):
        if name in self.programs:
            raise Failure(f"program {name} is there already")
        if len(body) == 0:
            raise Failure("program has no steps")
        steps = []
        errors = []
        opened = []
        for number, words in body:
            op = words[0]
            try:
                step = self.parse_step(words)
            except Failure as failure:
                errors.append(f"line {number}: {failure.message}")
                if op == "repeat":
                    opened.append((number, -1))
                continue
            if op == "repeat":
                opened.append((number, len(steps)))
            elif op == "again":
                if len(opened) == 0:
                    errors.append(f"line {number}: again without repeat")
                    continue
                _, start = opened.pop()
                if start >= 0:
                    step.jump = start + 1
                    steps[start].jump = len(steps) + 1
            steps.append(step)
        for number, _ in opened:
            errors.append(f"line {number}: repeat without again")
        if len(errors) > 0:
            for error in errors:
                print(error)
            return
        program = Program(name, steps)
        self.measure(program)
        self.programs[name] = program

    def measure(self, program):
        """Count the work of a program and mark repeats that do nothing."""
        factors = [1]
        for i, step in enumerate(program.steps):
            if step.op == "repeat":
                factors.append(factors[-1] * step.amount)
                inside = program.steps[i + 1:step.jump]
                step.empty = all([s.op == "repeat" or s.op == "again" for s in inside])
            elif step.op == "again":
                factors.pop()
            elif step.op == "work":
                program.own_work += factors[-1] * step.amount
                program.total_work += factors[-1] * step.amount
            elif step.op == "start":
                program.total_work += factors[-1] * self.programs[step.name].total_work


class Reader:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.system = System()

    def run(self):
        while self.position < len(self.lines):
            words = self.lines[self.position].split()
            self.position += 1
            if len(words) == 0 or words[0].startswith("#"):
                continue
            number = self.position
            try:
                self.command(words[0], words[1:])
            except Failure as failure:
                print(f"line {number}: {failure.message}")

    def block(self):
        body = []
        while self.position < len(self.lines):
            words = self.lines[self.position].split()
            self.position += 1
            if len(words) == 1 and words[0] == "end":
                return body, True
            if len(words) > 0 and not words[0].startswith("#"):
                body.append((self.position, words))
        return body, False

    def command(self, word, args):
        if word not in COMMAND_FIELDS:
            raise Failure(f"unknown command {word}")
        body = []
        ended = True
        if word == "program":
            body, ended = self.block()
        extra = len(args) - COMMAND_FIELDS[word]
        if extra < 0 or extra > OPTIONAL_FIELDS.get(word, 0):
            raise Failure("wrong number of fields")
        if word == "program":
            name = read_name(args[0])
            if not ended:
                raise Failure("program without end")
            self.system.add_program(name, body)
        else:
            self.system.command(word, args)


def main():
    Reader(sys.stdin.read().split("\n")).run()


main()
