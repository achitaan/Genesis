"""Clean up and retime SubRip (.srt) subtitles.

The input is a list of directives, a line holding only ``---``, and then a
SubRip document.  Directives are applied in the order they are written:

    shift SECONDS [from N]     move cues (optionally only from cue N on)
    scale FROM_FPS TO_FPS      stretch times for a frame rate conversion
    wrap COLUMNS               re-wrap the text of every cue
    gap MILLISECONDS           shorten cues to leave a gap before the next
    strip tags|sounds          drop <markup> or [bracketed] descriptions
    drop N                     remove a cue
    limit CPS                  reading speed above which a cue is reported

The program prints the problems found, the resulting document and a summary.
"""

import re
import sys
import textwrap
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

DEFAULT_LIMIT = 20.0
MIN_DURATION = 300

TIME_PATTERN = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})")
SEPARATOR_PATTERN = re.compile(r"\s+-->\s+")
TAG_PATTERN = re.compile(r"</?[a-zA-Z][^>]*>")
SOUND_PATTERN = re.compile(r"\[[^\]]*\]")


class SubtitleError(Exception):
    """A directive or a cue that cannot be understood."""


@dataclass(frozen=True)
class Cue:
    """One subtitle; ``number`` is the number it had in the input."""

    number: int
    start: int
    end: int
    lines: tuple[str, ...]

    @property
    def duration(self) -> int:
        return self.end - self.start

    @property
    def visible_length(self) -> int:
        return sum(len(TAG_PATTERN.sub("", line)) for line in self.lines)

    @property
    def reading_speed(self) -> float:
        """Characters per second."""
        return self.visible_length * 1000 / self.duration


Transform = Callable[[list[Cue]], list[Cue]]


# --- Times -----------------------------------------------------------------


def parse_time(text: str) -> int:
    """Convert ``HH:MM:SS,mmm`` to milliseconds."""
    match = TIME_PATTERN.fullmatch(text)
    if match is None:
        raise SubtitleError(f"bad time '{text}'")
    hours, minutes, seconds, millis = map(int, match.groups())
    if minutes > 59 or seconds > 59:
        raise SubtitleError(f"time out of range '{text}'")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis


def format_time(millis: int) -> str:
    seconds, millis = divmod(millis, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


# --- Reading the document --------------------------------------------------


def split_blocks(
    lines: list[str], first_line: int
) -> Iterator[tuple[int, list[str]]]:
    """Yield runs of non-blank lines with the line number of their start."""
    block: list[str] = []
    start = first_line
    for line_number, line in enumerate(lines, first_line):
        if line.strip():
            if not block:
                start = line_number
            block.append(line.strip())
        elif block:
            yield start, block
            block = []
    if block:
        yield start, block


def parse_cue(block: list[str]) -> Cue:
    if not block[0].isdecimal():
        raise SubtitleError(f"expected a cue number, found '{block[0]}'")
    number = int(block[0])
    if len(block) < 2:
        raise SubtitleError(f"cue {number} has no timing line")
    times = SEPARATOR_PATTERN.split(block[1])
    if len(times) != 2:
        raise SubtitleError(f"cue {number} has a bad timing line")
    start, end = map(parse_time, times)
    if end <= start:
        raise SubtitleError(f"cue {number} ends before it starts")
    if len(block) == 2:
        raise SubtitleError(f"cue {number} has no text")
    return Cue(number, start, end, tuple(block[2:]))


def read_cues(
    lines: list[str], first_line: int, problems: list[str]
) -> list[Cue]:
    """Parse all cues, noting the ones that have to be left out."""
    cues: list[Cue] = []
    seen: set[int] = set()
    for line_number, block in split_blocks(lines, first_line):
        try:
            cue = parse_cue(block)
        except SubtitleError as error:
            problems.append(f"line {line_number}: {error}")
            continue
        if cue.number in seen:
            problems.append(
                f"line {line_number}: cue number {cue.number} is repeated"
            )
        seen.add(cue.number)
        cues.append(cue)
    return sorted(cues, key=lambda cue: (cue.start, cue.end))


# --- Transformations -------------------------------------------------------


def shift(offset: int, first_number: int) -> Transform:
    """Move cues, clipping at zero and dropping those that vanish."""

    def move(cue: Cue) -> Cue:
        if cue.number < first_number:
            return cue
        return replace(
            cue,
            start=max(0, cue.start + offset),
            end=max(0, cue.end + offset),
        )

    def apply(cues: list[Cue]) -> list[Cue]:
        moved = [cue for cue in map(move, cues) if cue.duration > 0]
        return sorted(moved, key=lambda cue: (cue.start, cue.end))

    return apply


def scale(from_fps: float, to_fps: float) -> Transform:
    """Stretch all times, dropping cues that are squeezed to nothing."""
    ratio = from_fps / to_fps

    def stretch(cue: Cue) -> Cue:
        return replace(
            cue, start=round(cue.start * ratio), end=round(cue.end * ratio)
        )

    return lambda cues: [cue for cue in map(stretch, cues) if cue.duration > 0]


def wrap(columns: int) -> Transform:
    """Re-wrap text; lines of a dialogue ("- Yes.") stay separate."""

    def wrap_cue(cue: Cue) -> Cue:
        if any(line.startswith("-") for line in cue.lines):
            paragraphs = list(cue.lines)
        else:
            paragraphs = [" ".join(cue.lines)]
        wrapped = [
            line
            for paragraph in paragraphs
            for line in textwrap.wrap(paragraph, columns)
        ]
        return replace(cue, lines=tuple(wrapped))

    return lambda cues: [wrap_cue(cue) for cue in cues]


def leave_gap(gap: int) -> Transform:
    """End cues early enough, but never make one shorter than the minimum."""

    def apply(cues: list[Cue]) -> list[Cue]:
        result = []
        for index, cue in enumerate(cues):
            if index + 1 < len(cues):
                latest = cues[index + 1].start - gap
                shortest = cue.start + MIN_DURATION
                cue = replace(cue, end=min(cue.end, max(latest, shortest)))
            result.append(cue)
        return result

    return apply


def strip(pattern: re.Pattern[str]) -> Transform:
    """Delete matching text, then lines and cues that became empty."""

    def strip_cue(cue: Cue) -> Cue:
        cleaned = (
            " ".join(pattern.sub("", line).split()) for line in cue.lines
        )
        return replace(cue, lines=tuple(line for line in cleaned if line))

    return lambda cues: [cue for cue in map(strip_cue, cues) if cue.lines]


def drop(number: int) -> Transform:
    def apply(cues: list[Cue]) -> list[Cue]:
        kept = [cue for cue in cues if cue.number != number]
        if len(kept) == len(cues):
            raise SubtitleError(f"there is no cue {number}")
        return kept

    return apply


# --- Directives ------------------------------------------------------------


def parse_positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise SubtitleError(f"'{text}' is not a number") from None
    if not 0 < value < 1_000_000:
        raise SubtitleError(f"'{text}' is out of range")
    return value


def parse_offset(text: str) -> int:
    """Convert signed seconds to milliseconds."""
    sign = -1 if text.startswith("-") else 1
    return sign * round(parse_positive(text.lstrip("+-")) * 1000)


def parse_count(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise SubtitleError(f"'{text}' is not a positive whole number")
    return int(text)


def parse_directive(words: list[str]) -> Transform:
    match words:
        case ["shift", offset]:
            return shift(parse_offset(offset), 0)
        case ["shift", offset, "from", number]:
            return shift(parse_offset(offset), parse_count(number))
        case ["scale", from_fps, to_fps]:
            return scale(parse_positive(from_fps), parse_positive(to_fps))
        case ["wrap", columns]:
            return wrap(parse_count(columns))
        case ["gap", millis]:
            return leave_gap(parse_count(millis))
        case ["strip", "tags"]:
            return strip(TAG_PATTERN)
        case ["strip", "sounds"]:
            return strip(SOUND_PATTERN)
        case ["drop", number]:
            return drop(parse_count(number))
    raise SubtitleError(f"cannot understand '{' '.join(words)}'")


def apply_directives(
    lines: list[str], cues: list[Cue], problems: list[str]
) -> tuple[list[Cue], float]:
    """Return the changed cues and the reading speed limit."""
    limit = DEFAULT_LIMIT
    for line_number, line in enumerate(lines, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            if words[0] == "limit" and len(words) == 2:
                limit = parse_positive(words[1])
            else:
                cues = parse_directive(words)(cues)
        except SubtitleError as error:
            problems.append(f"line {line_number}: {error}")
    return cues, limit


# --- Output ----------------------------------------------------------------


def check_cues(cues: list[Cue], limit: float) -> Iterator[str]:
    """Describe what is still wrong; numbers are those of the output."""
    for number, cue in enumerate(cues, 1):
        if cue.reading_speed > limit:
            yield f"cue {number}: {cue.reading_speed:.1f} characters/second"
        if cue.duration < MIN_DURATION:
            yield f"cue {number}: shown for only {cue.duration} ms"
        if number < len(cues) and cues[number].start < cue.end:
            overlap = cue.end - cues[number].start
            yield f"cue {number}: overlaps the next cue by {overlap} ms"


def print_section(title: str, lines: list[str]) -> None:
    print(f"== {title}")
    for line in lines or ["none"]:
        print(line)
    print()


def print_document(cues: list[Cue]) -> None:
    for number, cue in enumerate(cues, 1):
        print(number)
        print(f"{format_time(cue.start)} --> {format_time(cue.end)}")
        print(*cue.lines, sep="\n")
        print()


def print_summary(cues: list[Cue]) -> None:
    print("== Summary")
    print(f"cues: {len(cues)}")
    if not cues:
        return
    shown = sum(cue.duration for cue in cues)
    characters = sum(cue.visible_length for cue in cues)
    fastest = max(cues, key=lambda cue: cue.reading_speed)
    print(f"time on screen: {format_time(shown)}")
    print(f"last cue ends: {format_time(max(cue.end for cue in cues))}")
    print(f"average speed: {characters * 1000 / shown:.1f} characters/second")
    print(f"fastest cue: {cues.index(fastest) + 1} ({fastest.lines[0]})")


def main() -> None:
    lines = sys.stdin.read().splitlines()
    if "---" not in lines:
        sys.exit("error: no '---' line between directives and subtitles")
    divider = lines.index("---")

    problems: list[str] = []
    cues = read_cues(lines[divider + 1 :], divider + 2, problems)
    cues, limit = apply_directives(lines[:divider], cues, problems)

    print_section("Problems", problems)
    print_section("Warnings", list(check_cues(cues, limit)))
    print("== Subtitles")
    print_document(cues)
    print_summary(cues)


if __name__ == "__main__":
    main()
