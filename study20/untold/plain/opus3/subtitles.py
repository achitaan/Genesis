"""The subtitle bench of a film club: check, move, stretch, join and split subtitle files."""

import os
import re
import sys
from itertools import groupby
from typing import NamedTuple

FORMATS = ("srt", "vtt")
PROBLEM_KINDS = ("order", "overlap", "short", "fast", "long", "empty")

OK = 0
PROBLEMS_FOUND = 1
USAGE_ERROR = 2
FILE_ERROR = 3


class UsageError(Exception):
    """The command line is wrong."""


class FaultyLine(Exception):
    """A subtitle file breaks the rules in this line."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


class Cue(NamedTuple):
    start: int      # times are in ms
    end: int
    lines: list


# ---------------------------------------------------------------- reading files

SRT_TIME = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
VTT_TIME = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
SRT_TIMES = re.compile(f"{SRT_TIME} --> {SRT_TIME}")
VTT_TIMES = re.compile(rf"{VTT_TIME} --> {VTT_TIME}(?:[ \t].*)?", re.DOTALL)


def format_of(path):
    """The format that the name of a file says, or None."""
    return path[-3:] if path.endswith((".srt", ".vtt")) else None


def read_cues(path):
    """Raise OSError or FaultyLine."""
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
        text = file.read()
    lines = [line.rstrip(" \t") for line in text.replace("\r\n", "\n").split("\n")]
    return parse_srt(lines) if format_of(path) == "srt" else parse_vtt(lines)


def split_blocks(numbered_lines):
    """Lists of (number, line) of the lines between empty lines."""
    return [list(block) for filled, block in groupby(numbered_lines, lambda item: item[1] != "")
            if filled]


def parse_srt(lines):
    cues = []
    for block in split_blocks(enumerate(lines, 1)):
        number, line = block[0]
        if not re.fullmatch(r"[0-9]+", line):
            raise FaultyLine(number)
        cues.append(parse_cue(block, 1, SRT_TIMES))
    return cues


def parse_vtt(lines):
    if not re.fullmatch(r"WEBVTT(?:[ \t].*)?", lines[0], re.DOTALL):
        raise FaultyLine(1)
    numbered = list(enumerate(lines, 1))
    header_end = lines.index("") if "" in lines else len(lines)
    cues = []
    for block in split_blocks(numbered[header_end:]):
        first = block[0][1]
        if "-->" in first:
            cues.append(parse_cue(block, 0, VTT_TIMES))
        elif re.split(r"[ \t]+", first.lstrip(" \t"))[0] not in ("NOTE", "STYLE", "REGION"):
            cues.append(parse_cue(block, 1, VTT_TIMES))
    return cues


def parse_cue(block, index, times):
    """The cue of a block that has its line with the times at the index."""
    if index >= len(block):
        raise FaultyLine(block[-1][0])
    number, line = block[index]
    match = times.fullmatch(line)
    if not match:
        raise FaultyLine(number)
    values = [int(value or 0) for value in match.groups()]
    start, end = milliseconds(*values[:4]), milliseconds(*values[4:])
    if end < start:
        raise FaultyLine(number)
    return Cue(start, end, [text for _, text in block[index + 1:]])


def milliseconds(hours, minutes, seconds, thousandths):
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + thousandths


def read_all(paths):
    """The cues of every file; None, after a line for each faulty file, if there is one."""
    contents = []
    faults = []
    for path in paths:
        try:
            contents.append(read_cues(path))
        except OSError:
            faults.append(f"{path}: cannot be read")
        except FaultyLine as fault:
            faults.append(f"{path}: line {fault.number}: not understood")
    if faults:
        print("\n".join(faults))
        return None
    return contents


# ---------------------------------------------------------------- writing files


def format_time(time, point):
    seconds, thousandths = divmod(time, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}{point}{thousandths:03}"


def format_cues(cues, file_format):
    point = "," if file_format == "srt" else "."
    blocks = [] if file_format == "srt" else ["WEBVTT\n"]
    for number, cue in enumerate(sorted(cues, key=lambda cue: cue.start), 1):
        times = f"{format_time(cue.start, point)} --> {format_time(cue.end, point)}"
        label = [str(number)] if file_format == "srt" else []
        blocks.append("".join(line + "\n" for line in [*label, times, *cue.lines]))
    return "\n".join(blocks)


def write_all(targets, contents):
    for path, cues in zip(targets, contents):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as file:
            file.write(format_cues(cues, format_of(path)))
        print(f"wrote {path} ({len(cues)} cues)")


def check_target(path):
    """Refuse a file that cannot be written because of what exists."""
    if os.path.isdir(path):
        raise UsageError(f"{path} is a folder")
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    if folder and not os.path.isdir(folder):
        raise UsageError(f"{folder} is not a folder")


# ---------------------------------------------------------------- command line


def parse_integer(word):
    if not re.fullmatch(r"[0-9]+", word):
        raise UsageError(word)
    return int(word)


def parse_time(word):
    match = re.fullmatch(r"([0-9]+(?::[0-5][0-9]){0,2})(?:[.,]([0-9]{1,3}))?", word)
    if not match:
        raise UsageError(word)
    seconds = 0
    for number in match[1].split(":"):
        seconds = seconds * 60 + int(number)
    return seconds * 1000 + int((match[2] or "").ljust(3, "0"))


def parse_cut(word):
    time = parse_time(word)
    if time == 0:
        raise UsageError(word)
    return time


def parse_offset(word):
    if word.startswith("-"):
        return -parse_time(word[1:])
    return parse_time(word.removeprefix("+"))


def parse_pair(word):
    old, _, new = word.partition("=")
    return parse_time(old), parse_time(new)


def parse_folder(word):
    if not word or os.path.lexists(word) and not os.path.isdir(word):
        raise UsageError(word)
    return word


def one_of(choices):
    def parse(word):
        if word not in choices:
            raise UsageError(word)
        return word
    return parse


class Option(NamedTuple):
    parse: object = None        # None: the option has no value
    default: object = None
    repeatable: bool = False


def parse_arguments(options, arguments):
    """Return the FILE arguments and a dictionary with the values of all options."""
    files = []
    values = {name: [] if option.repeatable else option.default
              for name, option in options.items()}
    rest = iter(arguments)
    for argument in rest:
        if not argument.startswith("-"):
            files.append(argument)
            continue
        if argument not in options:
            raise UsageError(argument)
        option = options[argument]
        if option.parse is None:
            values[argument] = True
            continue
        word = next(rest, None)
        if word is None:
            raise UsageError(argument)
        value = option.parse(word)
        if option.repeatable:
            values[argument].append(value)
        else:
            values[argument] = value
    return files, values


def expand_folders(files):
    """Replace folders by the subtitle files in them."""
    paths = []
    for path in files:
        if os.path.isdir(path):
            folder = path.rstrip("/")
            paths += [f"{folder}/{name}" for name in sorted(os.listdir(path))
                      if format_of(name) and not os.path.isdir(f"{folder}/{name}")]
        else:
            paths.append(path)
    require_format(paths)
    return paths


def require_format(paths):
    for path in paths:
        if format_of(path) is None:
            raise UsageError(f"{path} is not a subtitle file")


def require_files(files, least, most=None):
    if len(files) < least or most is not None and len(files) > most:
        raise UsageError("wrong number of files")


def path_in_folder(folder, source, new_format, suffix=""):
    """Where a file made from the source goes with --out and --to."""
    stem = os.path.basename(source)[:-4]
    return f"{folder.rstrip('/')}/{stem}{suffix}.{new_format or format_of(source)}"


# ---------------------------------------------------------------- check


def find_problems(cues, options):
    """Yield (number of the cue, cue, kind, detail or None)."""
    previous = None
    for number, cue in enumerate(cues, 1):
        length = cue.end - cue.start
        characters = sum(map(len, cue.lines))
        longest = max(map(len, cue.lines), default=0)
        if previous and cue.start < previous.start:
            yield number, cue, "order", None
        elif previous and cue.start < previous.end:
            yield number, cue, "overlap", f"{previous.end - cue.start} ms"
        if length < options["--min-time"]:
            yield number, cue, "short", f"{length} ms"
        if characters * 1000 > options["--max-rate"] * length:
            yield number, cue, "fast", f"{characters} characters in {length} ms"
        if longest > options["--max-line"]:
            yield number, cue, "long", f"{longest} characters"
        if not cue.lines:
            yield number, cue, "empty", None
        previous = cue


def check_command(files, options):
    require_files(files, 1)
    paths = expand_folders(files)
    contents = read_all(paths)
    if contents is None:
        return FILE_ERROR
    all_problems = 0
    for path, cues in zip(paths, contents):
        problems = 0
        for number, cue, kind, detail in find_problems(cues, options):
            if kind in options["--ignore"]:
                continue
            problems += 1
            ending = f", {detail}" if detail else ""
            print(f"{path}: cue {number} at {format_time(cue.start, ',')}: {kind}{ending}")
        print(f"{path}: {len(cues)} cues, {problems} problems")
        all_problems += problems
    print(f"total: {len(paths)} files, {sum(map(len, contents))} cues, {all_problems} problems")
    return PROBLEMS_FOUND if all_problems else OK


# ---------------------------------------------------------------- shift and stretch


def shift_command(files, options):
    offset, begin, until = options["--by"], options["--from"], options["--until"]
    if offset is None:
        raise UsageError("--by is missing")

    def move(cue):
        if cue.start < begin or until is not None and cue.start >= until:
            return cue
        return cue._replace(start=cue.start + offset, end=cue.end + offset)

    return change_files(files, options, move)


def stretch_command(files, options):
    if len(options["--pair"]) != 2:
        raise UsageError("two pairs are needed")
    (old, new), (later_old, later_new) = sorted(options["--pair"])
    old_length, new_length = later_old - old, later_new - new
    if old_length == 0 or new_length <= 0:
        raise UsageError("the pairs do not fit together")

    def new_time(time):
        # new + (time - old) * new_length / old_length, rounded half up
        return new + (2 * (time - old) * new_length + old_length) // (2 * old_length)

    return change_files(files, options, lambda cue: cue._replace(start=new_time(cue.start),
                                                                 end=new_time(cue.end)))


def change_files(files, options, move):
    """Write every file with its cues moved."""
    require_files(files, 1)
    folder, in_place, new_format = options["--out"], options["--in-place"], options["--to"]
    if in_place == (folder is not None) or in_place and new_format:
        raise UsageError("either --out or --in-place")
    paths = expand_folders(files)
    if in_place:
        targets = paths
    else:
        targets = [path_in_folder(folder, path, new_format) for path in paths]
        for target in targets:
            check_target(target)
    if len(set(map(os.path.realpath, targets))) < len(targets):
        raise UsageError("two files have the same target")
    contents = read_all(paths)
    if contents is None:
        return FILE_ERROR
    if folder:
        os.makedirs(folder, exist_ok=True)
    write_all(targets, [move_cues(cues, move) for cues in contents])
    return OK


def move_cues(cues, move):
    moved = []
    for cue in map(move, cues):
        if cue.start < 0:
            if cue.end <= 0:
                continue
            cue = cue._replace(start=0)
        moved.append(cue)
    return moved


# ---------------------------------------------------------------- join and split


def join_command(files, options):
    require_files(files, 2)
    require_format(files)
    target, lengths = options["--output"], options["--length"]
    if target is None or len(lengths) >= len(files):
        raise UsageError("--output is missing or there are too many --length")
    require_format([target])
    check_target(target)
    contents = read_all(files)
    if contents is None:
        return FILE_ERROR
    joined = []
    offset = 0
    for index, cues in enumerate(contents):
        joined += [cue._replace(start=cue.start + offset, end=cue.end + offset) for cue in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((cue.end for cue in cues), default=0)
    write_all([target], [joined])
    return OK


def split_command(files, options):
    require_files(files, 1, 1)
    require_format(files)
    if not options["--at"] or options["--out"] is None:
        raise UsageError("--at or --out is missing")
    starts = [0, *sorted(set(options["--at"]))]
    ends = [*starts[1:], float("inf")]
    targets = [path_in_folder(options["--out"], files[0], options["--to"], f"-{number}")
               for number in range(1, len(starts) + 1)]
    for target in targets:
        check_target(target)
    contents = read_all(files)
    if contents is None:
        return FILE_ERROR
    write_all(targets, [cut_piece(contents[0], start, end, options["--keep-times"])
                        for start, end in zip(starts, ends)])
    return OK


def cut_piece(cues, begin, end, keep_times):
    offset = 0 if keep_times else begin
    return [Cue(max(cue.start, begin) - offset, min(cue.end, end) - offset, cue.lines)
            for cue in cues
            if cue.start < end and (cue.end > begin or cue.start == cue.end == begin)]


# ---------------------------------------------------------------- main

TARGET_OPTIONS = {
    "--out": Option(parse_folder),
    "--to": Option(one_of(FORMATS)),
}
COMMANDS = {    # name -> function and options
    "check": (check_command, {
        "--max-line": Option(parse_integer, 42),
        "--max-rate": Option(parse_integer, 20),
        "--min-time": Option(parse_integer, 500),
        "--ignore": Option(one_of(PROBLEM_KINDS), repeatable=True),
    }),
    "shift": (shift_command, {
        "--by": Option(parse_offset),
        "--from": Option(parse_time, 0),
        "--until": Option(parse_time),
        "--in-place": Option(default=False),
        **TARGET_OPTIONS,
    }),
    "stretch": (stretch_command, {
        "--pair": Option(parse_pair, repeatable=True),
        "--in-place": Option(default=False),
        **TARGET_OPTIONS,
    }),
    "join": (join_command, {
        "--output": Option(str),
        "--length": Option(parse_time, repeatable=True),
    }),
    "split": (split_command, {
        "--at": Option(parse_cut, repeatable=True),
        "--keep-times": Option(default=False),
        **TARGET_OPTIONS,
    }),
}


def main(arguments):
    if not arguments or arguments[0] not in COMMANDS:
        return USAGE_ERROR
    command, options = COMMANDS[arguments[0]]
    try:
        return command(*parse_arguments(options, arguments[1:]))
    except (UsageError, OSError):
        return USAGE_ERROR


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
