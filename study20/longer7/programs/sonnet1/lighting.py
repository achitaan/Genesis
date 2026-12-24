"""Theatre lighting desk with tracking cues and timed fades.

All times are held as integers in tenths of a second, so that arithmetic is
exact.  Command handlers validate syntax first (DeskError "bad syntax"), then
perform their own checks, and only then change the desk.
"""
import re
import sys

MAX_CHANNEL = 200
MAX_TIME = 9999          # tenths of a second
DEFAULT_FADE = 30
BACK_FADE = 20


class DeskError(Exception):
    """A failing line; the text is the message to print."""


def bad_syntax():
    return DeskError("bad syntax")


def require(condition):
    if not condition:
        raise bad_syntax()


# ------------------------------------------------------------------ values

def is_integer(word):
    return re.fullmatch(r"[0-9]+", word) is not None


def bounded(digits, limit):
    """Value of a digit string; anything longer than `limit` is limit + 1."""
    digits = digits.lstrip("0") or "0"
    return int(digits) if len(digits) <= len(str(limit)) else limit + 1


def parse_percent(word):
    require(is_integer(word))
    value = bounded(word, 100)
    require(value <= 100)
    return value


def parse_time(word, minimum=0):
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9]))?", word)
    require(match)
    tenths = bounded(match[1], 999) * 10 + int(match[2] or 0)
    require(minimum <= tenths <= MAX_TIME)
    return tenths


def parse_cue(word):
    return parse_time(word, minimum=1)


def parse_name(word):
    require(re.fullmatch(r"[a-z]{1,10}", word) and word != "thru")
    return word


def format_time(tenths):
    return f"{tenths // 10}.{tenths % 10}"


def format_cue(tenths):
    text = format_time(tenths)
    return text[:-2] if text.endswith(".0") else text


def round_half_up(numerator, denominator):
    return (2 * numerator + denominator) // (2 * denominator)


def format_runs(levels):
    """Describe {channel: level} as a list of 'A thru B @ L' strings."""
    runs = []
    for channel in sorted(levels):
        level = levels[channel]
        if runs and runs[-1][1] == channel - 1 and runs[-1][2] == level:
            runs[-1][1] = channel
        else:
            runs.append([channel, channel, level])
    return [f"{a} @ {lv}" if a == b else f"{a} thru {b} @ {lv}"
            for a, b, lv in runs]


# --------------------------------------------------------------- selections

def parse_selection(words):
    """Check the form of a SEL and return [(operator, term), ...].

    A term is ("range", first, last) with the words as written, or
    ("group", name).
    """
    terms = []
    operator = "+"
    index = 0
    while True:
        require(index < len(words))
        word = words[index]
        if is_integer(word):
            if words[index + 1:index + 2] == ["thru"]:
                require(index + 2 < len(words)
                        and is_integer(words[index + 2]))
                terms.append((operator, ("range", word, words[index + 2])))
                index += 3
            else:
                terms.append((operator, ("range", word, word)))
                index += 1
        else:
            terms.append((operator, ("group", parse_name(word))))
            index += 1
        if index == len(words):
            return terms
        operator = words[index]
        require(operator in ("+", "-"))
        index += 1


def resolve_selection(terms, groups):
    """Apply the terms left to right and return the set of channels."""
    selected = set()
    for operator, term in terms:
        if term[0] == "group":
            if term[1] not in groups:
                raise DeskError(f"unknown group {term[1]}")
            channels = groups[term[1]]
        else:
            ends = []
            for word in term[1:]:
                value = bounded(word, MAX_CHANNEL)
                if not 1 <= value <= MAX_CHANNEL:
                    raise DeskError(f"bad channel {word}")
                ends.append(value)
            if ends[0] > ends[1]:
                raise DeskError(f"bad range {term[1]} thru {term[2]}")
            channels = range(ends[0], ends[1] + 1)
        if operator == "+":
            selected.update(channels)
        else:
            selected.difference_update(channels)
    if not selected:
        raise DeskError("empty selection")
    return frozenset(selected)


# -------------------------------------------------------------------- cues

class Cue:
    def __init__(self, levels, fade, delay, follow):
        self.levels = levels
        self.fade = fade
        self.delay = delay
        self.follow = follow


class Fade:
    """Movement of all playback levels from fixed starts to fixed targets."""

    def __init__(self, began, starts, targets, delay, duration):
        self.began = began
        self.starts = starts
        self.targets = targets
        self.delay = delay
        self.duration = duration

    def level(self, channel, now):
        start = self.starts.get(channel, 0)
        target = self.targets.get(channel, 0)
        elapsed = now - self.began - self.delay
        if elapsed < 0:
            return start
        if elapsed >= self.duration:
            return target
        numerator = start * self.duration + (target - start) * elapsed
        return round_half_up(numerator, self.duration)


# -------------------------------------------------------------------- desk

class Desk:
    def __init__(self):
        self.clock = 0
        self.fade = Fade(0, {}, {}, 0, 0)
        self.follow_at = None
        self.programmer = {}
        self.groups = {}
        self.masters = {}          # name -> [percent, channels]
        self.cues = {}             # number in tenths -> Cue
        self.current = None
        self.commands = {
            "group": self.cmd_group, "master": self.cmd_master,
            "level": self.cmd_level, "set": self.cmd_set,
            "clear": self.cmd_clear, "record": self.cmd_record,
            "delete": self.cmd_delete, "go": self.cmd_go,
            "back": self.cmd_back, "goto": self.cmd_goto,
            "wait": self.cmd_wait, "show": self.cmd_show,
            "cues": self.cmd_cues,
        }

    def execute(self, words):
        handler = self.commands.get(words[0])
        if handler is None:
            raise DeskError("unknown command")
        handler(words[1:])
        # A follow with no time left happens before the next command.
        self.run_follows(self.clock)

    # -- levels

    def playback(self, channel):
        return self.fade.level(channel, self.clock)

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
        return round_half_up(numerator, denominator)

    # -- cue playback

    def next_cue(self):
        return min((n for n in self.cues
                    if self.current is None or n > self.current), default=None)

    def tracked_levels(self, number):
        levels = {}
        for cue_number in sorted(self.cues):
            if cue_number > number:
                break
            levels.update(self.cues[cue_number].levels)
        return levels

    def start_cue(self, number, fade, delay, follow):
        print(f"{format_time(self.clock)} cue {format_cue(number)}")
        starts = {c: self.playback(c) for c in range(1, MAX_CHANNEL + 1)}
        self.fade = Fade(self.clock, starts, self.tracked_levels(number),
                         delay, fade)
        self.current = number
        self.follow_at = (None if follow is None
                          else self.clock + delay + fade + follow)

    def start_stored_cue(self, number):
        cue = self.cues[number]
        self.start_cue(number, cue.fade, cue.delay, cue.follow)

    def run_follows(self, until):
        while self.follow_at is not None and self.follow_at <= until:
            self.clock = self.follow_at
            self.follow_at = None
            number = self.next_cue()
            if number is not None:
                self.start_stored_cue(number)

    # -- commands

    def cmd_group(self, args):
        require(len(args) >= 2)
        name = parse_name(args[0])
        terms = parse_selection(args[1:])
        self.groups[name] = resolve_selection(terms, self.groups)

    def cmd_master(self, args):
        require(len(args) >= 3)
        name = parse_name(args[0])
        percent = parse_percent(args[1])
        terms = parse_selection(args[2:])
        self.masters[name] = [percent, resolve_selection(terms, self.groups)]

    def cmd_level(self, args):
        require(len(args) == 2)
        name = parse_name(args[0])
        percent = parse_percent(args[1])
        if name not in self.masters:
            raise DeskError(f"unknown master {name}")
        self.masters[name][0] = percent

    def cmd_set(self, args):
        require(len(args) >= 2)
        sign = args[0][0] if args[0][0] in "+-" else ""
        amount = parse_percent(args[0][len(sign):])
        channels = resolve_selection(parse_selection(args[1:]), self.groups)
        for channel in channels:
            if sign:
                delta = amount if sign == "+" else -amount
                level = min(100, max(0, self.live(channel) + delta))
            else:
                level = amount
            self.programmer[channel] = level

    def cmd_clear(self, args):
        require(not args)
        self.programmer = {}

    def cmd_record(self, args):
        require(len(args) % 2 == 1)
        number = parse_cue(args[0])
        options = {}
        for key, value in zip(args[1::2], args[2::2]):
            require(key in ("fade", "delay", "follow") and key not in options)
            options[key] = parse_time(value)
        if not self.programmer:
            raise DeskError("nothing to record")
        self.cues[number] = Cue(self.programmer,
                                options.get("fade", DEFAULT_FADE),
                                options.get("delay", 0),
                                options.get("follow"))
        self.programmer = {}

    def existing_cue(self, args):
        require(len(args) == 1)
        number = parse_cue(args[0])
        if number not in self.cues:
            raise DeskError(f"unknown cue {format_cue(number)}")
        return number

    def cmd_delete(self, args):
        del self.cues[self.existing_cue(args)]

    def cmd_go(self, args):
        require(not args)
        number = self.next_cue()
        if number is None:
            raise DeskError("no next cue")
        self.start_stored_cue(number)

    def cmd_back(self, args):
        require(not args)
        number = None
        if self.current is not None:
            number = max((n for n in self.cues if n < self.current),
                         default=None)
        if number is None:
            raise DeskError("no previous cue")
        self.start_cue(number, BACK_FADE, 0, None)

    def cmd_goto(self, args):
        self.start_stored_cue(self.existing_cue(args))

    def cmd_wait(self, args):
        require(len(args) == 1)
        end = self.clock + parse_time(args[0])
        self.run_follows(end)
        self.clock = end

    def cmd_show(self, args):
        require(not args)
        cue = "none" if self.current is None else format_cue(self.current)
        print(f"{format_time(self.clock)} cue {cue}")
        outputs = {c: self.output(c) for c in range(1, MAX_CHANNEL + 1)}
        runs = format_runs({c: v for c, v in outputs.items() if v > 0})
        for run in runs or ["dark"]:
            print(f"  {run}")

    def cmd_cues(self, args):
        require(not args)
        if not self.cues:
            print("no cues")
        for number in sorted(self.cues):
            cue = self.cues[number]
            follow = "-" if cue.follow is None else format_time(cue.follow)
            print(f"cue {format_cue(number)} fade {format_time(cue.fade)} "
                  f"delay {format_time(cue.delay)} follow {follow}: "
                  f"{', '.join(format_runs(cue.levels))}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    desk = Desk()
    for number, raw in enumerate(text.split("\n"), 1):
        words = [w for w in raw.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            desk.execute(words)
        except DeskError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
