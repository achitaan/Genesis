"""Simulate processors that are shared by jobs."""
import re
import sys

OVER = ("ended", "failed", "killed")
MARKS = {"ready": ".", "sleeping": "-", "waiting": "w", "frozen": "f"}


class Problem(Exception):
    pass


class Lock:
    def __init__(self, name):
        self.name = name
        self.owners = []       # in the order in which they got it
        self.shared = False    # whether the owners share it
        self.line = []         # who wants to share is in job.sharing

    def free_for(self, sharing):
        return not self.owners or (sharing and self.shared)


class Box:
    def __init__(self, name, size, content):
        self.name, self.size, self.content = name, size, content
        self.getters = []      # jobs in line; how much is in job.amount
        self.putters = []


class Job:
    def __init__(self, number, program, rank, time, parent):
        self.number, self.program, self.rank, self.parent = number, program, rank, parent
        self.state = "ready"
        self.born = time
        self.end = None
        self.spot = 0          # the next step
        self.loops = {}        # how often repeats are still to be done
        self.left = 0          # of the present work
        self.wakes = 0
        self.turn = 0          # ticks since it got its processor
        self.locks = []
        self.waits = None      # a lock, a box or "jobs"
        self.amount = 0
        self.sharing = False   # whether it wants to share the lock it waits for
        self.pushed = 0        # how often it was put back from a processor
        self.children = []
        self.past = []         # a mark for every tick

    def over(self):
        return self.state in OVER


class Program:
    def __init__(self, name, steps):
        self.name, self.steps = name, steps


class Machine:
    def __init__(self, say):
        self.say = say
        self.time = 0
        self.policy, self.slice, self.lend, self.log = "first", 3, False, False
        self.processors = [None]
        self.busy = [0] * 8
        self.jobs = []
        self.queue = []
        self.plans = []
        self.locks, self.boxes = {}, {}

    def note(self, text):
        if self.log:
            self.say("%d: %s" % (self.time, text))

    # ------------------------------------------------ jobs and what they hold
    def new_job(self, program, rank, parent=None):
        job = Job(len(self.jobs) + 1, program, rank, self.time, parent)
        self.jobs.append(job)
        self.queue.append(job)
        if parent:
            parent.children.append(job)
        return job

    def ready(self, job):
        job.state, job.waits = "ready", None
        self.queue.append(job)

    def rank_of(self, job):
        """The rank that counts for the policy rank."""
        if not self.lend:
            return job.rank
        seen, todo, best = {job.number}, [job], 0
        while todo:
            one = todo.pop()
            best = max(best, one.rank)
            for lock in one.locks:
                for other in lock.line:
                    if other.number not in seen:
                        seen.add(other.number)
                        todo.append(other)
        return best

    def next_ready(self):
        if self.policy != "rank":
            return self.queue[0]
        return max(self.queue, key=self.rank_of)

    def release(self, lock, job):
        job.locks.remove(lock)
        lock.owners.remove(job)
        self.serve_lock(lock)

    def serve_lock(self, lock):
        while lock.line and lock.free_for(lock.line[0].sharing):
            job = lock.line.pop(0)
            self.give(lock, job)
            self.ready(job)

    @staticmethod
    def give(lock, job):
        lock.owners.append(job)
        lock.shared = job.sharing
        job.locks.append(lock)

    def serve(self, box):
        while True:
            if box.getters and box.getters[0].amount <= box.content:
                job = box.getters.pop(0)
                box.content -= job.amount
            elif box.putters and box.content + box.putters[0].amount <= box.size:
                job = box.putters.pop(0)
                box.content += job.amount
            else:
                return
            self.ready(job)

    def finish(self, job, state):
        """The job is over; what it holds becomes free."""
        job.state, job.end = state, self.time
        for lock in list(job.locks):
            self.release(lock, job)
        parent = job.parent
        if parent and parent.waits == "jobs" and all(child.over() for child in parent.children):
            self.ready(parent)

    def take_off(self, job):
        """Takes a job out of the queue or from its processor."""
        if job in self.queue:
            self.queue.remove(job)
        if job in self.processors:
            self.processors[self.processors.index(job)] = None

    def kill(self, job):
        self.take_off(job)
        waits, job.waits = job.waits, None
        if isinstance(waits, Lock):
            waits.line.remove(job)
            self.serve_lock(waits)
        elif isinstance(waits, Box):
            for line in (waits.getters, waits.putters):
                if job in line:
                    line.remove(job)
            self.serve(waits)
        self.finish(job, "killed")

    def kill_all(self, job):
        """Kills a job and all that come from it; gives their number."""
        family = [job]
        for one in family:
            family += one.children
        victims = sorted((one for one in family if not one.over()), key=lambda one: one.number)
        for one in victims:
            self.kill(one)
        return len(victims)

    # ------------------------------------------------------------- steps
    def wait_for(self, job, what, text):
        job.state, job.waits = "waiting", what
        self.note("job %d waits for %s" % (job.number, text))

    def fail(self, job, text):
        self.note("job %d fails: %s" % (job.number, text))
        self.finish(job, "failed")

    def advance(self, job):
        """Does steps until the job works or is not running any more."""
        while job.state == "running" and not job.left:
            if job.spot == len(job.program.steps):
                self.note("job %d ends" % job.number)
                self.finish(job, "ended")
                return
            word, value = job.program.steps[job.spot]
            job.spot += 1
            getattr(self, "step_" + word)(job, value)

    def step_work(self, job, ticks):
        job.left = ticks

    def step_sleep(self, job, ticks):
        job.state, job.wakes = "sleeping", self.time + ticks
        self.note("job %d sleeps until %d" % (job.number, job.wakes))

    def step_lock(self, job, lock, sharing=False):
        job.sharing = sharing
        if job in lock.owners:
            self.fail(job, "has lock %s already" % lock.name)
        elif lock.line or not lock.free_for(sharing):
            lock.line.append(job)
            self.wait_for(job, lock, "lock " + lock.name)
        else:
            self.give(lock, job)

    def step_share(self, job, lock):
        self.step_lock(job, lock, True)

    def step_unlock(self, job, lock):
        if job in lock.owners:
            self.release(lock, job)
        else:
            self.fail(job, "does not have lock " + lock.name)

    def step_get(self, job, value):
        box, job.amount = value
        if not box.getters and job.amount <= box.content:
            box.content -= job.amount
            self.serve(box)
        else:
            box.getters.append(job)
            self.wait_for(job, box, "box " + box.name)

    def step_put(self, job, value):
        box, job.amount = value
        if not box.putters and box.content + job.amount <= box.size:
            box.content += job.amount
            self.serve(box)
        else:
            box.putters.append(job)
            self.wait_for(job, box, "box " + box.name)

    def step_start(self, job, program):
        child = self.new_job(program, job.rank, job)
        self.note("job %d starts job %d (%s)" % (job.number, child.number, program.name))

    def step_wait(self, job, _):
        if not all(child.over() for child in job.children):
            self.wait_for(job, "jobs", "its jobs")

    def step_rank(self, job, rank):
        job.rank = rank

    def step_repeat(self, job, value):
        job.loops[job.spot] = value[0]

    def step_again(self, job, begin):
        job.loops[begin] -= 1
        if job.loops[begin]:
            job.spot = begin

    # ------------------------------------------------------------- ticks
    def to_queue(self, place):
        job = self.processors[place]
        self.processors[place] = None
        job.pushed += 1
        self.ready(job)

    def put_on(self, place, job):
        self.queue.remove(job)
        self.processors[place] = job
        job.state, job.turn = "running", 0
        self.note("job %d on processor %d" % (job.number, place + 1))

    def change_jobs(self):
        """What the policy does with jobs that are on processors."""
        if self.policy == "turns" and self.queue:
            for place, job in enumerate(self.processors):
                if job and job.turn >= self.slice:
                    self.to_queue(place)
        while self.policy == "rank" and self.queue and None not in self.processors:
            best = self.next_ready()
            place = min(range(len(self.processors)), key=lambda p: (self.rank_of(self.processors[p]), -p))
            if self.rank_of(best) <= self.rank_of(self.processors[place]):
                return
            self.to_queue(place)
            self.put_on(place, best)

    def tick(self):
        for _, program, rank in [plan for plan in self.plans if plan[0] == self.time]:
            job = self.new_job(program, rank)
            self.note("job %d is %s" % (job.number, program.name))
        self.plans = [plan for plan in self.plans if plan[0] > self.time]
        for job in self.jobs:
            if job.state == "sleeping" and job.wakes == self.time:
                self.ready(job)
        self.change_jobs()
        for place in range(len(self.processors)):
            while True:
                if self.processors[place] is None:
                    if not self.queue:
                        break
                    self.put_on(place, self.next_ready())
                job = self.processors[place]
                self.advance(job)
                if job.state == "running":
                    break
                self.processors[place] = None
        self.count()
        self.time += 1

    def count(self):
        for place, job in enumerate(self.processors):
            if job:
                job.left -= 1
                job.turn += 1
                job.past.append(str(place + 1))
                self.busy[place] += 1
        for job in self.jobs:
            if job.state in MARKS:
                job.past.append(MARKS[job.state])


# ----------------------------------------------------------- reading
def number(low, high):
    return lambda field: int(field) if re.fullmatch("[0-9]+", field) and low <= int(field) <= high else None


def name(field):
    return field if re.fullmatch("[a-z][a-z0-9]{0,11}", field) else None


def one_of(*words):
    return lambda field: field if field in words else None


ON_OFF = one_of("on", "off")
RANK, TICKS, AMOUNT = number(1, 9), number(1, 10000), number(1, 1000)
COMMANDS = {
    "processors": (number(1, 8),), "policy": (one_of("first", "turns", "rank"),), "slice": (number(1, 100),),
    "lend": (ON_OFF,), "log": (ON_OFF,), "lock": (name,), "box": (name, AMOUNT, number(0, 1000)), "program": (name,),
    "start": (name, RANK), "later": (number(0, 1000000), name, RANK), "kill": (number(1, 99999), one_of("all")),
    "free": (number(1, 99999), name),
    "freeze": (number(1, 99999),), "thaw": (number(1, 99999),), "run": (number(1, 100000),),
    "until": (number(1, 99999), number(1, 100000)), "show": (), "chart": (number(1, 60),), "waits": (), "things": (),
    "listing": (name,), "report": (),
}
STEPS = {
    "work": (TICKS,), "sleep": (TICKS,), "lock": (name,), "share": (name,), "unlock": (name,), "get": (name, AMOUNT), "put": (name, AMOUNT),
    "start": (name,), "wait": (), "rank": (RANK,), "repeat": (number(1, 100),), "again": (),
}


OPTIONAL = {"kill": 1}         # how many of the last fields can be missing


def read_fields(words, forms, what):
    """The values of the fields after the first word."""
    if words[0] not in forms:
        raise Problem("unknown %s %s" % (what, words[0]))
    form = forms[words[0]]
    if not len(form) - OPTIONAL.get(words[0], 0) <= len(words) - 1 <= len(form):
        raise Problem("wrong number of fields")
    values = []
    for field, read in zip(words[1:], form):
        value = read(field)
        if value is None:
            raise Problem("bad field " + field)
        values.append(value)
    return values


def join(items):
    return ", ".join(map(str, items))


class Shell:
    def __init__(self, text):
        self.lines = [line.split() for line in text.split("\n")]
        self.out = []
        self.machine = Machine(self.say)
        self.programs = {}

    def say(self, text):
        self.out.append(text)

    def error(self, line, text):
        self.say("line %d: %s" % (line, text))

    def run(self):
        spot = 0
        while spot < len(self.lines):
            words, line = self.lines[spot], spot + 1
            spot += 1
            if not words or words[0][0] == "#":
                continue
            block, ended = [], False
            while words[0] == "program" and spot < len(self.lines) and not ended:
                inner = self.lines[spot]
                spot += 1
                ended = inner == ["end"]
                if inner and inner[0][0] != "#" and not ended:
                    block.append((spot, inner))
            try:
                values = read_fields(words, COMMANDS, "command")
                if words[0] == "program":
                    if not ended:
                        raise Problem("program without end")
                    self.do_program(values[0], block)
                else:
                    getattr(self, "do_" + words[0])(*values)
            except Problem as problem:
                self.error(line, problem)

    # -------------------------------------------------------- programs
    def do_program(self, title, block):
        if title in self.programs:
            raise Problem("program %s is there already" % title)
        if not block:
            raise Problem("program has no steps")
        before, steps, loops = len(self.out), [], []
        for line, words in block:
            try:
                values = read_fields(words, STEPS, "step")
                steps.append((words[0], self.step_value(words[0], values, loops)))
                if words[0] == "repeat":
                    loops.append((line, len(steps)))
            except Problem as problem:
                self.error(line, problem)
                if words[0] == "repeat":
                    loops.append((line, 0))
        for line, _ in loops:
            self.error(line, "repeat without again")
        if len(self.out) == before:
            self.programs[title] = Program(title, steps)

    def step_value(self, word, values, loops):
        if word in ("lock", "share", "unlock"):
            return self.known(self.machine.locks, "lock", values[0])
        if word in ("get", "put"):
            box = self.known(self.machine.boxes, "box", values[0])
            if values[1] > box.size:
                raise Problem("box %s holds only %d" % (box.name, box.size))
            return box, values[1]
        if word == "start":
            return self.known(self.programs, "program", values[0])
        if word == "again":
            if not loops:
                raise Problem("again without repeat")
            return loops.pop()[1]
        if word == "repeat":
            return (values[0],)
        return values[0] if values else None

    @staticmethod
    def known(things, kind, title):
        if title not in things:
            raise Problem("no %s %s" % (kind, title))
        return things[title]

    def do_listing(self, title):
        program = self.known(self.programs, "program", title)
        depth, seen = 1, {}
        self.say("program " + title)
        for word, value in program.steps:
            if word == "again":
                depth -= 1
            if word in ("get", "put"):
                text = " %s %d" % (value[0].name, value[1])
            elif word in ("lock", "share", "unlock", "start"):
                text = " " + value.name
            elif word == "repeat":
                text = " %d" % value[0]
            else:
                text = "" if word in ("again", "wait") else " %d" % value
            self.say("  " * depth + word + text)
            if word == "repeat":
                depth += 1
        self.say("end")
        self.say("work %d, with its jobs %d" % self.total(program, seen))

    def total(self, program, seen):
        """How much a program works, alone and with all jobs that come from it."""
        if program.name not in seen:
            own = together = 0
            factors = [1]
            for word, value in program.steps:
                if word == "repeat":
                    factors.append(factors[-1] * value[0])
                elif word == "again":
                    factors.pop()
                elif word == "work":
                    own += factors[-1] * value
                elif word == "start":
                    together += factors[-1] * self.total(value, seen)[1]
            seen[program.name] = (own, own + together)
        return seen[program.name]

    # -------------------------------------------------------- settings
    def do_processors(self, count):
        machine = self.machine
        for place in range(count, len(machine.processors)):
            if machine.processors[place]:
                machine.to_queue(place)
        machine.processors = (machine.processors + [None] * 8)[:count]

    def do_policy(self, word):
        self.machine.policy = word

    def do_slice(self, ticks):
        self.machine.slice = ticks

    def do_lend(self, word):
        self.machine.lend = word == "on"

    def do_log(self, word):
        self.machine.log = word == "on"

    def do_lock(self, title):
        if title in self.machine.locks:
            raise Problem("lock %s is there already" % title)
        self.machine.locks[title] = Lock(title)

    def do_box(self, title, size, content):
        if title in self.machine.boxes:
            raise Problem("box %s is there already" % title)
        if content > size:
            raise Problem("box %s holds only %d" % (title, size))
        self.machine.boxes[title] = Box(title, size, content)

    # ------------------------------------------------------------ jobs
    def do_start(self, title, rank):
        program = self.known(self.programs, "program", title)
        self.say("job %d is %s" % (self.machine.new_job(program, rank).number, title))

    def do_later(self, time, title, rank):
        program = self.known(self.programs, "program", title)
        if time < self.machine.time:
            raise Problem("time %d is over" % time)
        self.machine.plans.append((time, program, rank))

    def job(self, number_of_job):
        if number_of_job > len(self.machine.jobs):
            raise Problem("no job %d" % number_of_job)
        return self.machine.jobs[number_of_job - 1]

    def living(self, number_of_job):
        job = self.job(number_of_job)
        if job.over():
            raise Problem("job %d is %s" % (number_of_job, job.state))
        return job

    def do_kill(self, number_of_job, option=None):
        job = self.living(number_of_job)
        if option:
            self.say("%d jobs killed" % self.machine.kill_all(job))
        else:
            self.machine.kill(job)

    def do_free(self, number_of_job, title):
        job = self.job(number_of_job)
        lock = self.known(self.machine.locks, "lock", title)
        if job not in lock.owners:
            raise Problem("job %d does not have lock %s" % (number_of_job, title))
        self.machine.release(lock, job)

    def do_freeze(self, number_of_job):
        job = self.living(number_of_job)
        if job.state not in ("ready", "running"):
            raise Problem("job %d is %s" % (number_of_job, job.state))
        self.machine.take_off(job)
        job.state = "frozen"

    def do_thaw(self, number_of_job):
        job = self.job(number_of_job)
        if job.state != "frozen":
            raise Problem("job %d is %s" % (number_of_job, job.state))
        self.machine.ready(job)

    def do_run(self, ticks):
        for _ in range(ticks):
            self.machine.tick()

    def do_until(self, number_of_job, ticks):
        job = self.living(number_of_job)
        while ticks and not job.over():
            self.machine.tick()
            ticks -= 1
        if job.over():
            self.say("job %d %s at %d" % (job.number, job.state, job.end))
        else:
            self.say("job %d is %s at %d" % (job.number, job.state, self.machine.time))

    # --------------------------------------------------------- reports
    def do_show(self):
        machine = self.machine
        self.say("time %d, %s" % (machine.time, machine.policy))
        for place, job in enumerate(machine.processors, 1):
            text = "job %d (%s), %d left" % (job.number, job.program.name, job.left) if job else "free"
            self.say("processor %d: %s" % (place, text))
        states = {"ready": [job.number for job in machine.queue], "sleeping": [], "waiting": [], "frozen": []}
        for job in machine.jobs:
            if job.state == "sleeping":
                states["sleeping"].append("%d until %d" % (job.number, job.wakes))
            elif job.state == "waiting":
                kinds = {Lock: "lock", Box: "box"}
                what = "its jobs" if job.waits == "jobs" else "%s %s" % (kinds[type(job.waits)], job.waits.name)
                states["waiting"].append("%d for %s" % (job.number, what))
            elif job.state == "frozen":
                states["frozen"].append(job.number)
        for state, items in states.items():
            if items:
                self.say("%s: %s" % (state, join(items)))

    def do_chart(self, ticks):
        machine = self.machine
        if not machine.time:
            raise Problem("no ticks yet")
        begin = max(0, machine.time - ticks)
        self.say("ticks %d to %d" % (begin, machine.time - 1))
        rows = []
        for job in machine.jobs:
            row = "".join(job.past[max(0, begin - job.born):])
            if row:
                title = "%d %s" % (job.number, job.program.name)
                rows.append((title, " " * max(0, job.born - begin) + row))
        width = max([len(title) for title, _ in rows], default=0)
        for title, row in rows:
            self.say("%s |%s|" % (title.ljust(width), row.ljust(machine.time - begin)))
        if not rows:
            self.say("no jobs")

    @staticmethod
    def blockers(job):
        """The jobs for which a job waits."""
        if job.state != "waiting" or isinstance(job.waits, Box):
            return []
        if isinstance(job.waits, Lock):
            return job.waits.owners
        return [child for child in job.children if not child.over()]

    def do_waits(self):
        circle, found = [], False
        for job in self.machine.jobs:
            if job.state != "waiting":
                continue
            found = True
            if isinstance(job.waits, Lock):
                owners = job.waits.owners
                text = "lock %s of job%s %s" % (job.waits.name, "s" * (len(owners) > 1), join(owner.number for owner in owners))
            elif isinstance(job.waits, Box):
                word = "get" if job in job.waits.getters else "put"
                text = "box %s to %s %d" % (job.waits.name, word, job.amount)
            else:
                text = "jobs %s" % join(child.number for child in self.blockers(job))
            self.say("job %d waits for %s" % (job.number, text))
            seen, todo = set(), list(self.blockers(job))
            while todo:
                other = todo.pop()
                if other.number not in seen:
                    seen.add(other.number)
                    todo += self.blockers(other)
            if job.number in seen:
                circle.append(job.number)
        if circle:
            self.say("in a circle: " + join(circle))
        if not found:
            self.say("no job waits")

    def do_things(self):
        machine = self.machine
        for lock in machine.locks.values():
            text = ("shared by " if lock.shared else "job ") + join(job.number for job in lock.owners) if lock.owners else "free"
            if lock.line:
                text += ", then " + join("%d%s" % (job.number, " (share)" * job.sharing) for job in lock.line)
            self.say("lock %s: %s" % (lock.name, text))
        for box in machine.boxes.values():
            text = "%d of %d" % (box.content, box.size)
            for title, line in (("get", box.getters), ("put", box.putters)):
                if line:
                    text += ", to %s: %s" % (title, join("%d (%d)" % (job.number, job.amount) for job in line))
            self.say("box %s: %s" % (box.name, text))
        if not machine.locks and not machine.boxes:
            self.say("no locks or boxes")

    def do_report(self):
        machine = self.machine
        over = [job for job in machine.jobs if job.over()]
        self.say("time %d, %d jobs, %d over" % (machine.time, len(machine.jobs), len(over)))
        for job in machine.jobs:
            state = "%s at %d" % (job.state, job.end) if job.over() else job.state
            counts = [job.past.count(mark) for mark in ".-wf"]
            text = "job %d %s: %s, from %d, rank %d, worked %d, ready %d, slept %d, waited %d, frozen %d" % (
                job.number, job.program.name, state, job.born, job.rank, len(job.past) - sum(counts), *counts)
            self.say(text + (", pushed off %d times" % job.pushed if job.pushed else ""))
        for place in range(len(machine.processors)):
            busy = machine.busy[place]
            self.say("processor %d: %d ticks, %d%%" % (place + 1, busy, 100 * busy // max(1, machine.time)))
        for title in self.programs:
            jobs = [job for job in machine.jobs if job.program.name == title]
            ended = [job.end - job.born for job in jobs if job.state == "ended"]
            mean = "%d" % (sum(ended) // len(ended)) if ended else "-"
            self.say("program %s: %d jobs, %d ended, mean time %s" % (title, len(jobs), len(ended), mean))


def main():
    shell = Shell(sys.stdin.read())
    shell.run()
    if shell.out:
        print("\n".join(shell.out))


main()
