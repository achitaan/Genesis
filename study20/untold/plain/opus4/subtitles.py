"""The subtitle bench of a film club: check, shift, stretch, join and split."""
import os
import re
import sys
from collections import namedtuple

ENDINGS = (".srt", ".vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
DROPPED_BLOCKS = ("NOTE", "STYLE", "REGION")

# times are in ms, lines is a list of strings
Cue = namedtuple("Cue", "start end lines")
Problem = namedtuple("Problem", "kind detail")


class UsageError(Exception):
    pass


class FileError(Exception):
    """A file that cannot be used; str() says why."""


def require(condition):
    if not condition:
        raise UsageError()


# ---------------------------------------------------------------- values

def parse_time(text):
    match = re.fullmatch(r"([0-9]+)((?::[0-5][0-9]){0,2})(?:[.,]([0-9]{1,3}))?", text)
    require(match)
    first, others, fraction = match.groups()
    total = int(first)
    for number in others.split(":")[1:]:
        total = total * 60 + int(number)
    return total * 1000 + int((fraction or "").ljust(3, "0"))


def parse_offset(text):
    sign = -1 if text.startswith("-") else 1
    return sign * parse_time(text[1:] if text[:1] in ("+", "-") else text)


def parse_cut(text):
    time = parse_time(text)
    require(time > 0)
    return time


def parse_pair(text):
    old, equals, new = text.partition("=")
    require(equals)
    return parse_time(old), parse_time(new)


def parse_integer(text):
    require(re.fullmatch(r"[0-9]+", text))
    return int(text)


def parse_format(text):
    require("." + text in ENDINGS)
    return text


def parse_kind(text):
    require(text in KINDS)
    return text


def parse_folder(text):
    require(text and not (os.path.exists(text) and not os.path.isdir(text)))
    return text


def parse_output(text):
    require(text.endswith(ENDINGS) and not os.path.isdir(text))
    return text


# ---------------------------------------------------------------- command line

FLAG = None
REPEATABLE = {"--ignore", "--pair", "--length", "--at"}
WRITING = {"--out": parse_folder, "--in-place": FLAG, "--to": parse_format}
OPTIONS = {  # command: {option: parser of its value}
    "check": {"--max-line": parse_integer, "--max-rate": parse_integer,
              "--min-time": parse_integer, "--ignore": parse_kind},
    "shift": {"--by": parse_offset, "--from": parse_time, "--until": parse_time, **WRITING},
    "stretch": {"--pair": parse_pair, **WRITING},
    "join": {"--output": parse_output, "--length": parse_time},
    "split": {"--at": parse_cut, "--keep-times": FLAG, "--out": parse_folder,
              "--to": parse_format},
}


def parse_arguments(args):
    """Returns command, options and FILEs."""
    require(args and args[0] in OPTIONS)
    known = OPTIONS[args[0]]
    options, files = {}, []
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("-"):
            files.append(arg)
            continue
        require(arg in known)
        if known[arg] is FLAG:
            options[arg] = True
            continue
        value = next(rest, None)
        require(value is not None)
        if arg in REPEATABLE:
            options.setdefault(arg, []).append(known[arg](value))
        else:
            options[arg] = known[arg](value)
    require(files)
    return args[0], options, files


def expand_folders(files):
    """Replace every folder by the subtitle files in it."""
    result = []
    for path in files:
        if not os.path.isdir(path):
            result.append(path)
            continue
        folder = path.rstrip("/")
        try:
            names = sorted(os.listdir(path))
        except OSError:
            raise FileError("%s: cannot be read" % path)
        result += [folder + "/" + name for name in names
                   if name.endswith(ENDINGS) and os.path.isfile(folder + "/" + name)]
    return result


def check_endings(files):
    require(all(path.endswith(ENDINGS) for path in files))


def path_in(folder, path, form, suffix=""):
    """Where a file goes in the folder; form is srt, vtt or None to keep it."""
    base, ending = os.path.basename(path)[:-4], path[-4:]
    return folder.rstrip("/") + "/" + base + suffix + ("." + form if form else ending)


def target_paths(files, options):
    """The path to write for each file, for shift and stretch."""
    in_place = "--in-place" in options
    require(in_place != ("--out" in options) and not (in_place and "--to" in options))
    if in_place:
        return files
    return [path_in(options["--out"], path, options.get("--to")) for path in files]


def check_targets(paths):
    """Usage errors that concern the files to write."""
    require(len({os.path.abspath(path) for path in paths}) == len(paths))
    for path in paths:
        require(not os.path.isdir(path))
        folder = os.path.dirname(path) or "."
        while not os.path.lexists(folder):
            folder = os.path.dirname(folder) or "."
        require(os.path.isdir(folder))


# ---------------------------------------------------------------- reading

SRT_TIME = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
VTT_TIME = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
SRT_TIMES = re.compile(SRT_TIME + " --> " + SRT_TIME)
VTT_TIMES = re.compile(VTT_TIME + " --> " + VTT_TIME + r"(?:[ \t].*)?", re.DOTALL)


class BadLine(Exception):
    """number is the line that breaks the rules."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


def split_blocks(lines, first=0):
    """The blocks from line index first on, as lists of (line number, line)."""
    blocks = [[]]
    for number, line in enumerate(lines[first:], first + 1):
        if line:
            blocks[-1].append((number, line))
        elif blocks[-1]:
            blocks.append([])
    return [block for block in blocks if block]


def parse_cue(block, position, pattern):
    """The cue whose times are in the line at this position of the block."""
    if position >= len(block):
        raise BadLine(block[-1][0])
    number, line = block[position]
    match = pattern.fullmatch(line)
    if not match:
        raise BadLine(number)
    parts = [int(part or 0) for part in match.groups()]
    start, end = (((h * 60 + m) * 60 + s) * 1000 + ms
                  for h, m, s, ms in (parts[:4], parts[4:]))
    if end < start:
        raise BadLine(number)
    return Cue(start, end, [text for _, text in block[position + 1:]])


def parse_srt(lines):
    cues = []
    for block in split_blocks(lines):
        number, line = block[0]
        if not re.fullmatch(r"[0-9]+", line):
            raise BadLine(number)
        cues.append(parse_cue(block, 1, SRT_TIMES))
    return cues


def parse_vtt(lines):
    if not lines or not re.match(r"WEBVTT(?:[ \t]|$)", lines[0]):
        raise BadLine(1)
    header_end = lines.index("") if "" in lines else len(lines)
    cues = []
    for block in split_blocks(lines, header_end):
        first = block[0][1]
        has_label = "-->" not in first
        if has_label and re.split(r"[ \t]+", first.lstrip(" \t"))[0] in DROPPED_BLOCKS:
            continue
        cues.append(parse_cue(block, 1 if has_label else 0, VTT_TIMES))
    return cues


def read_cues(path):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError):
        raise FileError("%s: cannot be read" % path)
    lines = re.split(r"\r?\n", text)
    if not lines[-1]:
        lines.pop()
    lines = [line.rstrip(" \t") for line in lines]
    try:
        return parse_srt(lines) if path.endswith(".srt") else parse_vtt(lines)
    except BadLine as error:
        raise FileError("%s: line %d: not understood" % (path, error.number))


def read_all(files):
    """The cues of each file; the FileError has a line for each bad file."""
    result, errors = [], []
    for path in files:
        try:
            result.append(read_cues(path))
        except FileError as error:
            errors.append(str(error))
    if errors:
        raise FileError("\n".join(errors))
    return result


# ---------------------------------------------------------------- writing

def format_time(time, separator=","):
    seconds, ms = divmod(time, 1000)
    return "%02d:%02d:%02d%s%03d" % (seconds // 3600, seconds // 60 % 60, seconds % 60,
                                     separator, ms)


def format_cues(cues, is_srt):
    blocks = [] if is_srt else ["WEBVTT\n"]
    separator = "," if is_srt else "."
    for number, cue in enumerate(cues, 1):
        lines = [str(number)] if is_srt else []
        lines.append("%s --> %s" % (format_time(cue.start, separator),
                                    format_time(cue.end, separator)))
        blocks.append("\n".join(lines + cue.lines) + "\n")
    return "\n".join(blocks)


def write_files(outputs):
    """Write a list of (path, cues) and report each file."""
    for path, cues in outputs:
        cues = sorted(cues, key=lambda cue: cue.start)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(format_cues(cues, path.endswith(".srt"))
                         .encode("utf-8", "surrogateescape"))
        print("wrote %s (%d cues)" % (path, len(cues)))


# ---------------------------------------------------------------- commands

def find_problems(cue, before, options):
    """The problems of a cue; before is the cue before it, or None."""
    problems = []

    def add(kind, detail=None):
        problems.append(Problem(kind, detail))

    if before and cue.start < before.start:
        add("order")
    elif before and cue.start < before.end:
        add("overlap", "%d ms" % (before.end - cue.start))
    duration = cue.end - cue.start
    if duration < options.get("--min-time", 500):
        add("short", "%d ms" % duration)
    size = sum(map(len, cue.lines))
    if size * 1000 > options.get("--max-rate", 20) * duration:
        add("fast", "%d characters in %d ms" % (size, duration))
    longest = max(map(len, cue.lines), default=0)
    if longest > options.get("--max-line", 42):
        add("long", "%d characters" % longest)
    if not cue.lines:
        add("empty")
    return [problem for problem in problems if problem.kind not in options.get("--ignore", [])]


def check(options, files):
    files = expand_folders(files)
    check_endings(files)
    all_cues = read_all(files)
    total = 0
    for path, cues in zip(files, all_cues):
        count = 0
        for number, (before, cue) in enumerate(zip([None] + cues, cues), 1):
            for problem in find_problems(cue, before, options):
                detail = "" if problem.detail is None else ", " + problem.detail
                print("%s: cue %d at %s: %s%s" % (
                    path, number, format_time(cue.start), problem.kind, detail))
                count += 1
        print("%s: %d cues, %d problems" % (path, len(cues), count))
        total += count
    print("total: %d files, %d cues, %d problems" % (
        len(files), sum(map(len, all_cues)), total))
    return 1 if total else 0


def move_cues(options, files, move):
    """Write all files with move, a function on cues, applied to each cue."""
    files = expand_folders(files)
    check_endings(files)
    targets = target_paths(files, options)
    check_targets(targets)
    outputs = []
    for path, cues in zip(targets, read_all(files)):
        moved = [move(cue) for cue in cues]
        outputs.append((path, [cue._replace(start=max(cue.start, 0)) for cue in moved
                               if cue.start >= 0 or cue.end > 0]))
    write_files(outputs)
    return 0


def shift(options, files):
    require("--by" in options)
    offset = options["--by"]
    first, until = options.get("--from", 0), options.get("--until", float("inf"))

    def move(cue):
        if first <= cue.start < until:
            return cue._replace(start=cue.start + offset, end=cue.end + offset)
        return cue

    return move_cues(options, files, move)


def stretch(options, files):
    pairs = options.get("--pair", [])
    require(len(pairs) == 2)
    (old, new), (later_old, later_new) = sorted(pairs)
    require(old < later_old and new < later_new)
    rise, run = later_new - new, later_old - old

    def fit(time):
        # new + (time - old) * rise / run, halves rounded up
        return new + (2 * (time - old) * rise + run) // (2 * run)

    return move_cues(options, files, lambda cue: cue._replace(
        start=fit(cue.start), end=fit(cue.end)))


def join(options, files):
    lengths = options.get("--length", [])
    require("--output" in options and len(files) >= 2 and len(lengths) < len(files))
    check_endings(files)
    check_targets([options["--output"]])
    joined, offset = [], 0
    for index, cues in enumerate(read_all(files)):
        joined += [cue._replace(start=cue.start + offset, end=cue.end + offset)
                   for cue in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((cue.end for cue in cues), default=0)
    write_files([(options["--output"], joined)])
    return 0


def split(options, files):
    require("--at" in options and "--out" in options and len(files) == 1)
    check_endings(files)
    path = files[0]
    borders = [0] + sorted(set(options["--at"])) + [float("inf")]
    targets = [path_in(options["--out"], path, options.get("--to"), "-%d" % number)
               for number in range(1, len(borders))]
    check_targets(targets)
    cues, = read_all(files)
    pieces = [cut_piece(cues, start, end, 0 if "--keep-times" in options else start)
              for start, end in zip(borders, borders[1:])]
    write_files(list(zip(targets, pieces)))
    return 0


def cut_piece(cues, start, end, zero):
    """The cues from start to end, with times counted from zero."""
    piece = []
    for cue in cues:
        if cue.start < end and (cue.end > start or cue.start == cue.end == start):
            piece.append(cue._replace(start=max(cue.start, start) - zero,
                                      end=min(cue.end, end) - zero))
    return piece


COMMANDS = {"check": check, "shift": shift, "stretch": stretch, "join": join, "split": split}


def main(args):
    try:
        command, options, files = parse_arguments(args)
        return COMMANDS[command](options, files)
    except UsageError:
        return 2
    except FileError as error:
        print(error)
        return 3


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)  # numbers may have any length
    sys.exit(main(sys.argv[1:]))
