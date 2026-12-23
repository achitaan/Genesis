#!/usr/bin/env python3
"""dialer: a telephone switchboard with forwarding, groups, hold and transfer.

Switchboard holds all state. Every command method checks its errors before it
changes anything.
"""

import re
import sys
from dataclasses import dataclass, field

NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
COUNT_PATTERN = re.compile(r"[1-9][0-9]*")
FORWARD_MODES = ("always", "busy", "noanswer")
RING_LIMIT = 20

RING, TALK = "ring", "talk"     # any other call state is an end reason


class DialerError(Exception):
    """A rejected command; the message is the E of "error E"."""


@dataclass(eq=False)
class Line:
    name: str
    active: "Call" = None
    held: "Call" = None
    forwards: dict = field(default_factory=dict)   # mode -> target name

    @property
    def busy(self):
        return self.active is not None

    def release(self, call):
        if self.active is call:
            self.active = None
        if self.held is call:
            self.held = None


@dataclass(eq=False)
class Call:
    ident: int
    caller: Line
    rung: Line = None              # last line rung
    state: str = None
    ring_start: int = 0
    talk_start: int = None
    end_time: int = None
    group: tuple = None            # (members, index) if a group chose rung
    routed: set = field(default_factory=set)

    def partner(self, line):
        return self.rung if line is self.caller else self.caller

    def duration(self, now):
        if self.talk_start is None:
            return 0
        end = now if self.end_time is None else self.end_time
        return end - self.talk_start


class Switchboard:
    def __init__(self):
        self.time = 0
        self.lines = {}      # name -> Line, in creation order
        self.groups = {}     # name -> list of Line
        self.calls = []      # call with ID n is at index n - 1

    # ------------------------------------------------------------ helpers

    def event(self, call, text):
        print(f"{self.time} #{call.ident} {text}")

    def line(self, name):
        if name not in self.lines:
            raise DialerError(f"unknown {name}")
        return self.lines[name]

    def check_target(self, name):
        if name not in self.lines and name not in self.groups:
            raise DialerError(f"unknown {name}")

    def check_new_name(self, name):
        if name in self.lines or name in self.groups:
            raise DialerError(f"duplicate {name}")

    def new_call(self, caller):
        call = Call(len(self.calls) + 1, caller)
        self.calls.append(call)
        return call

    # ------------------------------------------------------------ call flow

    def route(self, call, target):
        """Send a call towards a line or group, following forwards."""
        while True:
            if target in call.routed:
                return self.end(call, "loop")
            call.routed.add(target)
            if target in self.groups:
                if not self.ring_group(call, self.groups[target], 0):
                    self.end(call, "busy")
                return
            line = self.lines[target]
            if "always" in line.forwards:
                target = line.forwards["always"]
            elif not line.busy:
                return self.ring(call, line)
            elif "busy" in line.forwards:
                target = line.forwards["busy"]
            else:
                return self.end(call, "busy")

    def ring_group(self, call, members, first):
        """Ring the first free member from index first; report success."""
        for index in range(first, len(members)):
            if not members[index].busy:
                self.ring(call, members[index], (members, index))
                return True
        return False

    def ring(self, call, line, group=None):
        call.rung, call.group = line, group
        call.state, call.ring_start = RING, self.time
        line.active = call
        self.event(call, f"ring {line.name}")

    def talk(self, call):
        call.state, call.talk_start = TALK, self.time
        self.event(call, f"talk {call.caller.name} {call.rung.name}")

    def end(self, call, reason):
        call.state, call.end_time = reason, self.time
        call.caller.release(call)
        if call.rung:
            call.rung.release(call)
        self.event(call, f"end {reason}")

    def expire(self, call):
        line = call.rung
        line.release(call)
        if call.group:
            members, index = call.group
            if not self.ring_group(call, members, index + 1):
                self.end(call, "noanswer")
        elif "noanswer" in line.forwards:
            self.route(call, line.forwards["noanswer"])
        else:
            self.end(call, "noanswer")

    # ------------------------------------------------------------ commands

    def add_line(self, name):
        self.check_new_name(name)
        self.lines[name] = Line(name)

    def add_group(self, name, *members):
        self.check_new_name(name)
        chosen = []
        for member in members:
            line = self.line(member)
            if line in chosen:
                raise DialerError(f"duplicate {member}")
            chosen.append(line)
        self.groups[name] = chosen

    def forward(self, name, mode, target):
        line = self.line(name)
        if target == "off":
            line.forwards.pop(mode, None)
        else:
            self.check_target(target)
            line.forwards[mode] = target

    def place_call(self, name, target):
        caller = self.line(name)
        self.check_target(target)
        if caller.busy:
            raise DialerError("busy")
        call = self.new_call(caller)
        caller.active = call
        self.route(call, target)

    def answer(self, name):
        line = self.line(name)
        call = line.active
        if call is None:
            raise DialerError("idle")
        if call.state != RING or call.rung is not line:
            raise DialerError("state")
        self.talk(call)

    def hang(self, name):
        line = self.line(name)
        call = line.active
        if call is None:
            raise DialerError("idle")
        if call.state == TALK:
            reason = "hangup"
        else:
            reason = "cancel" if line is call.caller else "reject"
        self.end(call, reason)

    def hold(self, name):
        line = self.line(name)
        if line.active is None:
            raise DialerError("idle")
        if line.active.state == RING:
            raise DialerError("ringing")
        if line.held:
            raise DialerError("full")
        line.active, line.held = None, line.active

    def swap(self, name):
        line = self.line(name)
        if line.held is None:
            raise DialerError("empty")
        if line.active and line.active.state == RING:
            raise DialerError("ringing")
        line.active, line.held = line.held, line.active

    def transfer(self, name):
        line = self.line(name)
        active, held = line.active, line.held
        if active is None:
            raise DialerError("idle")
        if active.state == RING:
            raise DialerError("ringing")
        if held is None:
            raise DialerError("empty")
        active_partner = active.partner(line)
        held_partner = held.partner(line)
        if active_partner is held_partner:
            raise DialerError("same")
        caller_holds = held_partner.held is held
        rung_holds = active_partner.held is active
        self.end(active, "transfer")
        self.end(held, "transfer")
        call = self.new_call(held_partner)
        call.rung = active_partner
        setattr(held_partner, "held" if caller_holds else "active", call)
        setattr(active_partner, "held" if rung_holds else "active", call)
        self.talk(call)

    def wait(self, seconds):
        finish = self.time + seconds
        while True:
            due = [(call.ring_start + RING_LIMIT, call.ident, call)
                   for line in self.lines.values()
                   for call in [line.active]
                   if call and call.state == RING and call.rung is line]
            if not due:
                break
            when, _, call = min(due, key=lambda item: item[:2])
            if when > finish:
                break
            self.time = when
            self.expire(call)
        self.time = finish

    def status(self):
        for line in self.lines.values():
            active = line.active.ident if line.active else "-"
            held = line.held.ident if line.held else "-"
            print(f"{line.name} active={active} held={held}")

    def list_calls(self):
        for call in self.calls:
            rung = call.rung.name if call.rung else "-"
            print(f"#{call.ident} {call.caller.name} {rung} {call.state} "
                  f"{call.duration(self.time)}")


# ---------------------------------------------------------------- parsing

def is_name(word):
    return word != "off" and NAME_PATTERN.fullmatch(word) is not None


def require(condition):
    if not condition:
        raise DialerError("syntax")


def execute(board, words):
    """Check a command's syntax, then run it on the switchboard."""
    verb, args = words[0], words[1:]
    one_name = {"line": board.add_line, "answer": board.answer,
                "hang": board.hang, "hold": board.hold,
                "swap": board.swap, "transfer": board.transfer}
    if verb in one_name:
        require(len(args) == 1 and is_name(args[0]))
        one_name[verb](args[0])
    elif verb == "group":
        require(len(args) >= 2 and all(map(is_name, args)))
        board.add_group(*args)
    elif verb == "forward":
        require(len(args) == 3 and is_name(args[0])
                and args[1] in FORWARD_MODES
                and (args[2] == "off" or is_name(args[2])))
        board.forward(*args)
    elif verb == "call":
        require(len(args) == 2 and all(map(is_name, args)))
        board.place_call(*args)
    elif verb == "wait":
        require(len(args) == 1 and COUNT_PATTERN.fullmatch(args[0]))
        board.wait(int(args[0]))
    elif verb == "status":
        require(not args)
        board.status()
    elif verb == "calls":
        require(not args)
        board.list_calls()
    else:
        require(False)


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    board = Switchboard()
    for text in sys.stdin.read().split("\n"):
        words = [word for word in text.split(" ") if word]
        if not words:
            continue
        try:
            execute(board, words)
        except DialerError as error:
            print(f"error {error}")


if __name__ == "__main__":
    main()
