#!/usr/bin/env python3
"""A theatre lighting desk with tracking cues and timed fades.

All times are held as whole tenths of a second, so arithmetic is exact.
"""
import re
import sys
from dataclasses import dataclass

CHANNELS = range(1, 201)
NAME = re.compile(r"[a-z]{1,10}")
DIGITS = re.compile(r"[0-9]+")
DECIMAL = re.compile(r"([0-9]+)(?:\.([0-9]))?")


class DeskError(Exception):
    """A failure that is reported for the current input line."""


def bad_syntax():
    return DeskError("bad syntax")


# ---------------------------------------------------------------- values

def capped_int(digits):
    """int() of a digit string, capped so that huge inputs stay cheap."""
    digits = digits.lstrip("0") or "0"
    return int(digits) if len(digits) <= 9 else 10 ** 9


def parse_pct(word):
    if not DIGITS.fullmatch(word) or capped_int(word) > 100:
        raise bad_syntax()
    return capped_int(word)


def parse_tenths(word, lowest=0):
    match = DECIMAL.fullmatch(word)
    if not match:
        raise bad_syntax()
    value = capped_int(match.group(1)) * 10 + int(match.group(2) or 0)
    if not lowest <= value <= 9999:
        raise bad_syntax()
    return value


def parse_cue(word):
    return parse_tenths(word, lowest=1)


def parse_name(word):
    if word == "thru" or not NAME.fullmatch(word):
        raise bad_syntax()
    return word


def format_time(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def format_cue(tenths):
    return format_time(tenths).removesuffix(".0")


def format_runs(levels):
    """Turn {channel: level} into run descriptions, in channel order."""
    runs = []
    for channel in sorted(levels):
        level = levels[channel]
        if runs and runs[-1][1] == channel - 1 and runs[-1][2] == level:
            runs[-1][1] = channel
        else:
            runs.append([channel, channel, level])
    return [f"{a} @ {level}" if a == b else f"{a} thru {b} @ {level}"
            for a, b, level in runs]


# ---------------------------------------------------------------- selections

@dataclass
class Term:
    adding: bool
    words: list  # one channel number, two range ends, or one group name


def parse_selection(words):
    """Check the form of SEL and split it into terms (no value checks)."""
    terms, index, adding = [], 0, True
    while True:
        if index >= len(words):
            raise bad_syntax()
        word = words[index]
        if DIGITS.fullmatch(word):
            if words[index + 1:index + 2] == ["thru"]:
                last = words[index + 2:index + 3]
                if not last or not DIGITS.fullmatch(last[0]):
                    raise bad_syntax()
                terms.append(Term(adding, [word, last[0]]))
                index += 3
            else:
                terms.append(Term(adding, [word]))
                index += 1
        else:
            terms.append(Term(adding, [parse_name(word)]))
            index += 1
        if index == len(words):
            return terms
        if words[index] not in ("+", "-"):
            raise bad_syntax()
        adding = words[index] == "+"
        index += 1


# ---------------------------------------------------------------- desk

@dataclass
class Cue:
    levels: dict
    fade: int
    delay: int
    follow: int | None


@dataclass
class Fade:
    """Playback movement started by a cue."""
    begin: int
    delay: int
    length: int
    start: dict
    target: dict

    def level(self, channel, now):
        start, target = self.start[channel], self.target[channel]
        elapsed = now - self.begin - self.delay
        if elapsed >= self.length:
            return target
        if elapsed <= 0:
            return start
        scaled = start * self.length + (target - start) * elapsed
        return (2 * scaled + self.length) // (2 * self.length)


class Desk:
    def __init__(self):
        self.clock = 0
        self.fade = None
        self.follow_at = None
        self.programmer = {}
        self.groups = {}
        self.masters = {}  # name -> [percentage, channels]
        self.cues = {}
        self.current = None

    def playback(self, channel):
        return self.fade.level(channel, self.clock) if self.fade else 0

    def live(self, channel):
        if channel in self.programmer:
            return self.programmer[channel]
        return self.playback(channel)

    def output(self, channel):
        numerator, denominator = self.live(channel), 1
        for percent, channels in self.masters.values():
            if channel in channels:
                numerator *= percent
                denominator *= 100
        return (2 * numerator + denominator) // (2 * denominator)

    def select(self, terms):
        selected = set()
        for term in terms:
            channels = self.term_channels(term.words)
            if term.adding:
                selected |= channels
            else:
                selected -= channels
        if not selected:
            raise DeskError("empty selection")
        return selected

    def term_channels(self, words):
        if not DIGITS.fullmatch(words[0]):
            if words[0] not in self.groups:
                raise DeskError(f"unknown group {words[0]}")
            return self.groups[words[0]]
        for word in words:
            if capped_int(word) not in CHANNELS:
                raise DeskError(f"bad channel {word}")
        first, last = capped_int(words[0]), capped_int(words[-1])
        if first > last:
            raise DeskError(f"bad range {words[0]} thru {words[-1]}")
        return set(range(first, last + 1))

    def target_levels(self, number):
        target = dict.fromkeys(CHANNELS, 0)
        for cue_number in sorted(self.cues):
            if cue_number <= number:
                target.update(self.cues[cue_number].levels)
        return target

    def start_cue(self, number, fade, delay, follow):
        print(f"{format_time(self.clock)} cue {format_cue(number)}")
        start = {channel: self.playback(channel) for channel in CHANNELS}
        self.fade = Fade(self.clock, delay, fade, start,
                         self.target_levels(number))
        self.current = number
        self.follow_at = (None if follow is None
                          else self.clock + delay + fade + follow)

    def start_stored(self, number):
        cue = self.cues[number]
        self.start_cue(number, cue.fade, cue.delay, cue.follow)

    def next_cue(self):
        later = [n for n in self.cues
                 if self.current is None or n > self.current]
        return min(later, default=None)

    def advance(self, until):
        """Move the clock to `until`, running follows that fall due."""
        while self.follow_at is not None and self.follow_at <= until:
            self.clock = self.follow_at
            self.follow_at = None
            number = self.next_cue()
            if number is not None:
                self.start_stored(number)
        self.clock = until


# ---------------------------------------------------------------- commands
# Each takes the desk and the argument words.

def no_arguments(args):
    if args:
        raise bad_syntax()


def one_argument(args, parse):
    if len(args) != 1:
        raise bad_syntax()
    return parse(args[0])


def cmd_group(desk, args):
    if len(args) < 2:
        raise bad_syntax()
    name = parse_name(args[0])
    terms = parse_selection(args[1:])
    desk.groups[name] = desk.select(terms)


def cmd_master(desk, args):
    if len(args) < 3:
        raise bad_syntax()
    name, percent = parse_name(args[0]), parse_pct(args[1])
    terms = parse_selection(args[2:])
    desk.masters[name] = [percent, desk.select(terms)]


def cmd_level(desk, args):
    if len(args) != 2:
        raise bad_syntax()
    name, percent = parse_name(args[0]), parse_pct(args[1])
    if name not in desk.masters:
        raise DeskError(f"unknown master {name}")
    desk.masters[name][0] = percent


def cmd_set(desk, args):
    if len(args) < 2:
        raise bad_syntax()
    sign = args[0][0] if args[0][0] in "+-" else ""
    amount = parse_pct(args[0][len(sign):])
    channels = desk.select(parse_selection(args[1:]))
    for channel in channels:
        if sign:
            change = amount if sign == "+" else -amount
            value = min(100, max(0, desk.live(channel) + change))
        else:
            value = amount
        desk.programmer[channel] = value


def cmd_clear(desk, args):
    no_arguments(args)
    desk.programmer.clear()


def cmd_record(desk, args):
    if len(args) % 2 != 1:
        raise bad_syntax()
    number = parse_cue(args[0])
    options = {}
    for key, value in zip(args[1::2], args[2::2]):
        if key not in ("fade", "delay", "follow") or key in options:
            raise bad_syntax()
        options[key] = parse_tenths(value)
    if not desk.programmer:
        raise DeskError("nothing to record")
    desk.cues[number] = Cue(dict(desk.programmer), options.get("fade", 30),
                            options.get("delay", 0), options.get("follow"))
    desk.programmer.clear()


def require_cue(desk, number):
    if number not in desk.cues:
        raise DeskError(f"unknown cue {format_cue(number)}")


def cmd_delete(desk, args):
    number = one_argument(args, parse_cue)
    require_cue(desk, number)
    del desk.cues[number]


def cmd_go(desk, args):
    no_arguments(args)
    number = desk.next_cue()
    if number is None:
        raise DeskError("no next cue")
    desk.start_stored(number)


def cmd_back(desk, args):
    no_arguments(args)
    earlier = [n for n in desk.cues
               if desk.current is not None and n < desk.current]
    if not earlier:
        raise DeskError("no previous cue")
    desk.start_cue(max(earlier), fade=20, delay=0, follow=None)


def cmd_goto(desk, args):
    number = one_argument(args, parse_cue)
    require_cue(desk, number)
    desk.start_stored(number)


def cmd_wait(desk, args):
    desk.advance(desk.clock + one_argument(args, parse_tenths))


def cmd_show(desk, args):
    no_arguments(args)
    current = "none" if desk.current is None else format_cue(desk.current)
    print(f"{format_time(desk.clock)} cue {current}")
    levels = {c: level for c in CHANNELS if (level := desk.output(c)) > 0}
    for run in format_runs(levels) or ["dark"]:
        print(f"  {run}")


def cmd_cues(desk, args):
    no_arguments(args)
    if not desk.cues:
        print("no cues")
    for number, cue in sorted(desk.cues.items()):
        follow = "-" if cue.follow is None else format_time(cue.follow)
        print(f"cue {format_cue(number)} fade {format_time(cue.fade)} "
              f"delay {format_time(cue.delay)} follow {follow}: "
              f"{', '.join(format_runs(cue.levels))}")


COMMANDS = {
    "group": cmd_group, "master": cmd_master, "level": cmd_level,
    "set": cmd_set, "clear": cmd_clear, "record": cmd_record,
    "delete": cmd_delete, "go": cmd_go, "back": cmd_back, "goto": cmd_goto,
    "wait": cmd_wait, "show": cmd_show, "cues": cmd_cues,
}


def main():
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    desk = Desk()
    for number, line in enumerate(text.split("\n"), 1):
        words = [w for w in line.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in COMMANDS:
                raise DeskError("unknown command")
            COMMANDS[words[0]](desk, words[1:])
            desk.advance(desk.clock)  # follows that are due at once
        except DeskError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
