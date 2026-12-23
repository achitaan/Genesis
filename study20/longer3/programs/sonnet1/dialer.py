#!/usr/bin/env python3
"""dialer: a telephone switchboard with forwarding, groups, hold and transfer."""
import re
import sys
from dataclasses import dataclass, field

NAME_RE = re.compile(r"[a-z][a-z0-9]*")
SECONDS_RE = re.compile(r"[1-9][0-9]*")
RING_LIMIT = 20
FORWARD_KINDS = ("always", "busy", "noanswer")
RING, TALK = "ring", "talk"


class DialerError(Exception):
    """The message is the E of 'error E'."""


@dataclass
class Line:
    name: str
    active: "Call" = None
    held: "Call" = None
    forwards: dict = field(default_factory=dict)  # kind -> target name

    @property
    def busy(self):
        return self.active is not None

    def drop(self, call):
        if self.active is call:
            self.active = None
        if self.held is call:
            self.held = None

    def replace(self, old, new):
        """Put a new call in the slot that holds an old one."""
        if self.active is old:
            self.active = new
        elif self.held is old:
            self.held = new


@dataclass
class Call:
    number: int
    caller: Line
    rung: Line = None          # last line rung
    state: str = RING          # ring, talk or the end reason
    ring_start: int = 0
    talk_start: int = None
    end_time: int = None
    group: str = None          # group that chose the rung line, if any
    routed: set = field(default_factory=set)

    @property
    def ringing(self):
        return self.state == RING

    def partner_of(self, line):
        return self.rung if line is self.caller else self.caller

    def talk_seconds(self, now):
        if self.talk_start is None:
            return 0
        return (now if self.end_time is None else self.end_time) - self.talk_start


class Switchboard:
    def __init__(self):
        self.time = 0
        self.lines = {}    # name -> Line, in creation order
        self.groups = {}   # name -> list of member Lines
        self.calls = []    # call number n is at index n - 1
        self.ringing = {}  # number -> Call still ringing

    def emit(self, text):
        print(text)

    # ----- lookups

    def line(self, name):
        if name not in self.lines:
            raise DialerError(f"unknown {name}")
        return self.lines[name]

    def require_target(self, name):
        if name not in self.lines and name not in self.groups:
            raise DialerError(f"unknown {name}")

    def require_new_name(self, name):
        if name in self.lines or name in self.groups:
            raise DialerError(f"duplicate {name}")

    # ----- call life cycle

    def new_call(self, caller):
        call = Call(len(self.calls) + 1, caller)
        self.calls.append(call)
        return call

    def route(self, call, target):
        while True:
            if target in call.routed:
                self.end(call, "loop")
                return
            call.routed.add(target)
            if target in self.groups:
                self.ring_group(call, target, 0, "busy")
                return
            line = self.lines[target]
            if "always" in line.forwards:
                target = line.forwards["always"]
            elif not line.busy:
                self.ring(call, line, None)
                return
            elif "busy" in line.forwards:
                target = line.forwards["busy"]
            else:
                self.end(call, "busy")
                return

    def ring_group(self, call, group, start, failure):
        for member in self.groups[group][start:]:
            if not member.busy:
                self.ring(call, member, group)
                return
        self.end(call, failure)

    def ring(self, call, line, group):
        call.rung = line
        call.group = group
        call.ring_start = self.time
        line.active = call
        self.ringing[call.number] = call
        self.emit(f"{self.time} #{call.number} ring {line.name}")

    def talk(self, call):
        call.state = TALK
        call.talk_start = self.time
        self.ringing.pop(call.number, None)
        self.emit(f"{self.time} #{call.number} talk "
                  f"{call.caller.name} {call.rung.name}")

    def end(self, call, reason):
        call.state = reason
        call.end_time = self.time
        self.ringing.pop(call.number, None)
        call.caller.drop(call)
        if call.rung:
            call.rung.drop(call)
        self.emit(f"{self.time} #{call.number} end {reason}")

    def expire(self, call):
        line = call.rung
        line.drop(call)
        del self.ringing[call.number]
        if call.group:
            position = self.groups[call.group].index(line)
            self.ring_group(call, call.group, position + 1, "noanswer")
        elif "noanswer" in line.forwards:
            self.route(call, line.forwards["noanswer"])
        else:
            self.end(call, "noanswer")

    # ----- commands

    def add_line(self, name):
        self.require_new_name(name)
        self.lines[name] = Line(name)

    def add_group(self, name, *members):
        self.require_new_name(name)
        chosen = []
        for member in members:
            line = self.line(member)
            if line in chosen:
                raise DialerError(f"duplicate {member}")
            chosen.append(line)
        self.groups[name] = chosen

    def forward(self, name, kind, target):
        line = self.line(name)
        if target == "off":
            line.forwards.pop(kind, None)
        else:
            self.require_target(target)
            line.forwards[kind] = target

    def call(self, name, target):
        caller = self.line(name)
        self.require_target(target)
        if caller.busy:
            raise DialerError("busy")
        call = self.new_call(caller)
        caller.active = call
        self.route(call, target)

    def active_call(self, line):
        if line.active is None:
            raise DialerError("idle")
        return line.active

    def answer(self, name):
        line = self.line(name)
        call = self.active_call(line)
        if not (call.ringing and call.rung is line):
            raise DialerError("state")
        self.talk(call)

    def hang(self, name):
        line = self.line(name)
        call = self.active_call(line)
        if not call.ringing:
            reason = "hangup"
        elif call.caller is line:
            reason = "cancel"
        else:
            reason = "reject"
        self.end(call, reason)

    def hold(self, name):
        line = self.line(name)
        call = self.active_call(line)
        if call.ringing:
            raise DialerError("ringing")
        if line.held:
            raise DialerError("full")
        line.active, line.held = None, call

    def swap(self, name):
        line = self.line(name)
        if line.held is None:
            raise DialerError("empty")
        if line.active and line.active.ringing:
            raise DialerError("ringing")
        line.active, line.held = line.held, line.active

    def transfer(self, name):
        line = self.line(name)
        active = self.active_call(line)
        if active.ringing:
            raise DialerError("ringing")
        held = line.held
        if held is None:
            raise DialerError("empty")
        caller, rung = held.partner_of(line), active.partner_of(line)
        if caller is rung:
            raise DialerError("same")

        # Remember each partner's side before ending the old calls frees it.
        caller_holds = caller.held is held
        rung_holds = rung.held is active
        self.end(active, "transfer")
        self.end(held, "transfer")
        call = self.new_call(caller)
        call.rung = rung
        for partner, holds in ((caller, caller_holds), (rung, rung_holds)):
            if holds:
                partner.held = call
            else:
                partner.active = call
        self.talk(call)

    def wait(self, seconds):
        deadline = self.time + int(seconds)
        while self.ringing:
            call = min(self.ringing.values(),
                       key=lambda c: (c.ring_start, c.number))
            if call.ring_start + RING_LIMIT > deadline:
                break
            self.time = call.ring_start + RING_LIMIT
            self.expire(call)
        self.time = deadline

    def status(self):
        def label(call):
            return call.number if call else "-"

        for line in self.lines.values():
            self.emit(f"{line.name} active={label(line.active)}"
                      f" held={label(line.held)}")

    def list_calls(self):
        for call in self.calls:
            rung = call.rung.name if call.rung else "-"
            self.emit(f"#{call.number} {call.caller.name} {rung} {call.state} "
                      f"{call.talk_seconds(self.time)}")


def is_name(word):
    return word != "off" and NAME_RE.fullmatch(word) is not None


def names(count):
    """A syntax rule: exactly `count` names."""
    return lambda args: len(args) == count and all(map(is_name, args))


def group_syntax(args):
    return len(args) >= 2 and all(map(is_name, args))


def forward_syntax(args):
    return (len(args) == 3 and is_name(args[0]) and args[1] in FORWARD_KINDS
            and (args[2] == "off" or is_name(args[2])))


def wait_syntax(args):
    return len(args) == 1 and SECONDS_RE.fullmatch(args[0]) is not None


# command -> (syntax rule, Switchboard method)
COMMANDS = {
    "line": (names(1), Switchboard.add_line),
    "group": (group_syntax, Switchboard.add_group),
    "forward": (forward_syntax, Switchboard.forward),
    "call": (names(2), Switchboard.call),
    "answer": (names(1), Switchboard.answer),
    "hang": (names(1), Switchboard.hang),
    "hold": (names(1), Switchboard.hold),
    "swap": (names(1), Switchboard.swap),
    "transfer": (names(1), Switchboard.transfer),
    "wait": (wait_syntax, Switchboard.wait),
    "status": (names(0), Switchboard.status),
    "calls": (names(0), Switchboard.list_calls),
}


def execute(board, words):
    command, args = words[0], words[1:]
    if command not in COMMANDS or not COMMANDS[command][0](args):
        raise DialerError("syntax")
    COMMANDS[command][1](board, *args)


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    board = Switchboard()
    for line in sys.stdin.read().split("\n"):
        words = [w for w in line.rstrip("\r").split(" ") if w]
        if not words:
            continue
        try:
            execute(board, words)
        except DialerError as error:
            print(f"error {error}")


if __name__ == "__main__":
    main()
