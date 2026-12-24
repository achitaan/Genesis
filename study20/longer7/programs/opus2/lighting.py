"""Simulate a theatre lighting desk with tracking cues and timed fades.

All times and cue numbers are held as whole tenths, so arithmetic is exact.
"""

import re
import sys
from dataclasses import dataclass

CHANNELS = range(1, 201)
MAX_TENTHS = 9999
DEFAULT_FADE = 30
BACK_FADE = 20


class DeskError(Exception):
    """A problem with one input line; the text is the message to print."""


# --- Values -----------------------------------------------------------------

def require(condition):
    if not condition:
        raise DeskError("bad syntax")


def is_integer(word):
    return re.fullmatch(r"[0-9]+", word) is not None


def bounded_int(digits, high):
    """The value of a run of digits, or None if it is above high."""
    digits = digits.lstrip("0") or "0"
    if len(digits) > len(str(high)) or int(digits) > high:
        return None
    return int(digits)


def is_name(word):
    return re.fullmatch(r"[a-z]{1,10}", word) is not None and word != "thru"


def parse_name(word):
    require(is_name(word))
    return word


def parse_percent(word):
    require(is_integer(word))
    value = bounded_int(word, 100)
    require(value is not None)
    return value


def parse_time(word):
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]))?", word)
    require(match)
    value = bounded_int(match[1] + (match[2] or "0"), MAX_TENTHS)
    require(value is not None)
    return value


def parse_cue_number(word):
    value = parse_time(word)
    require(value > 0)
    return value


def format_time(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def format_cue(tenths):
    return format_time(tenths).removesuffix(".0")


def round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def format_runs(levels):
    """Describe a {channel: level} mapping as runs of equal neighbours."""
    runs = []
    for channel in sorted(levels):
        level = levels[channel]
        if runs and runs[-1][1] == channel - 1 and runs[-1][2] == level:
            runs[-1][1] = channel
        else:
            runs.append([channel, channel, level])
    return [f"{first} @ {level}" if first == last
            else f"{first} thru {last} @ {level}"
            for first, last, level in runs]


# --- Selections -------------------------------------------------------------

@dataclass(frozen=True)
class ChannelTerm:
    """`C` or `C thru C`, with the numbers as written."""
    ends: tuple

    def channels(self, groups):
        values = []
        for word in self.ends:
            value = bounded_int(word, CHANNELS[-1])
            if value not in CHANNELS:
                raise DeskError(f"bad channel {word}")
            values.append(value)
        if values[0] > values[-1]:
            raise DeskError(f"bad range {self.ends[0]} thru {self.ends[1]}")
        return frozenset(range(values[0], values[-1] + 1))


@dataclass(frozen=True)
class GroupTerm:
    name: str

    def channels(self, groups):
        if self.name not in groups:
            raise DeskError(f"unknown group {self.name}")
        return groups[self.name]


def parse_selection(words):
    """Parse SEL into a list of (operator, term)."""
    terms = []
    operator = "+"
    pos = 0
    while True:
        require(pos < len(words))
        word = words[pos]
        pos += 1
        if not is_integer(word):
            terms.append((operator, GroupTerm(parse_name(word))))
        elif pos < len(words) and words[pos] == "thru":
            require(pos + 1 < len(words) and is_integer(words[pos + 1]))
            terms.append((operator, ChannelTerm((word, words[pos + 1]))))
            pos += 2
        else:
            terms.append((operator, ChannelTerm((word,))))
        if pos == len(words):
            return terms
        operator = words[pos]
        require(operator in ("+", "-"))
        pos += 1


def resolve_selection(terms, groups):
    selected = frozenset()
    for operator, term in terms:
        channels = term.channels(groups)
        selected = selected | channels if operator == "+" else selected - channels
    if not selected:
        raise DeskError("empty selection")
    return selected


# --- Desk state -------------------------------------------------------------

@dataclass(frozen=True)
class Cue:
    levels: dict
    fade: int
    delay: int
    follow: int | None


@dataclass
class Master:
    percent: int
    channels: frozenset


@dataclass(frozen=True)
class Fade:
    """A move of all playback levels, beginning at a clock time."""
    began: int
    delay: int
    duration: int
    start: dict
    target: dict

    @property
    def ends(self):
        return self.began + self.delay + self.duration

    def level(self, channel, clock):
        start, target = self.start[channel], self.target[channel]
        if clock >= self.ends:
            return target
        moved = clock - self.began - self.delay
        if moved <= 0:
            return start
        return round_half_up(
            start * self.duration + (target - start) * moved, self.duration)


class Desk:
    def __init__(self):
        dark = dict.fromkeys(CHANNELS, 0)
        self.clock = 0
        self.playback = Fade(0, 0, 0, dark, dark)
        self.programmer = {}
        self.groups = {}
        self.masters = {}
        self.cues = {}
        self.current = None
        self.follow_due = None
        self.log = []       # lines printed since last collected

    # Levels

    def live_level(self, channel):
        if channel in self.programmer:
            return self.programmer[channel]
        return self.playback.level(channel, self.clock)

    def output(self, channel):
        numerator, denominator = self.live_level(channel), 1
        for master in self.masters.values():
            if channel in master.channels:
                numerator *= master.percent
                denominator *= 100
        return round_half_up(numerator, denominator)

    # Playback

    def next_cue(self):
        return min((number for number in self.cues
                    if self.current is None or number > self.current),
                   default=None)

    def previous_cue(self):
        if self.current is None:
            return None
        return max((number for number in self.cues if number < self.current),
                   default=None)

    def tracked_levels(self, number):
        levels = dict.fromkeys(CHANNELS, 0)
        for earlier in sorted(self.cues):
            if earlier <= number:
                levels.update(self.cues[earlier].levels)
        return levels

    def start_cue(self, number, fade, delay, follow):
        start = {channel: self.playback.level(channel, self.clock)
                 for channel in CHANNELS}
        self.playback = Fade(self.clock, delay, fade, start,
                             self.tracked_levels(number))
        self.current = number
        self.follow_due = None if follow is None else self.playback.ends + follow
        self.log.append(f"{format_time(self.clock)} cue {format_cue(number)}")

    def start_as_recorded(self, number):
        cue = self.cues[number]
        self.start_cue(number, cue.fade, cue.delay, cue.follow)

    def advance_to(self, clock):
        """Move the clock on, starting followed cues at their exact times."""
        while self.follow_due is not None and self.follow_due <= clock:
            self.clock = self.follow_due
            self.follow_due = None
            number = self.next_cue()
            if number is not None:
                self.start_as_recorded(number)
        self.clock = clock


# --- Commands ---------------------------------------------------------------

def do_group(desk, words):
    require(words)
    name = parse_name(words[0])
    terms = parse_selection(words[1:])
    desk.groups[name] = resolve_selection(terms, desk.groups)


def do_master(desk, words):
    require(len(words) > 2)
    name = parse_name(words[0])
    percent = parse_percent(words[1])
    terms = parse_selection(words[2:])
    desk.masters[name] = Master(percent, resolve_selection(terms, desk.groups))


def do_level(desk, words):
    require(len(words) == 2)
    name = parse_name(words[0])
    percent = parse_percent(words[1])
    if name not in desk.masters:
        raise DeskError(f"unknown master {name}")
    desk.masters[name].percent = percent


def do_set(desk, words):
    require(words)
    sign = words[0][0] if words[0][0] in "+-" else ""
    amount = parse_percent(words[0][len(sign):])
    terms = parse_selection(words[1:])
    for channel in resolve_selection(terms, desk.groups):
        level = amount
        if sign:
            change = amount if sign == "+" else -amount
            level = min(100, max(0, desk.live_level(channel) + change))
        desk.programmer[channel] = level


def do_clear(desk, words):
    require(not words)
    desk.programmer = {}


def do_record(desk, words):
    require(len(words) % 2 == 1)
    number = parse_cue_number(words[0])
    options = {}
    for option, time in zip(words[1::2], words[2::2]):
        require(option in ("fade", "delay", "follow") and option not in options)
        options[option] = parse_time(time)
    if not desk.programmer:
        raise DeskError("nothing to record")
    desk.cues[number] = Cue(desk.programmer, options.get("fade", DEFAULT_FADE),
                            options.get("delay", 0), options.get("follow"))
    desk.programmer = {}


def parse_known_cue(desk, words):
    require(len(words) == 1)
    number = parse_cue_number(words[0])
    if number not in desk.cues:
        raise DeskError(f"unknown cue {format_cue(number)}")
    return number


def do_delete(desk, words):
    del desk.cues[parse_known_cue(desk, words)]


def do_go(desk, words):
    require(not words)
    number = desk.next_cue()
    if number is None:
        raise DeskError("no next cue")
    desk.start_as_recorded(number)


def do_back(desk, words):
    require(not words)
    number = desk.previous_cue()
    if number is None:
        raise DeskError("no previous cue")
    desk.start_cue(number, BACK_FADE, 0, None)


def do_goto(desk, words):
    desk.start_as_recorded(parse_known_cue(desk, words))


def do_wait(desk, words):
    require(len(words) == 1)
    desk.advance_to(desk.clock + parse_time(words[0]))


def do_show(desk, words):
    require(not words)
    current = "none" if desk.current is None else format_cue(desk.current)
    desk.log.append(f"{format_time(desk.clock)} cue {current}")
    outputs = {channel: desk.output(channel) for channel in CHANNELS}
    runs = format_runs({c: level for c, level in outputs.items() if level > 0})
    desk.log.extend(f"  {run}" for run in runs or ["dark"])


def do_cues(desk, words):
    require(not words)
    if not desk.cues:
        desk.log.append("no cues")
    for number, cue in sorted(desk.cues.items(), key=lambda pair: pair[0]):
        follow = "-" if cue.follow is None else format_time(cue.follow)
        desk.log.append(
            f"cue {format_cue(number)} fade {format_time(cue.fade)}"
            f" delay {format_time(cue.delay)} follow {follow}:"
            f" {', '.join(format_runs(cue.levels))}")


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


def execute(desk, words):
    if words[0] not in COMMANDS:
        raise DeskError("unknown command")
    COMMANDS[words[0]](desk, words[1:])
    desk.advance_to(desk.clock)     # a follow may be due immediately


def run(text):
    desk = Desk()
    for number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            execute(desk, words)
        except DeskError as error:
            desk.log.append(f"line {number}: {error}")
        yield from desk.log
        desk.log.clear()


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
