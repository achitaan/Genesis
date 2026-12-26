"""dialer: a telephone switchboard with forwarding, groups, hold and transfer.

Switchboard holds the lines, groups, calls and clock and performs valid
operations. Console parses commands, reports errors in the specified order and
only then calls the switchboard, so a failing command changes nothing.
"""

import heapq
import re
import sys
from dataclasses import dataclass, field

NAME = re.compile(r"[a-z][a-z0-9]*")
SECONDS = re.compile(r"[1-9][0-9]*")
OFF = "off"
FORWARD_KINDS = ("always", "busy", "noanswer")
RING_LIMIT = 20

RING, TALK = "ring", "talk"  # any other call state is an end reason


class CommandError(Exception):
    """A problem with a command; its text is the E of "error E"."""


def require(condition, error="syntax"):
    if not condition:
        raise CommandError(error)


# --- Switchboard ------------------------------------------------------------


@dataclass(eq=False)
class Line:
    name: str
    active: "Call | None" = None
    held: "Call | None" = None
    forwards: dict[str, "Line | Group"] = field(default_factory=dict)

    def replace(self, old, new):
        """Put new in the slot, active or held, that holds the call old."""
        if self.active is old:
            self.active = new
        elif self.held is old:
            self.held = new


@dataclass(eq=False)
class Group:
    name: str
    members: list[Line]


@dataclass(eq=False)
class Call:
    id: int
    caller: Line
    state: str | None = None  # None only until it is first routed
    rung: Line | None = None  # the last rung line
    group: Group | None = None  # the group that chose the rung line, if any
    deadline: int = 0  # when the current ring expires
    talk_start: int | None = None
    end_time: int | None = None
    visited: set = field(default_factory=set)  # targets it was routed to

    def partner_of(self, line):
        return self.rung if line is self.caller else self.caller

    def talk_seconds(self, now):
        if self.talk_start is None:
            return 0
        return (now if self.end_time is None else self.end_time) - self.talk_start


class Switchboard:
    def __init__(self):
        self.lines = {}
        self.groups = {}
        self.calls = []
        self.events = []  # printable events not yet collected
        self._now = 0
        self._expiries = []  # heap of (deadline, call ID), some outdated

    # Operations; the caller has checked that they are allowed.

    def start_call(self, caller, target):
        call = self._new_call(caller)
        caller.active = call
        self._route(call, target)

    def answer(self, line):
        self._talk(line.active)

    def hang(self, line):
        call = line.active
        if call.state == TALK:
            reason = "hangup"
        else:
            reason = "cancel" if line is call.caller else "reject"
        self._end(call, reason)

    def hold(self, line):
        line.active, line.held = None, line.active

    def swap(self, line):
        line.active, line.held = line.held, line.active

    def transfer(self, line):
        first, second = line.active, line.held
        rung, caller = first.partner_of(line), second.partner_of(line)
        call = self._new_call(caller)
        call.rung = rung
        # Hand over the partners' slots first, so that ending keeps them.
        rung.replace(first, call)
        caller.replace(second, call)
        self._end(first, "transfer")
        self._end(second, "transfer")
        self._talk(call)

    def wait(self, seconds):
        until = self._now + seconds
        while self._expiries and self._expiries[0][0] <= until:
            deadline, call_id = heapq.heappop(self._expiries)
            call = self.calls[call_id - 1]
            if call.state == RING and call.deadline == deadline:
                self._now = deadline
                self._expire(call)
        self._now = until

    # Reports

    def status(self):
        def show(call):
            return call.id if call else "-"

        return [f"{line.name} active={show(line.active)} held={show(line.held)}"
                for line in self.lines.values()]

    def call_list(self):
        return [
            f"#{call.id} {call.caller.name} {call.rung.name if call.rung else '-'} "
            f"{call.state} {call.talk_seconds(self._now)}"
            for call in self.calls
        ]

    # Call progress

    def _new_call(self, caller):
        call = Call(len(self.calls) + 1, caller)
        self.calls.append(call)
        return call

    def _log(self, call, event):
        self.events.append(f"{self._now} #{call.id} {event}")

    def _route(self, call, target):
        """Follow forwards from target until a line rings or the call ends."""
        while target not in call.visited:
            call.visited.add(target)
            if isinstance(target, Group):
                self._ring_member(call, target, target.members, "busy")
                return
            if "always" in target.forwards:
                target = target.forwards["always"]
            elif not target.active:
                self._ring(call, target, None)
                return
            elif "busy" in target.forwards:
                target = target.forwards["busy"]
            else:
                self._end(call, "busy")
                return
        self._end(call, "loop")

    def _ring_member(self, call, group, candidates, failure):
        """Ring the first free candidate, or end the call with failure."""
        for member in candidates:
            if not member.active:
                self._ring(call, member, group)
                return
        self._end(call, failure)

    def _ring(self, call, line, group):
        line.active = call
        call.state = RING
        call.rung = line
        call.group = group
        call.deadline = self._now + RING_LIMIT
        heapq.heappush(self._expiries, (call.deadline, call.id))
        self._log(call, f"ring {line.name}")

    def _expire(self, call):
        line, group = call.rung, call.group
        line.active = None
        if group:
            later_members = group.members[group.members.index(line) + 1:]
            self._ring_member(call, group, later_members, "noanswer")
        elif "noanswer" in line.forwards:
            self._route(call, line.forwards["noanswer"])
        else:
            self._end(call, "noanswer")

    def _talk(self, call):
        call.state = TALK
        call.talk_start = self._now
        self._log(call, f"talk {call.caller.name} {call.rung.name}")

    def _end(self, call, reason):
        call.state = reason
        call.end_time = self._now
        for line in (call.caller, call.rung):
            if line:
                line.replace(call, None)
        self._log(call, f"end {reason}")


# --- Commands ---------------------------------------------------------------


def is_name(word):
    return word != OFF and NAME.fullmatch(word) is not None


class Console:
    """Parses and checks commands, then runs them on a switchboard."""

    def __init__(self):
        self._board = Switchboard()
        self._commands = {
            "line": self._line,
            "group": self._group,
            "forward": self._forward,
            "call": self._call,
            "answer": self._answer,
            "hang": self._hang,
            "hold": self._hold,
            "swap": self._swap,
            "transfer": self._transfer,
            "wait": self._wait,
            "status": self._status,
            "calls": self._calls,
        }

    def execute(self, words):
        """Run one command and return the lines it prints."""
        command, *arguments = words
        require(command in self._commands)
        report = self._commands[command](arguments)
        events, self._board.events = self._board.events, []
        return events + (report or [])

    # Argument checks

    @staticmethod
    def _require_names(words, count):
        require(len(words) == count and all(map(is_name, words)))

    def _require_new(self, name):
        taken = name in self._board.lines or name in self._board.groups
        require(not taken, f"duplicate {name}")

    def _find_line(self, name):
        require(name in self._board.lines, f"unknown {name}")
        return self._board.lines[name]

    def _find_target(self, name):
        return self._board.groups.get(name) or self._find_line(name)

    def _sole_line(self, arguments):
        self._require_names(arguments, 1)
        return self._find_line(arguments[0])

    @staticmethod
    def _require_not_ringing(line):
        require(not line.active or line.active.state != RING, "ringing")

    # Commands

    def _line(self, arguments):
        self._require_names(arguments, 1)
        name = arguments[0]
        self._require_new(name)
        self._board.lines[name] = Line(name)

    def _group(self, arguments):
        require(len(arguments) >= 2)
        self._require_names(arguments, len(arguments))
        name, *member_names = arguments
        self._require_new(name)
        members = {}
        for member_name in member_names:
            member = self._find_line(member_name)
            require(member_name not in members, f"duplicate {member_name}")
            members[member_name] = member
        self._board.groups[name] = Group(name, list(members.values()))

    def _forward(self, arguments):
        require(len(arguments) == 3)
        name, kind, target_name = arguments
        require(is_name(name) and kind in FORWARD_KINDS)
        require(target_name == OFF or is_name(target_name))
        line = self._find_line(name)
        if target_name == OFF:
            line.forwards.pop(kind, None)
        else:
            line.forwards[kind] = self._find_target(target_name)

    def _call(self, arguments):
        self._require_names(arguments, 2)
        caller = self._find_line(arguments[0])
        target = self._find_target(arguments[1])
        require(not caller.active, "busy")
        self._board.start_call(caller, target)

    def _answer(self, arguments):
        line = self._sole_line(arguments)
        call = line.active
        require(call, "idle")
        require(call.state == RING and call.rung is line, "state")
        self._board.answer(line)

    def _hang(self, arguments):
        line = self._sole_line(arguments)
        require(line.active, "idle")
        self._board.hang(line)

    def _hold(self, arguments):
        line = self._sole_line(arguments)
        require(line.active, "idle")
        self._require_not_ringing(line)
        require(not line.held, "full")
        self._board.hold(line)

    def _swap(self, arguments):
        line = self._sole_line(arguments)
        require(line.held, "empty")
        self._require_not_ringing(line)
        self._board.swap(line)

    def _transfer(self, arguments):
        line = self._sole_line(arguments)
        require(line.active, "idle")
        self._require_not_ringing(line)
        require(line.held, "empty")
        partners = [call.partner_of(line) for call in (line.active, line.held)]
        require(partners[0] is not partners[1], "same")
        self._board.transfer(line)

    def _wait(self, arguments):
        require(len(arguments) == 1 and SECONDS.fullmatch(arguments[0]))
        self._board.wait(int(arguments[0]))

    def _status(self, arguments):
        require(not arguments)
        return self._board.status()

    def _calls(self, arguments):
        require(not arguments)
        return self._board.call_list()


def run(text):
    """Execute every command in text and yield the output lines."""
    console = Console()
    for line in text.split("\n"):
        words = [word for word in line.split(" ") if word]
        if not words:
            continue
        try:
            yield from console.execute(words)
        except CommandError as error:
            yield f"error {error}"


def main():
    sys.set_int_max_str_digits(0)  # waiting times are unbounded
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
