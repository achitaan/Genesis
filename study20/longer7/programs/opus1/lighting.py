"""Simulate a theatre lighting desk with tracking cues and timed fades.

All times and cue numbers are held as integers counting tenths.
"""

import re
import sys
from dataclasses import dataclass

CHANNELS = range(1, 201)
MAX_TENTHS = 9999
DEFAULT_FADE = 30
BACK_FADE = 20

DIGITS_RE = re.compile(r"[0-9]+")
TENTHS_RE = re.compile(r"([0-9]+)(?:\.([0-9]))?")
NAME_RE = re.compile(r"[a-z]{1,10}")
LEVEL_RE = re.compile(r"([+-]?)([0-9]+)")


class DeskError(Exception):
    """A failure to be reported against the current line."""


def bad_syntax():
    return DeskError("bad syntax")


# --- Reading and writing values ---------------------------------------------


def to_int(digits):
    """Convert digits, capping absurdly long numbers, which are out of range."""
    digits = digits.lstrip("0") or "0"
    return int(digits) if len(digits) <= 9 else 10**9


def parse_percent(word):
    if not DIGITS_RE.fullmatch(word) or to_int(word) > 100:
        raise bad_syntax()
    return to_int(word)


def parse_time(word):
    match = TENTHS_RE.fullmatch(word)
    if not match:
        raise bad_syntax()
    tenths = to_int(match[1]) * 10 + int(match[2] or 0)
    if tenths > MAX_TENTHS:
        raise bad_syntax()
    return tenths


def parse_cue_number(word):
    number = parse_time(word)
    if number == 0:
        raise bad_syntax()
    return number


def is_name(word):
    return NAME_RE.fullmatch(word) is not None and word != "thru"


def parse_name(word):
    if not is_name(word):
        raise bad_syntax()
    return word


def format_time(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def format_cue_number(tenths):
    return format_time(tenths).removesuffix(".0")


def round_ratio(numerator, denominator):
    """Round a non-negative fraction to the nearest integer, halves up."""
    return (2 * numerator + denominator) // (2 * denominator)


def format_runs(levels):
    """Describe {channel: level} as maximal runs of equal consecutive levels."""
    runs = []  # [first, last, level]
    for channel in sorted(levels):
        level = levels[channel]
        if runs and runs[-1][1] == channel - 1 and runs[-1][2] == level:
            runs[-1][1] = channel
        else:
            runs.append([channel, channel, level])
    return [
        f"{first} @ {level}" if first == last else f"{first} thru {last} @ {level}"
        for first, last, level in runs
    ]


# --- Channel selections -----------------------------------------------------


@dataclass(frozen=True)
class RangeTerm:
    first: str  # as written
    last: str

    def channels(self, groups):
        for word in (self.first, self.last):
            if to_int(word) not in CHANNELS:
                raise DeskError(f"bad channel {word}")
        first, last = to_int(self.first), to_int(self.last)
        if first > last:
            raise DeskError(f"bad range {self.first} thru {self.last}")
        return frozenset(range(first, last + 1))


@dataclass(frozen=True)
class GroupTerm:
    name: str

    def channels(self, groups):
        if self.name not in groups:
            raise DeskError(f"unknown group {self.name}")
        return groups[self.name]


class Selection:
    """A syntactically valid SEL, resolved against the groups when needed."""

    def __init__(self, words):
        self.steps = []  # (operator, term)
        operator = "+"
        position = 0
        while True:
            term, position = self._parse_term(words, position)
            self.steps.append((operator, term))
            if position == len(words):
                return
            operator = words[position]
            if operator not in ("+", "-"):
                raise bad_syntax()
            position += 1

    @staticmethod
    def _parse_term(words, position):
        """Return the term at position and the position after it."""
        if position >= len(words):
            raise bad_syntax()
        word = words[position]
        if is_name(word):
            return GroupTerm(word), position + 1
        if not DIGITS_RE.fullmatch(word):
            raise bad_syntax()
        if words[position + 1 : position + 2] != ["thru"]:
            return RangeTerm(word, word), position + 1
        last = words[position + 2 : position + 3]
        if not last or not DIGITS_RE.fullmatch(last[0]):
            raise bad_syntax()
        return RangeTerm(word, last[0]), position + 3

    def resolve(self, groups):
        selected = set()
        for operator, term in self.steps:
            if operator == "+":
                selected |= term.channels(groups)
            else:
                selected -= term.channels(groups)
        if not selected:
            raise DeskError("empty selection")
        return frozenset(selected)


# --- Cues and playback ------------------------------------------------------


@dataclass(frozen=True)
class Timing:
    fade: int = DEFAULT_FADE
    delay: int = 0
    follow: int | None = None

    @classmethod
    def parse(cls, words):
        options = {}
        if len(words) % 2:
            raise bad_syntax()
        for option, value in zip(words[::2], words[1::2]):
            if option not in ("fade", "delay", "follow") or option in options:
                raise bad_syntax()
            options[option] = parse_time(value)
        return cls(**options)


BACK_TIMING = Timing(fade=BACK_FADE)


@dataclass(frozen=True)
class Cue:
    levels: dict
    timing: Timing


@dataclass(frozen=True)
class Fade:
    """A move of every channel from start to target levels."""

    begins: int
    duration: int
    start: dict
    target: dict

    def level(self, channel, clock):
        elapsed = clock - self.begins
        start, target = self.start[channel], self.target[channel]
        if elapsed >= self.duration:
            return target
        if elapsed <= 0:
            return start
        remaining = self.duration - elapsed
        return round_ratio(start * remaining + target * elapsed, self.duration)


@dataclass
class Master:
    percent: int
    channels: frozenset


class Desk:
    """The desk's state; actions append their messages to output."""

    def __init__(self):
        self.output = []
        self.clock = 0
        dark = dict.fromkeys(CHANNELS, 0)
        self.fade = Fade(0, 0, dark, dark)
        self.programmer = {}
        self.groups = {}
        self.masters = {}
        self.cues = {}
        self.current = None
        self.follow_due = None

    def live_level(self, channel):
        if channel in self.programmer:
            return self.programmer[channel]
        return self.fade.level(channel, self.clock)

    def outputs(self):
        """Return {channel: output} for the channels that are not dark."""
        numerators = {channel: self.live_level(channel) for channel in CHANNELS}
        denominators = dict.fromkeys(CHANNELS, 1)
        for master in self.masters.values():
            for channel in master.channels:
                numerators[channel] *= master.percent
                denominators[channel] *= 100
        rounded = {c: round_ratio(numerators[c], denominators[c]) for c in CHANNELS}
        return {channel: level for channel, level in rounded.items() if level > 0}

    def find_cue(self, number):
        if number not in self.cues:
            raise DeskError(f"unknown cue {format_cue_number(number)}")
        return self.cues[number]

    def next_cue(self):
        current = self.current or 0
        return min((number for number in self.cues if number > current), default=None)

    def previous_cue(self):
        current = self.current or 0
        return max((number for number in self.cues if number < current), default=None)

    def tracked_levels(self, number):
        levels = dict.fromkeys(CHANNELS, 0)
        for other in sorted(self.cues):
            if other <= number:
                levels.update(self.cues[other].levels)
        return levels

    def start_cue(self, number, timing):
        self.output.append(f"{format_time(self.clock)} cue {format_cue_number(number)}")
        start = {channel: self.fade.level(channel, self.clock) for channel in CHANNELS}
        begins = self.clock + timing.delay
        self.fade = Fade(begins, timing.fade, start, self.tracked_levels(number))
        self.current = number
        self.follow_due = None
        if timing.follow is not None:
            self.follow_due = begins + timing.fade + timing.follow

    def advance_to(self, time):
        """Move the clock to time, starting every follow due on the way."""
        while self.follow_due is not None and self.follow_due <= time:
            self.clock = self.follow_due
            self.follow_due = None
            number = self.next_cue()
            if number is not None:
                self.start_cue(number, self.cues[number].timing)
        self.clock = time

    def record(self, number, timing):
        if not self.programmer:
            raise DeskError("nothing to record")
        self.cues[number] = Cue(self.programmer, timing)
        self.programmer = {}


# --- Commands ---------------------------------------------------------------
# Each takes the desk and the words after the command.


def expect_count(words, count):
    if len(words) != count:
        raise bad_syntax()


def do_group(desk, words):
    if not words:
        raise bad_syntax()
    name = parse_name(words[0])
    desk.groups[name] = Selection(words[1:]).resolve(desk.groups)


def do_master(desk, words):
    if len(words) < 2:
        raise bad_syntax()
    name = parse_name(words[0])
    percent = parse_percent(words[1])
    desk.masters[name] = Master(percent, Selection(words[2:]).resolve(desk.groups))


def do_level(desk, words):
    expect_count(words, 2)
    name = parse_name(words[0])
    percent = parse_percent(words[1])
    if name not in desk.masters:
        raise DeskError(f"unknown master {name}")
    desk.masters[name].percent = percent


def do_set(desk, words):
    match = LEVEL_RE.fullmatch(words[0]) if words else None
    if not match:
        raise bad_syntax()
    sign, amount = match[1], parse_percent(match[2])
    channels = Selection(words[1:]).resolve(desk.groups)
    for channel in channels:
        if sign == "+":
            level = min(100, desk.live_level(channel) + amount)
        elif sign == "-":
            level = max(0, desk.live_level(channel) - amount)
        else:
            level = amount
        desk.programmer[channel] = level


def do_clear(desk, words):
    expect_count(words, 0)
    desk.programmer = {}


def do_record(desk, words):
    if not words:
        raise bad_syntax()
    number = parse_cue_number(words[0])
    desk.record(number, Timing.parse(words[1:]))


def do_delete(desk, words):
    expect_count(words, 1)
    number = parse_cue_number(words[0])
    desk.find_cue(number)
    del desk.cues[number]


def do_go(desk, words):
    expect_count(words, 0)
    number = desk.next_cue()
    if number is None:
        raise DeskError("no next cue")
    desk.start_cue(number, desk.cues[number].timing)


def do_back(desk, words):
    expect_count(words, 0)
    number = desk.previous_cue()
    if number is None:
        raise DeskError("no previous cue")
    desk.start_cue(number, BACK_TIMING)


def do_goto(desk, words):
    expect_count(words, 1)
    number = parse_cue_number(words[0])
    desk.start_cue(number, desk.find_cue(number).timing)


def do_wait(desk, words):
    expect_count(words, 1)
    desk.advance_to(desk.clock + parse_time(words[0]))


def do_show(desk, words):
    expect_count(words, 0)
    current = "none" if desk.current is None else format_cue_number(desk.current)
    desk.output.append(f"{format_time(desk.clock)} cue {current}")
    runs = format_runs(desk.outputs()) or ["dark"]
    desk.output.extend(f"  {run}" for run in runs)


def do_cues(desk, words):
    expect_count(words, 0)
    if not desk.cues:
        desk.output.append("no cues")
    for number, cue in sorted(desk.cues.items()):
        timing = cue.timing
        follow = "-" if timing.follow is None else format_time(timing.follow)
        desk.output.append(
            f"cue {format_cue_number(number)} fade {format_time(timing.fade)}"
            f" delay {format_time(timing.delay)} follow {follow}:"
            f" {', '.join(format_runs(cue.levels))}"
        )


COMMANDS = {
    "group": do_group,
    "master": do_master,
    "level": do_level,
    "set": do_set,
    "clear": do_clear,
    "record": do_record,
    "delete": do_delete,
    "go": do_go,
    "back": do_back,
    "goto": do_goto,
    "wait": do_wait,
    "show": do_show,
    "cues": do_cues,
}


def run(text):
    """Return the output lines for a whole input."""
    desk = Desk()
    for number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in COMMANDS:
                raise DeskError("unknown command")
            COMMANDS[words[0]](desk, words[1:])
            desk.advance_to(desk.clock)  # a follow may be due immediately
        except DeskError as error:
            desk.output.append(f"line {number}: {error}")
    return desk.output


def main():
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
