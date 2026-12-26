"""Check, move, fit, join and split subtitle files (srt and vtt)."""

import os
import re
import sys
from fractions import Fraction

ENDINGS = (".srt", ".vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
WRITING = {"--out": "value", "--in-place": "flag", "--to": "value"}
OPTIONS = {
    "check": {"--max-line": "value", "--max-rate": "value", "--min-time": "value",
              "--ignore": "list"},
    "shift": {"--by": "value", "--from": "value", "--until": "value", **WRITING},
    "stretch": {"--pair": "list", **WRITING},
    "join": {"--output": "value", "--length": "list"},
    "split": {"--at": "list", "--keep-times": "flag", "--out": "value", "--to": "value"},
}
TIME = re.compile(r"(?:(?:([0-9]+):)?([0-9]+):)?([0-9]+)(?:[.,]([0-9]{1,3}))?")
SRT_TIMES = re.compile(r"(\d\d+:[0-5]\d:[0-5]\d,\d{3}) --> (\d\d+:[0-5]\d:[0-5]\d,\d{3})",
                       re.ASCII)
VTT_TIMES = re.compile(r"((?:\d\d+:)?[0-5]\d:[0-5]\d\.\d{3}) --> "
                       r"((?:\d\d+:)?[0-5]\d:[0-5]\d\.\d{3})(?: .*)?", re.ASCII)


class UsageError(Exception):
    pass


class FaultyFile(Exception):
    pass


class Cue:
    """A text with its start and end in milliseconds."""

    def __init__(self, start, end, lines):
        self.start = start
        self.end = end
        self.lines = lines

    def moved(self, offset):
        return Cue(self.start + offset, self.end + offset, self.lines)


# ---------------------------------------------------------------- times

def parse_time(text):
    match = TIME.fullmatch(text)
    if not match:
        raise UsageError(f"wrong time: {text}")
    hours, minutes, seconds, fraction = match.groups()
    for number in ([minutes] if hours else []) + ([seconds] if minutes else []):
        if len(number) != 2 or number > "59":
            raise UsageError(f"wrong time: {text}")
    whole = (int(hours or 0) * 60 + int(minutes or 0)) * 60 + int(seconds)
    return whole * 1000 + int((fraction or "0").ljust(3, "0"))


def parse_offset(text):
    if text[:1] in ("+", "-"):
        size = parse_time(text[1:])
        return -size if text[0] == "-" else size
    return parse_time(text)


def format_time(ms, point):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{point}{ms:03}"


# ---------------------------------------------------------------- files

def read_blocks(lines):
    """Yield the blocks as lists of (line number, line)."""
    block = []
    for item in lines:
        if item[1]:
            block.append(item)
        elif block:
            yield block
            block = []
    if block:
        yield block


def parse_cue(block, position, pattern):
    """Read a cue whose times are in the line at the position in the block."""
    if len(block) <= position:
        raise FaultyFile(block[-1][0])
    number, line = block[position]
    match = pattern.fullmatch(line)
    if not match:
        raise FaultyFile(number)
    start, end = parse_time(match[1]), parse_time(match[2])
    if end < start:
        raise FaultyFile(number)
    return Cue(start, end, [text for _, text in block[position + 1:]])


def parse_srt(lines):
    cues = []
    for block in read_blocks(lines):
        if not re.fullmatch("[0-9]+", block[0][1]):
            raise FaultyFile(block[0][0])
        cues.append(parse_cue(block, 1, SRT_TIMES))
    return cues


def parse_vtt(lines):
    if not lines or not re.fullmatch("WEBVTT( .*)?", lines[0][1]):
        raise FaultyFile(1)
    header = next((i for i, (_, line) in enumerate(lines) if not line), len(lines))
    cues = []
    for block in read_blocks(lines[header:]):
        first = block[0][1]
        if "-->" in first:
            cues.append(parse_cue(block, 0, VTT_TIMES))
        elif first.split()[0] not in ("NOTE", "STYLE", "REGION"):
            cues.append(parse_cue(block, 1, VTT_TIMES))
    return cues


def read_file(path):
    try:
        with open(path, encoding="ascii", newline="") as file:
            lines = file.read().split("\n")
    except OSError:
        raise FaultyFile("cannot be read") from None
    if lines[-1] == "":
        lines.pop()
    numbered = [(n, line.removesuffix("\r").rstrip(" \t"))
                for n, line in enumerate(lines, 1)]
    try:
        return parse_srt(numbered) if path.endswith(".srt") else parse_vtt(numbered)
    except FaultyFile as fault:
        raise FaultyFile(f"line {fault}: not understood") from None


def read_all(paths):
    """Return the cues of every file, or raise with a line for each bad one."""
    result, faults = [], []
    for path in paths:
        try:
            result.append(read_file(path))
        except FaultyFile as fault:
            faults.append(f"{path}: {fault}")
    if faults:
        raise FaultyFile("\n".join(faults))
    return result


def format_file(cues, ending):
    point = "," if ending == ".srt" else "."
    blocks = [] if ending == ".srt" else ["WEBVTT\n"]
    for number, cue in enumerate(sorted(cues, key=lambda cue: cue.start), 1):
        times = f"{format_time(cue.start, point)} --> {format_time(cue.end, point)}"
        head = [str(number)] if ending == ".srt" else []
        blocks.append("".join(f"{line}\n" for line in [*head, times, *cue.lines]))
    return "\n".join(blocks)


def write_file(path, cues):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="ascii", newline="") as file:
        file.write(format_file(cues, path[-4:]))
    print(f"wrote {path} ({len(cues)} cues)")


# ---------------------------------------------------------------- command line

def parse_arguments(command, arguments):
    """Return the options as a dictionary, and the FILE arguments."""
    known = OPTIONS[command]
    options = {name: [] for name, kind in known.items() if kind == "list"}
    files = []
    rest = iter(arguments)
    for argument in rest:
        if not argument.startswith("-"):
            files.append(argument)
        elif argument not in known:
            raise UsageError(f"unknown option {argument}")
        elif known[argument] == "flag":
            options[argument] = True
        else:
            value = next(rest, None)
            if value is None:
                raise UsageError(f"{argument} needs a value")
            if known[argument] == "list":
                options[argument].append(value)
            else:
                options[argument] = value
    if not files:
        raise UsageError("no files")
    return options, files


def integer_option(options, name, default):
    value = options.get(name, default)
    if not re.fullmatch("[0-9]+", value):
        raise UsageError(f"{name} needs a whole number")
    return int(value)


def check_ending(path):
    if not path.endswith(ENDINGS):
        raise UsageError(f"{path} is neither srt nor vtt")


def expand_folders(files):
    paths = []
    for file in files:
        if os.path.isdir(file):
            folder = file.rstrip("/")
            names = [name for name in sorted(os.listdir(file)) if name.endswith(ENDINGS)]
            paths += [f"{folder}/{name}" for name in names
                      if os.path.isfile(f"{folder}/{name}")]
        else:
            check_ending(file)
            paths.append(file)
    return paths


def output_folder(options):
    """Check --out and --to; return the folder and a function for the ending."""
    folder, target = options.get("--out"), options.get("--to")
    if folder is None:
        raise UsageError("--out is missing")
    if target not in (None, "srt", "vtt"):
        raise UsageError(f"unknown format {target}")
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise UsageError(f"{folder} is not a folder")
    return folder.rstrip("/"), lambda path: f".{target}" if target else path[-4:]


def output_paths(options, paths):
    if "--in-place" in options:
        if "--out" in options or "--to" in options:
            raise UsageError("--in-place excludes --out and --to")
        targets = paths
    else:
        folder, ending = output_folder(options)
        targets = [f"{folder}/{os.path.basename(path)[:-4]}{ending(path)}"
                   for path in paths]
    if len(set(targets)) < len(targets):
        raise UsageError("two files would be written to the same path")
    return targets


def split_pair(value):
    old, equals, new = value.partition("=")
    if not old or not equals:
        raise UsageError(f"OLD=NEW expected: {value}")
    return old, new


# ---------------------------------------------------------------- check

def cue_problems(cue, previous, limits):
    """Yield (kind, detail) for everything that is wrong with a cue."""
    lasts = cue.end - cue.start
    characters = sum(map(len, cue.lines))
    longest = max(map(len, cue.lines), default=0)
    if previous and cue.start < previous.start:
        yield "order", ""
    elif previous and cue.start < previous.end:
        yield "overlap", f"{previous.end - cue.start} ms"
    if lasts < limits["--min-time"]:
        yield "short", f"{lasts} ms"
    if characters * 1000 > limits["--max-rate"] * lasts:
        yield "fast", f"{characters} characters in {lasts} ms"
    if longest > limits["--max-line"]:
        yield "long", f"{longest} characters"
    if not cue.lines:
        yield "empty", ""


def run_check(options, files):
    defaults = {"--max-line": "42", "--max-rate": "20", "--min-time": "500"}
    limits = {name: integer_option(options, name, value)
              for name, value in defaults.items()}
    if not set(options["--ignore"]) <= set(KINDS):
        raise UsageError("unknown kind of problem")
    paths = expand_folders(files)
    contents = read_all(paths)
    total = 0
    for path, cues in zip(paths, contents):
        found = 0
        for number, cue in enumerate(cues, 1):
            previous = cues[number - 2] if number > 1 else None
            for kind, detail in cue_problems(cue, previous, limits):
                if kind not in options["--ignore"]:
                    found += 1
                    place = f"{path}: cue {number} at {format_time(cue.start, ',')}"
                    print(f"{place}: {kind}{', ' if detail else ''}{detail}")
        print(f"{path}: {len(cues)} cues, {found} problems")
        total += found
    print(f"total: {len(paths)} files, {sum(map(len, contents))} cues, {total} problems")
    return 1 if total else 0


# ---------------------------------------------------------------- shift, stretch

def change_files(options, files, change):
    """Apply a function from cue to cue (or None) to all files and write them."""
    paths = expand_folders(files)
    targets = output_paths(options, paths)
    for target, cues in zip(targets, read_all(paths)):
        changed = [change(cue) for cue in cues]
        write_file(target, [cue for cue in changed if cue])
    return 0


def from_zero(cue):
    if cue.start >= 0:
        return cue
    return Cue(0, cue.end, cue.lines) if cue.end > 0 else None


def run_shift(options, files):
    if "--by" not in options:
        raise UsageError("--by is missing")
    offset = parse_offset(options["--by"])
    first = parse_time(options.get("--from", "0"))
    until = parse_time(options["--until"]) if "--until" in options else None

    def change(cue):
        if cue.start < first or (until is not None and cue.start >= until):
            return cue
        return from_zero(cue.moved(offset))

    return change_files(options, files, change)


def run_stretch(options, files):
    pairs = sorted(tuple(map(parse_time, split_pair(value))) for value in options["--pair"])
    if len(pairs) != 2:
        raise UsageError("--pair is needed twice")
    (old1, new1), (old2, new2) = pairs
    if old1 == old2 or new1 >= new2:
        raise UsageError("the pairs do not fit together")
    factor = Fraction(new2 - new1, old2 - old1)

    def fit(time):
        return (2 * (new1 + (time - old1) * factor) + 1) // 2

    return change_files(options, files, lambda cue: from_zero(
        Cue(fit(cue.start), fit(cue.end), cue.lines)))


# ---------------------------------------------------------------- join, split

def run_join(options, files):
    lengths = [parse_time(value) for value in options["--length"]]
    output = options.get("--output")
    if output is None or len(files) < 2 or len(lengths) >= len(files):
        raise UsageError("--output, two files or more and fewer lengths are needed")
    for path in [output, *files]:
        check_ending(path)
    if os.path.isdir(output):
        raise UsageError(f"{output} is a folder")
    joined = []
    offset = 0
    for index, cues in enumerate(read_all(files)):
        joined += [cue.moved(offset) for cue in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((cue.end for cue in cues), default=0)
    write_file(output, joined)
    return 0


def cut_piece(cues, begin, end):
    """Return the parts of the cues between two times; end may be None."""
    piece = []
    for cue in cues:
        if end is not None and cue.start >= end:
            continue
        if cue.end > begin or cue.start == cue.end == begin:
            last = cue.end if end is None else min(cue.end, end)
            piece.append(Cue(max(cue.start, begin), last, cue.lines))
    return piece


def run_split(options, files):
    cuts = sorted({parse_time(value) for value in options["--at"]})
    if not cuts or cuts[0] == 0 or len(files) != 1:
        raise UsageError("one file and cuts above 0 are needed")
    path = files[0]
    check_ending(path)
    folder, ending = output_folder(options)
    [cues] = read_all(files)
    name = os.path.basename(path)[:-4]
    for number, (begin, end) in enumerate(zip([0, *cuts], [*cuts, None]), 1):
        piece = cut_piece(cues, begin, end)
        if "--keep-times" not in options:
            piece = [cue.moved(-begin) for cue in piece]
        write_file(f"{folder}/{name}-{number}{ending(path)}", piece)
    return 0


COMMANDS = {"check": run_check, "shift": run_shift, "stretch": run_stretch,
            "join": run_join, "split": run_split}


def main(arguments):
    try:
        if not arguments or arguments[0] not in COMMANDS:
            raise UsageError("a command is needed: " + ", ".join(COMMANDS))
        command = arguments[0]
        return COMMANDS[command](*parse_arguments(command, arguments[1:]))
    except UsageError as error:
        print(f"subtitles.py: {error}", file=sys.stderr)
        return 2
    except FaultyFile as faults:
        print(faults)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
