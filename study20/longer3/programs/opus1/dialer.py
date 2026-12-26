"""Dialer: a telephone switchboard with forwarding, groups, hold and transfer.

Switchboard holds the state and the behaviour. Interpreter checks the syntax of
each command and passes it on.
"""

import heapq
import re
import sys
from dataclasses import dataclass, field

RING_SECONDS = 20
FORWARD_CONDITIONS = ("always", "busy", "noanswer")

NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
SECONDS_PATTERN = re.compile(r"[1-9][0-9]*")


class CommandError(Exception):
    """A problem that rejects the current command."""


def require(condition, problem):
    if not condition:
        raise CommandError(problem)


@dataclass(eq=False)
class Line:
    name: str
    forwards: dict = field(default_factory=dict)  # condition -> Line or Group
    active: "Call | None" = None
    held: "Call | None" = None

    @property
    def busy(self):
        return self.active is not None

    def release(self, call):
        if self.active is call:
            self.active = None
        if self.held is call:
            self.held = None

    def replace(self, old, new):
        """Put a new call where the old one is, active or held."""
        if self.active is old:
            self.active = new
        if self.held is old:
            self.held = new


@dataclass(eq=False)
class Group:
    name: str
    members: list


@dataclass(eq=False)
class Call:
    id: int
    caller: Line
    state: str = "ring"  # "ring", "talk" or the reason it ended
    rung: Line | None = None  # the last line rung
    group: Group | None = None  # the group that chose the rung line
    ring_deadline: int | None = None  # None unless ringing
    visited: set = field(default_factory=set)  # names of targets routed to
    talk_start: int | None = None
    talk_end: int | None = None

    @property
    def ringing(self):
        return self.state == "ring"

    @property
    def talking(self):
        return self.state == "talk"

    def partner(self, line):
        return self.rung if line is self.caller else self.caller

    def talk_seconds(self, now):
        if self.talk_start is None:
            return 0
        end = now if self.talk_end is None else self.talk_end
        return end - self.talk_start


class Switchboard:
    def __init__(self, emit):
        self.emit = emit  # called with each output line
        self.time = 0
        self.lines = {}
        self.groups = {}
        self.calls = []
        self.rings = []  # heap of (deadline, call ID); may hold stale entries

    # Lookup

    def find_line(self, name):
        require(name in self.lines, f"unknown {name}")
        return self.lines[name]

    def find_target(self, name):
        return self.groups[name] if name in self.groups else self.find_line(name)

    def require_new_name(self, name):
        taken = name in self.lines or name in self.groups
        require(not taken, f"duplicate {name}")

    # Commands

    def add_line(self, name):
        self.require_new_name(name)
        self.lines[name] = Line(name)

    def add_group(self, name, member_names):
        self.require_new_name(name)
        members = []
        for member_name in member_names:
            member = self.find_line(member_name)
            require(member not in members, f"duplicate {member_name}")
            members.append(member)
        self.groups[name] = Group(name, members)

    def set_forward(self, name, condition, target_name):
        """Set a forward, or remove it if target_name is None."""
        line = self.find_line(name)
        if target_name is None:
            line.forwards.pop(condition, None)
        else:
            line.forwards[condition] = self.find_target(target_name)

    def place_call(self, caller_name, target_name):
        caller = self.find_line(caller_name)
        target = self.find_target(target_name)
        require(not caller.busy, "busy")
        call = self._new_call(caller)
        caller.active = call
        self._route(call, target)

    def answer(self, name):
        line = self.find_line(name)
        call = line.active
        require(call, "idle")
        require(call.ringing and call.rung is line, "state")
        self._talk(call)

    def hang(self, name):
        line = self.find_line(name)
        call = line.active
        require(call, "idle")
        if call.talking:
            reason = "hangup"
        else:
            reason = "cancel" if line is call.caller else "reject"
        self._end(call, reason)

    def hold(self, name):
        line = self.find_line(name)
        require(line.active, "idle")
        require(not line.active.ringing, "ringing")
        require(line.held is None, "full")
        line.active, line.held = None, line.active

    def swap(self, name):
        line = self.find_line(name)
        require(line.held, "empty")
        require(line.active is None or not line.active.ringing, "ringing")
        line.active, line.held = line.held, line.active

    def transfer(self, name):
        line = self.find_line(name)
        active, held = line.active, line.held
        require(active, "idle")
        require(not active.ringing, "ringing")
        require(held, "empty")
        caller, rung = held.partner(line), active.partner(line)
        require(caller is not rung, "same")

        joined = self._new_call(caller)
        joined.rung = rung
        # The partners move to the new call first, so that ending the old
        # calls releases only the transferring line.
        caller.replace(held, joined)
        rung.replace(active, joined)
        self._end(active, "transfer")
        self._end(held, "transfer")
        self._talk(joined)

    def wait(self, seconds):
        end = self.time + seconds
        while self.rings and self.rings[0][0] <= end:
            deadline, call_id = heapq.heappop(self.rings)
            call = self.calls[call_id - 1]
            if call.ring_deadline == deadline:
                self.time = deadline
                self._expire_ring(call)
        self.time = end

    def print_status(self):
        def show(call):
            return "-" if call is None else call.id

        for line in self.lines.values():
            self.emit(f"{line.name} active={show(line.active)} held={show(line.held)}")

    def print_calls(self):
        for call in self.calls:
            rung = call.rung.name if call.rung else "-"
            seconds = call.talk_seconds(self.time)
            self.emit(f"#{call.id} {call.caller.name} {rung} {call.state} {seconds}")

    # Call progress

    def _event(self, call, text):
        self.emit(f"{self.time} #{call.id} {text}")

    def _new_call(self, caller):
        call = Call(len(self.calls) + 1, caller)
        self.calls.append(call)
        return call

    def _route(self, call, target):
        """Follow forwards from target until a line rings or the call ends."""
        while True:
            if target.name in call.visited:
                self._end(call, "loop")
                return
            call.visited.add(target.name)
            if isinstance(target, Group):
                self._ring_first_free(call, target, target.members, "busy")
                return
            if "always" in target.forwards:
                target = target.forwards["always"]
            elif not target.busy:
                self._ring(call, target, None)
                return
            elif "busy" in target.forwards:
                target = target.forwards["busy"]
            else:
                self._end(call, "busy")
                return

    def _ring_first_free(self, call, group, candidates, failure):
        for member in candidates:
            if not member.busy:
                self._ring(call, member, group)
                return
        self._end(call, failure)

    def _ring(self, call, line, group):
        line.active = call
        call.rung = line
        call.group = group
        call.ring_deadline = self.time + RING_SECONDS
        heapq.heappush(self.rings, (call.ring_deadline, call.id))
        self._event(call, f"ring {line.name}")

    def _expire_ring(self, call):
        line, group = call.rung, call.group
        line.release(call)
        call.ring_deadline = None
        if group is not None:
            later = group.members[group.members.index(line) + 1 :]
            self._ring_first_free(call, group, later, "noanswer")
        elif "noanswer" in line.forwards:
            self._route(call, line.forwards["noanswer"])
        else:
            self._end(call, "noanswer")

    def _talk(self, call):
        call.state = "talk"
        call.ring_deadline = None
        call.talk_start = self.time
        self._event(call, f"talk {call.caller.name} {call.rung.name}")

    def _end(self, call, reason):
        if call.talking:
            call.talk_end = self.time
        call.state = reason
        call.ring_deadline = None
        call.caller.release(call)
        if call.rung is not None:
            call.rung.release(call)
        self._event(call, f"end {reason}")


# -------------------------------------------------------------- interpreter


def check_syntax(condition):
    require(condition, "syntax")


def check_names(words):
    check_syntax(all(NAME_PATTERN.fullmatch(w) and w != "off" for w in words))


class Interpreter:
    def __init__(self, emit):
        self.emit = emit
        self.board = board = Switchboard(emit)
        # Commands whose arguments are a fixed number of names.
        self.simple_commands = {
            "line": (1, board.add_line),
            "call": (2, board.place_call),
            "answer": (1, board.answer),
            "hang": (1, board.hang),
            "hold": (1, board.hold),
            "swap": (1, board.swap),
            "transfer": (1, board.transfer),
            "status": (0, board.print_status),
            "calls": (0, board.print_calls),
        }
        self.special_commands = {
            "group": self.group,
            "forward": self.forward,
            "wait": self.wait,
        }

    def run(self, source):
        for line in source.split("\n"):
            words = [word for word in line.split(" ") if word]
            if not words:
                continue
            try:
                self.execute(*words)
            except CommandError as error:
                self.emit(f"error {error}")

    def execute(self, keyword, *arguments):
        if keyword in self.special_commands:
            self.special_commands[keyword](arguments)
            return
        check_syntax(keyword in self.simple_commands)
        count, action = self.simple_commands[keyword]
        check_syntax(len(arguments) == count)
        check_names(arguments)
        action(*arguments)

    def group(self, arguments):
        check_syntax(len(arguments) >= 2)
        check_names(arguments)
        self.board.add_group(arguments[0], arguments[1:])

    def forward(self, arguments):
        check_syntax(len(arguments) == 3 and arguments[1] in FORWARD_CONDITIONS)
        name, condition, target = arguments
        check_names([name])
        if target == "off":
            target = None
        else:
            check_names([target])
        self.board.set_forward(name, condition, target)

    def wait(self, arguments):
        check_syntax(len(arguments) == 1 and SECONDS_PATTERN.fullmatch(arguments[0]))
        self.board.wait(int(arguments[0]))


def main():
    sys.set_int_max_str_digits(0)  # waiting times are unbounded
    Interpreter(print).run(sys.stdin.read())


if __name__ == "__main__":
    main()
