"""Check, repair and retime SubRip (SRT) subtitles.

Input is a block of directives, a line containing only '---', then SRT cues.

Directives:
    shift MS [FROM_CUE]     move cues (optionally from a cue number on)
    stretch OLD_FPS NEW_FPS rescale timestamps for a frame rate change
    maxcps N                reading speed limit, characters per second
    maxline N               longest allowed line, in characters
    mingap MS               shortest allowed pause between cues
    fix overlaps|wrap|order repair the named problem
"""

import re
import sys
import textwrap
from dataclasses import dataclass, field

TIMING = re.compile(
    r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})$"
)
TAG = re.compile(r"</?[a-z]+[^>]*>", re.IGNORECASE)
FIXES = ("overlaps", "wrap", "order")


@dataclass
class Settings:
    max_cps: float = 20.0
    max_line: int = 42
    min_gap: int = 80
    fixes: set = field(default_factory=set)
    edits: list = field(default_factory=list)


@dataclass
class Cue:
    number: int
    start: int
    end: int
    lines: list

    @property
    def duration(self):
        return self.end - self.start

    def visible_length(self):
        return sum(len(TAG.sub("", line)) for line in self.lines)

    def reading_speed(self):
        if self.duration <= 0:
            return None
        return self.visible_length() * 1000 / self.duration


def format_time(ms):
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def parse_time(parts):
    hours, minutes, seconds, millis = (int(p) for p in parts)
    if minutes > 59 or seconds > 59:
        raise ValueError("minutes and seconds must be below 60")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def parse_directive(words, settings):
    name, args = words[0], words[1:]
    if name == "shift" and len(args) in (1, 2):
        first = int(args[1]) if len(args) == 2 else 1
        settings.edits.append(("shift", int(args[0]), first))
    elif name == "stretch" and len(args) == 2:
        old, new = float(args[0]), float(args[1])
        if old <= 0 or new <= 0:
            raise ValueError("frame rates must be positive")
        settings.edits.append(("stretch", old, new))
    elif name == "maxcps" and len(args) == 1:
        settings.max_cps = float(args[0])
    elif name == "maxline" and len(args) == 1:
        width = int(args[0])
        if width < 10:
            raise ValueError("maxline must be at least 10")
        settings.max_line = width
    elif name == "mingap" and len(args) == 1:
        settings.min_gap = int(args[0])
    elif name == "fix" and len(args) == 1 and args[0] in FIXES:
        settings.fixes.add(args[0])
    else:
        raise ValueError("unknown directive or wrong arguments")


def parse_directives(lines, errors):
    settings = Settings()
    for number, line in enumerate(lines, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            parse_directive(words, settings)
        except ValueError as exc:
            errors.append(f"line {number}: {line.strip()!r}: {exc}")
    return settings


def split_blocks(lines, offset):
    """Yield (line_number, block_lines) for each blank-line separated block."""
    block, first = [], offset
    for number, line in enumerate(lines, offset):
        if line.strip():
            if not block:
                first = number
            block.append(line.rstrip())
        elif block:
            yield first, block
            block = []
    if block:
        yield first, block


def parse_cue(block):
    if len(block) < 2 or not block[0].strip().isdigit():
        raise ValueError("expected a cue number followed by a timing line")
    match = TIMING.match(block[1].strip())
    if not match:
        raise ValueError(f"bad timing line {block[1].strip()!r}")
    groups = match.groups()
    start, end = parse_time(groups[:4]), parse_time(groups[4:])
    if end <= start:
        raise ValueError("cue ends before it starts")
    if len(block) == 2:
        raise ValueError("cue has no text")
    return Cue(int(block[0]), start, end, block[2:])


def parse_cues(lines, offset, errors):
    cues, seen = [], set()
    for line_number, block in split_blocks(lines, offset):
        try:
            cue = parse_cue(block)
            if cue.number in seen:
                raise ValueError(f"duplicate cue number {cue.number}")
        except ValueError as exc:
            errors.append(f"line {line_number}: {exc}")
            continue
        seen.add(cue.number)
        cues.append(cue)
    return cues


def apply_edits(cues, edits, errors):
    for edit in edits:
        if edit[0] == "shift":
            _, delta, first = edit
            for cue in cues:
                if cue.number < first:
                    continue
                if cue.start + delta < 0:
                    errors.append(f"cue {cue.number}: shift would go before zero")
                    continue
                cue.start += delta
                cue.end += delta
        else:
            _, old, new = edit
            for cue in cues:
                cue.start = round(cue.start * old / new)
                cue.end = round(cue.end * old / new)


def fix_order(cues, log):
    ordered = sorted(cues, key=lambda c: (c.start, c.number))
    if [c.number for c in ordered] != [c.number for c in cues]:
        log.append("reordered cues by start time")
    return ordered


def fix_overlaps(cues, min_gap, log):
    for current, following in zip(cues, cues[1:]):
        latest_end = following.start - min_gap
        if current.end <= latest_end:
            continue
        if latest_end > current.start:
            log.append(f"cue {current.number}: end trimmed to {format_time(latest_end)}")
            current.end = latest_end
        else:
            log.append(f"cue {current.number}: cannot trim without emptying it")


def fix_wrapping(cues, width, log):
    for cue in cues:
        if all(len(TAG.sub("", line)) <= width for line in cue.lines):
            continue
        wrapped = textwrap.wrap(" ".join(cue.lines), width, break_long_words=False)
        if wrapped != cue.lines:
            cue.lines = wrapped
            log.append(f"cue {cue.number}: rewrapped to {len(wrapped)} line(s)")


def review(cues, settings):
    warnings = []
    for index, cue in enumerate(cues):
        label = f"cue {cue.number}"
        speed = cue.reading_speed()
        if speed is not None and speed > settings.max_cps:
            warnings.append(f"{label}: {speed:.1f} chars/s exceeds {settings.max_cps:g}")
        longest = max(len(TAG.sub("", line)) for line in cue.lines)
        if longest > settings.max_line:
            warnings.append(f"{label}: line of {longest} chars")
        if len(cue.lines) > 2:
            warnings.append(f"{label}: {len(cue.lines)} lines on screen")
        if index + 1 < len(cues):
            gap = cues[index + 1].start - cue.end
            if gap < 0:
                warnings.append(f"{label}: overlaps next cue by {-gap} ms")
            elif gap < settings.min_gap:
                warnings.append(f"{label}: gap of {gap} ms is too short")
    return warnings


def section(title, items):
    print(f"== {title} ({len(items)})")
    for item in items:
        print(f"  {item}")


def main():
    lines = sys.stdin.read().splitlines()
    if "---" not in lines:
        print("error: missing '---' separator")
        return
    split = lines.index("---")
    errors, log = [], []
    settings = parse_directives(lines[:split], errors)
    cues = parse_cues(lines[split + 1 :], split + 2, errors)
    apply_edits(cues, settings.edits, errors)
    if "order" in settings.fixes:
        cues = fix_order(cues, log)
    if "wrap" in settings.fixes:
        fix_wrapping(cues, settings.max_line, log)
    if "overlaps" in settings.fixes:
        fix_overlaps(cues, settings.min_gap, log)

    section("errors", errors)
    section("repairs", log)
    section("warnings", review(cues, settings))
    print("== output")
    for index, cue in enumerate(cues, 1):
        print(index)
        print(f"{format_time(cue.start)} --> {format_time(cue.end)}")
        print("\n".join(cue.lines))
        print()
    if cues:
        spoken = sum(c.duration for c in cues)
        print(f"{len(cues)} cues, {spoken / 1000:.3f} s on screen, "
              f"last ends {format_time(max(c.end for c in cues))}")


if __name__ == "__main__":
    main()
