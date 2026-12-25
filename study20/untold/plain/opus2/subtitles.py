"""Subtitles - the subtitle bench of a film club (see subtitles.txt)."""
import os
import re
import sys
from typing import NamedTuple

ENDINGS = (".srt", ".vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
TIME = re.compile(r"(?:(?:([0-9]+):)?([0-9]+):)?([0-9]+)(?:[.,]([0-9]{1,3}))?")
SRT_TIME = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
VTT_TIME = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
SRT_TIMES = re.compile(f"{SRT_TIME} --> {SRT_TIME}")
VTT_TIMES = re.compile(f"{VTT_TIME} --> {VTT_TIME}(?: .*)?")
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape", "newline": ""}


class UsageError(Exception):
    """The command line is wrong."""


class FaultyFile(Exception):
    """A subtitle file cannot be used; the text tells why."""


class Cue(NamedTuple):
    start: int                  # ms
    end: int
    text: list                  # lines


# ------------------------------------------------------------ option values

def integer(text):
    if not re.fullmatch(r"[0-9]+", text):
        raise UsageError(f"{text!r} is no number")
    return int(text)


def milliseconds(hours, minutes, seconds, fraction):
    """The time from its parts as texts, None or "" for those that are missing."""
    total = (int(hours or 0) * 60 + int(minutes or 0)) * 60 + int(seconds)
    return total * 1000 + int((fraction or "").ljust(3, "0"))


def time(text):
    match = TIME.fullmatch(text)
    if match:
        hours, minutes, seconds, fraction = match.groups()
        numbers = [part for part in (hours, minutes, seconds) if part is not None]
        if all(re.fullmatch(r"[0-5][0-9]", part) for part in numbers[1:]):
            return milliseconds(hours, minutes, seconds, fraction)
    raise UsageError(f"{text!r} is no time")


def offset(text):
    if text.startswith("-"):
        return -time(text[1:])
    return time(text.removeprefix("+"))


def positive_time(text):
    if time(text) == 0:
        raise UsageError("a cut must be above 0")
    return time(text)


def pair(text):
    old, equals, new = text.partition("=")
    if not equals:
        raise UsageError(f"{text!r} is no pair")
    return time(old), time(new)


def one_of(*values):
    def convert(text):
        if text not in values:
            raise UsageError(f"wrong value {text!r}")
        return text
    return convert


def folder(text):
    if not text:
        raise UsageError("a folder must have a name")
    return text


def subtitle_name(text):
    if not text.endswith(ENDINGS):
        raise UsageError(f"{text!r} is no name of a subtitle file")
    return text


# option: (conversion of its value, None if it has none; whether it is repeatable)
CHECK_OPTIONS = {"--max-line": (integer, False), "--max-rate": (integer, False),
                 "--min-time": (integer, False), "--ignore": (one_of(*KINDS), True)}
TARGET_OPTIONS = {"--out": (folder, False), "--to": (one_of("srt", "vtt"), False)}
MOVE_OPTIONS = {**TARGET_OPTIONS, "--in-place": (None, False)}
OPTIONS = {
    "check": CHECK_OPTIONS,
    "shift": {**MOVE_OPTIONS, "--by": (offset, False), "--from": (time, False),
              "--until": (time, False)},
    "stretch": {**MOVE_OPTIONS, "--pair": (pair, True)},
    "join": {"--output": (subtitle_name, False), "--length": (time, True)},
    "split": {**TARGET_OPTIONS, "--at": (positive_time, True), "--keep-times": (None, False)},
}


def parse_arguments(arguments):
    """(command, options, files); repeatable options have the list of their values."""
    if not arguments or arguments[0] not in OPTIONS:
        raise UsageError("no or an unknown command")
    known = OPTIONS[arguments[0]]
    options, files = {}, []
    rest = iter(arguments[1:])
    for argument in rest:
        if not argument.startswith("-"):
            files.append(argument)
            continue
        if argument not in known:
            raise UsageError(f"unknown option {argument}")
        convert, repeatable = known[argument]
        value = True
        if convert:
            value = next(rest, None)
            if value is None:
                raise UsageError(f"{argument} needs a value")
            value = convert(value)
        if repeatable:
            options.setdefault(argument, []).append(value)
        else:
            options[argument] = value
    if not files:
        raise UsageError("no file is given")
    return arguments[0], options, files


def need(condition, message):
    if not condition:
        raise UsageError(message)


# ---------------------------------------------------------- files and paths

def expand_folders(files):
    """The paths of all subtitle files, those in folders sorted by name."""
    paths = []
    for path in files:
        if os.path.isdir(path):
            inside = [f"{path.rstrip('/')}/{name}" for name in sorted(os.listdir(path))
                      if name.endswith(ENDINGS)]
            paths += [name for name in inside if not os.path.isdir(name)]
        else:
            paths.append(subtitle_name(path))
    return paths


def target_path(options, path, suffix=""):
    """Where the result made from the file at path goes."""
    if "--in-place" in options:
        return path
    name = os.path.basename(path)
    ending = "." + options["--to"] if "--to" in options else name[-4:]
    return f"{options['--out'].rstrip('/')}/{name[:-4]}{suffix}{ending}"


def check_targets(targets):
    """Raises UsageError if the files cannot be written because of what is there."""
    need(len({os.path.realpath(path) for path in targets}) == len(targets),
         "two files would be written to the same path")
    for path in targets:
        need(not os.path.isdir(path), f"{path} is a folder")
        above = os.path.dirname(path)
        while above and not os.path.lexists(above):
            above = os.path.dirname(above)
        need(os.path.isdir(above or "."), f"{above} is not a folder")


def read_all(paths):
    """The cues of each file. If some are faulty, the lines about them are printed instead."""
    films, faults = [], []
    for path in paths:
        try:
            films.append(read_cues(path))
        except FaultyFile as fault:
            faults.append(f"{path}: {fault}")
    if faults:
        raise FaultyFile("\n".join(faults))
    return films


def write_all(results):
    """Writes the files, given as (path, cues), and tells so."""
    for path, cues in results:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", **ENCODING) as file:
            file.write(format_cues(cues, path.endswith(".vtt")))
        print(f"wrote {path} ({len(cues)} cues)")


# ---------------------------------------------------------- subtitle format

def read_cues(path):
    try:
        with open(path, **ENCODING) as file:
            content = file.read()
    except (OSError, ValueError):
        raise FaultyFile("cannot be read") from None
    lines = [line.removesuffix("\r").rstrip(" \t") for line in content.split("\n")]
    if path.endswith(".srt"):
        return [parse_srt_block(*block) for block in split_blocks(lines, 0)]
    if not re.match(r"WEBVTT(?: |$)", lines[0]):
        raise not_understood(1)
    first = lines.index("") if "" in lines else len(lines)
    cues = []
    for number, block in split_blocks(lines, first):
        if "-->" not in block[0]:
            if re.split(r"[ \t]+", block[0].lstrip(" \t"))[0] in ("NOTE", "STYLE", "REGION"):
                continue
            if len(block) == 1:
                raise not_understood(number)
            number, block = number + 1, block[1:]
        cues.append(parse_cue(VTT_TIMES, number, block))
    return cues


def split_blocks(lines, first):
    """Yields the blocks from the index first on as (number of the first line, lines)."""
    block = []
    for number, line in enumerate(lines[first:] + [""], first + 1):
        if line:
            block.append(line)
        elif block:
            yield number - len(block), block
            block = []


def not_understood(number):
    return FaultyFile(f"line {number}: not understood")


def parse_srt_block(number, block):
    if len(block) == 1 or not re.fullmatch(r"[0-9]+", block[0]):
        raise not_understood(number)
    return parse_cue(SRT_TIMES, number + 1, block[1:])


def parse_cue(form, number, lines):
    """A cue from the line with its times, which has the given number, and its text."""
    match = form.fullmatch(lines[0])
    if match:
        start, end = milliseconds(*match.groups()[:4]), milliseconds(*match.groups()[4:])
        if start <= end:
            return Cue(start, end, lines[1:])
    raise not_understood(number)


def format_time(ms, separator=","):
    seconds, ms = divmod(ms, 1000)
    return (f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}{separator}{ms:03}")


def format_cues(cues, vtt):
    separator = "." if vtt else ","
    blocks = ["WEBVTT\n"] if vtt else []
    for number, cue in enumerate(sorted(cues, key=lambda cue: cue.start), 1):
        times = f"{format_time(cue.start, separator)} --> {format_time(cue.end, separator)}"
        head = [times] if vtt else [str(number), times]
        blocks.append("".join(line + "\n" for line in head + cue.text))
    return "\n".join(blocks)


# ----------------------------------------------------------------- commands
#
# Every command takes the options and the files and returns the exit status.

def run_check(options, files):
    paths = expand_folders(files)
    films = read_all(paths)
    ignored = options.get("--ignore", [])
    all_cues = all_problems = 0
    for path, cues in zip(paths, films):
        problems = 0
        previous = None
        for number, cue in enumerate(cues, 1):
            for kind, detail in find_problems(cue, previous, options):
                if kind in ignored:
                    continue
                problems += 1
                detail = f", {detail}" if detail else ""
                print(f"{path}: cue {number} at {format_time(cue.start)}: {kind}{detail}")
            previous = cue
        print(f"{path}: {len(cues)} cues, {problems} problems")
        all_cues += len(cues)
        all_problems += problems
    print(f"total: {len(paths)} files, {all_cues} cues, {all_problems} problems")
    return 1 if all_problems else 0


def find_problems(cue, previous, options):
    """Yields (kind, detail) for a cue; previous is the cue before it or None."""
    if previous and cue.start < previous.start:
        yield "order", ""
    elif previous and cue.start < previous.end:
        yield "overlap", f"{previous.end - cue.start} ms"
    length = cue.end - cue.start
    if length < options.get("--min-time", 500):
        yield "short", f"{length} ms"
    characters = sum(map(len, cue.text))
    # This also holds for a cue that lasts 0 ms and has characters.
    if characters * 1000 > options.get("--max-rate", 20) * length:
        yield "fast", f"{characters} characters in {length} ms"
    longest = max(map(len, cue.text), default=0)
    if longest > options.get("--max-line", 42):
        yield "long", f"{longest} characters"
    if not cue.text:
        yield "empty", ""


def run_shift(options, files):
    need("--by" in options, "--by is missing")
    distance = options["--by"]
    first, until = options.get("--from", 0), options.get("--until")

    def shift(cue):
        if cue.start < first or until is not None and cue.start >= until:
            return cue
        return Cue(cue.start + distance, cue.end + distance, cue.text)
    return move_cues(options, files, shift)


def run_stretch(options, files):
    pairs = sorted(options.get("--pair", []))
    need(len(pairs) == 2, "--pair is needed twice")
    (old, new), (later_old, later_new) = pairs
    need(old < later_old and new < later_new, "the pairs do not fit together")
    rise, run = later_new - new, later_old - old

    def fit(time_before):
        return new + (2 * (time_before - old) * rise + run) // (2 * run)
    return move_cues(options, files, lambda cue: Cue(fit(cue.start), fit(cue.end), cue.text))


def move_cues(options, files, move):
    """Writes all files with their cues moved by the function move."""
    need(("--out" in options) != ("--in-place" in options), "--out or --in-place is needed")
    need("--to" not in options or "--out" in options, "--to is only for --out")
    paths = expand_folders(files)
    targets = [target_path(options, path) for path in paths]
    if "--out" in options:
        check_folder(options["--out"])
    check_targets(targets)
    results = []
    for target, cues in zip(targets, read_all(paths)):
        moved = [move(cue) for cue in cues]
        results.append((target, [cue._replace(start=max(cue.start, 0)) for cue in moved
                                 if cue.start >= 0 or cue.end > 0]))
    write_all(results)
    return 0


def check_folder(path):
    need(os.path.isdir(path) or not os.path.lexists(path.rstrip("/")), f"{path} is not a folder")


def run_join(options, files):
    need("--output" in options, "--output is missing")
    lengths = options.get("--length", [])
    need(len(files) >= 2, "join needs two files")
    need(len(lengths) < len(files), "too many --length")
    paths = [subtitle_name(path) for path in files]
    check_targets([options["--output"]])
    joined = []
    begin = 0
    for i, cues in enumerate(read_all(paths)):
        joined += [Cue(cue.start + begin, cue.end + begin, cue.text) for cue in cues]
        begin += lengths[i] if i < len(lengths) else max((cue.end for cue in cues), default=0)
    write_all([(options["--output"], joined)])
    return 0


def run_split(options, files):
    need("--at" in options and "--out" in options, "--at or --out is missing")
    need(len(files) == 1, "split takes one file")
    path = subtitle_name(files[0])
    begins = [0] + sorted(set(options["--at"]))
    targets = [target_path(options, path, f"-{number}") for number in range(1, len(begins) + 1)]
    check_folder(options["--out"])
    check_targets(targets)
    cues = read_all([path])[0]
    results = []
    for target, begin, end in zip(targets, begins, begins[1:] + [None]):
        zero = 0 if "--keep-times" in options else begin
        results.append((target, cut_piece(cues, begin, end, zero)))
    write_all(results)
    return 0


def cut_piece(cues, begin, end, zero):
    """The cues from begin to end (None: to the end of all), with times counted from zero."""
    piece = []
    for cue in cues:
        if end is not None and cue.start >= end:
            continue
        if cue.end > begin or cue.start == cue.end == begin:
            last = cue.end if end is None else min(cue.end, end)
            piece.append(Cue(max(cue.start, begin) - zero, last - zero, cue.text))
    return piece


COMMANDS = {"check": run_check, "shift": run_shift, "stretch": run_stretch, "join": run_join,
            "split": run_split}


def main():
    sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        command, options, files = parse_arguments(sys.argv[1:])
        return COMMANDS[command](options, files)
    except UsageError as error:
        print(f"subtitles: {error}", file=sys.stderr)
        return 2
    except FaultyFile as faults:
        print(faults)
        return 3


if __name__ == "__main__":
    sys.exit(main())
