"""SUBTITLES - the subtitle bench of a film club (see subtitles.txt).

All times are whole milliseconds.
"""

import os
import re
import sys
from collections import namedtuple

FORMATS = ("srt", "vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")

TIME = re.compile(r"(?:(?:([0-9]+):)?([0-9]+):)?([0-9]+)(?:[.,]([0-9]{1,3}))?")
SRT_TIME = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
VTT_TIME = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
SRT_TIMES = re.compile("%s --> %s" % (SRT_TIME, SRT_TIME))
VTT_TIMES = re.compile(r"%s --> %s(?:[ \t].*)?" % (VTT_TIME, VTT_TIME))

Cue = namedtuple("Cue", "start end lines")


class UsageError(Exception):
    pass


class FileError(Exception):
    """A file that is not right; the text says why."""


def require(condition, message):
    if not condition:
        raise UsageError(message)


# ------------------------------------------------------------ subtitle files

def to_ms(hours, minutes, seconds, fraction):
    return ((int(hours or 0) * 60 + int(minutes or 0)) * 60 + int(seconds)) * 1000 + int(fraction)


def format_time(ms, separator=","):
    seconds, fraction = divmod(ms, 1000)
    return "%02d:%02d:%02d%s%03d" % (seconds // 3600, seconds // 60 % 60, seconds % 60,
                                     separator, fraction)


def not_understood(number):
    return FileError("line %d: not understood" % number)


def read_cues(path):
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError):
        raise FileError("cannot be read")
    lines = text.split("\n")
    if not lines[-1]:
        lines.pop()
    lines = [re.sub(r"[ \t]*\r?$", "", line) for line in lines]
    return parse_srt(lines) if path.endswith(".srt") else parse_vtt(lines)


def blocks_of(lines, first=0):
    """Yields (index of the first line, lines) of every block."""
    block = []
    for index in range(first, len(lines) + 1):
        if index < len(lines) and lines[index]:
            block.append(lines[index])
        elif block:
            yield index - len(block), block
            block = []


def parse_srt(lines):
    cues = []
    for index, block in blocks_of(lines):
        if not re.fullmatch("[0-9]+", block[0]):
            raise not_understood(index + 1)
        cues.append(parse_cue(index, block, 1, SRT_TIMES))
    return cues


def parse_vtt(lines):
    if not lines or not re.fullmatch(r"WEBVTT(?:[ \t].*)?", lines[0]):
        raise not_understood(1)
    header_end = lines.index("") if "" in lines else len(lines)
    cues = []
    for index, block in blocks_of(lines, header_end):
        has_label = "-->" not in block[0]
        if has_label and re.split("[ \t]+", block[0].lstrip(" \t"))[0] in ("NOTE", "STYLE", "REGION"):
            continue
        cues.append(parse_cue(index, block, int(has_label), VTT_TIMES))
    return cues


def parse_cue(index, block, time_line, pattern):
    """The cue in a block, whose line number time_line (from 0) has the times."""
    if len(block) <= time_line:
        raise not_understood(index + len(block))
    match = pattern.fullmatch(block[time_line])
    if match:
        start, end = to_ms(*match.groups()[:4]), to_ms(*match.groups()[4:])
        if start <= end:
            return Cue(start, end, block[time_line + 1:])
    raise not_understood(index + time_line + 1)


def format_cues(cues, form):
    cues = sorted(cues, key=lambda cue: cue.start)
    separator = "," if form == "srt" else "."
    blocks = [] if form == "srt" else ["WEBVTT\n"]
    for number, cue in enumerate(cues, 1):
        lines = [str(number)] if form == "srt" else []
        lines.append("%s --> %s" % (format_time(cue.start, separator),
                                    format_time(cue.end, separator)))
        blocks.append("".join(line + "\n" for line in lines + cue.lines))
    return "\n".join(blocks)


def read_all(paths):
    """The cues of every file; FileError has a line for each that is not right."""
    contents, problems = [], []
    for path in paths:
        try:
            contents.append(read_cues(path))
        except FileError as error:
            problems.append("%s: %s" % (path, error))
    if problems:
        raise FileError("\n".join(problems))
    return contents


def write_all(files):
    """Writes (path, format, cues) and reports it."""
    for path, form, cues in files:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(format_cues(cues, form).encode("utf-8", "surrogateescape"))
        print("wrote %s (%d cues)" % (path, len(cues)))


# ------------------------------------------------------------ option values

def parse_time(text):
    match = TIME.fullmatch(text)
    require(match, "wrong time: " + text)
    hours, minutes, seconds, fraction = match.groups()
    # Only the first number may be any size; the others are 00 to 59.
    first, *others = [part for part in (hours, minutes, seconds) if part is not None]
    require(all(re.fullmatch("[0-5][0-9]", part) for part in others), "wrong time: " + text)
    return to_ms(hours, minutes, seconds, (fraction or "0").ljust(3, "0"))


def parse_offset(text):
    if text[:1] in ("+", "-"):
        time = parse_time(text[1:])
        return -time if text[0] == "-" else time
    return parse_time(text)


def parse_integer(text):
    require(re.fullmatch("[0-9]+", text), "wrong number: " + text)
    return int(text)


def parse_pair(text):
    old, _, new = text.partition("=")
    return parse_time(old), parse_time(new)


def parse_cut(text):
    time = parse_time(text)
    require(time > 0, "wrong time to cut at")
    return time


def one_of(choices):
    def parse(text):
        require(text in choices, "wrong value: " + text)
        return text
    return parse


def parse_folder(text):
    require(text, "empty folder name")
    return text


class Option:
    def __init__(self, parse=None, default=None, repeat=False):
        self.parse = parse  # None for an option without a value
        self.default = default
        self.repeat = repeat


OUT = {"--out": Option(parse_folder), "--to": Option(one_of(FORMATS))}
OUT_OR_IN_PLACE = {**OUT, "--in-place": Option()}


def parse_arguments(options, args):
    """Returns ({option: value}, files)."""
    given = {}  # option -> texts of its values
    files = []
    rest = iter(args)
    for arg in rest:
        if not arg.startswith("-"):
            files.append(arg)
            continue
        require(arg in options, "unknown option " + arg)
        value = next(rest, None) if options[arg].parse else ""
        require(value is not None, "no value for " + arg)
        given.setdefault(arg, []).append(value)
    values = {}
    for name, option in options.items():
        texts = given.get(name, [])
        if option.parse is None:
            values[name] = bool(texts)
        elif option.repeat:
            values[name] = [option.parse(text) for text in texts]
        else:
            values[name] = option.parse(texts[-1]) if texts else option.default
    return values, files


# ------------------------------------------------------------ paths

def format_of(path):
    require(path.endswith((".srt", ".vtt")), "wrong ending: " + path)
    return path[-3:]


def expand(files):
    """The paths of all FILEs, with folders replaced by the files in them."""
    require(files, "no FILE")
    paths = []
    for file in files:
        if os.path.isdir(file):
            folder = file.rstrip("/")
            try:
                names = sorted(os.listdir(file))
            except OSError:
                names = []
            paths += [folder + "/" + name for name in names if name.endswith((".srt", ".vtt"))
                      and not os.path.isdir(folder + "/" + name)]
        else:
            format_of(file)
            paths.append(file)
    return paths


def path_in(folder, name):
    return folder.rstrip("/") + "/" + name


def check_folder(folder):
    """A folder that is to be used or made must not have a file in its place."""
    while folder and not os.path.isdir(folder):
        require(not os.path.lexists(folder), "not a folder: " + folder)
        folder = os.path.dirname(folder)


def targets(options, paths):
    """(path, format) to write for each path that is read."""
    out, form = options["--out"], options["--to"]
    if options["--in-place"]:
        require(out is None and form is None, "--in-place excludes --out and --to")
        result = [(path, format_of(path)) for path in paths]
    else:
        require(out is not None, "--out or --in-place is needed")
        check_folder(out)
        result = []
        for path in paths:
            own = format_of(path)
            name = os.path.basename(path)[:-3] + (form or own)
            result.append((path_in(out, name), form or own))
    require(len({os.path.realpath(path) for path, _ in result}) == len(result),
            "two files with the same path")
    for path, _ in result:
        require(options["--in-place"] or not os.path.isdir(path), "a folder: " + path)
    return result


# ------------------------------------------------------------ commands

def problems_of(cue, before, options):
    """Yields (kind, detail) for a cue; before is the cue before it or None."""
    if before and cue.start < before.start:
        yield "order", ""
    elif before and cue.start < before.end:
        yield "overlap", "%d ms" % (before.end - cue.start)
    duration = cue.end - cue.start
    if duration < options["--min-time"]:
        yield "short", "%d ms" % duration
    lengths = [len(line) for line in cue.lines]
    if sum(lengths) * 1000 > options["--max-rate"] * duration:
        yield "fast", "%d characters in %d ms" % (sum(lengths), duration)
    if lengths and max(lengths) > options["--max-line"]:
        yield "long", "%d characters" % max(lengths)
    if not lengths:
        yield "empty", ""


def check(options, files):
    paths = expand(files)
    contents = read_all(paths)
    all_cues = all_problems = 0
    for path, cues in zip(paths, contents):
        count = 0
        for i, cue in enumerate(cues):
            for kind, detail in problems_of(cue, cues[i - 1] if i else None, options):
                if kind not in options["--ignore"]:
                    count += 1
                    print("%s: cue %d at %s: %s%s" % (path, i + 1, format_time(cue.start), kind,
                                                      detail and ", " + detail))
        print("%s: %d cues, %d problems" % (path, len(cues), count))
        all_cues += len(cues)
        all_problems += count
    print("total: %d files, %d cues, %d problems" % (len(paths), all_cues, all_problems))
    return 1 if all_problems else 0


def move(cue, new_time):
    """The cue with new times, or None if it is over before the film starts."""
    start, end = new_time(cue.start), new_time(cue.end)
    if start < 0 and end <= 0:
        return None
    return Cue(max(start, 0), end, cue.lines)


def move_files(options, files, new_time, chosen=lambda cue: True):
    paths = expand(files)
    places = targets(options, paths)
    results = []
    for (path, form), cues in zip(places, read_all(paths)):
        moved = [move(cue, new_time) if chosen(cue) else cue for cue in cues]
        results.append((path, form, [cue for cue in moved if cue]))
    write_all(results)
    return 0


def shift(options, files):
    offset, low, high = options["--by"], options["--from"], options["--until"]
    require(offset is not None, "--by is missing")

    def chosen(cue):
        return low <= cue.start and (high is None or cue.start < high)
    return move_files(options, files, lambda time: time + offset, chosen)


def stretch(options, files):
    require(len(options["--pair"]) == 2, "--pair is needed twice")
    (old1, new1), (old2, new2) = sorted(options["--pair"])
    require(old1 < old2 and new1 < new2, "wrong pairs")
    old_length, new_length = old2 - old1, new2 - new1

    def new_time(time):
        # new1 + (time - old1) * new_length / old_length, rounded half up
        return new1 + (2 * (time - old1) * new_length + old_length) // (2 * old_length)
    return move_files(options, files, new_time)


def join(options, files):
    output, lengths = options["--output"], options["--length"]
    require(output is not None, "--output is missing")
    form = format_of(output)
    require(not os.path.isdir(output), "--output is a folder")
    check_folder(os.path.dirname(output))
    require(len(files) >= 2, "join needs two or more FILEs")
    require(len(lengths) < len(files), "too many --length")
    for file in files:
        format_of(file)
    joined = []
    offset = 0
    for i, cues in enumerate(read_all(files)):
        joined += [Cue(cue.start + offset, cue.end + offset, cue.lines) for cue in cues]
        offset += lengths[i] if i < len(lengths) else max((cue.end for cue in cues), default=0)
    write_all([(output, form, joined)])
    return 0


def split(options, files):
    out = options["--out"]
    require(out is not None and options["--at"], "--out and --at are needed")
    require(len(files) == 1, "split needs one FILE")
    form = options["--to"] or format_of(files[0])
    stem = os.path.basename(files[0])[:-4]
    format_of(files[0])
    check_folder(out)
    cuts = sorted(set(options["--at"]))
    places = [path_in(out, "%s-%d.%s" % (stem, k, form)) for k in range(1, len(cuts) + 2)]
    require(not any(map(os.path.isdir, places)), "a folder has the name of a piece")
    cues, = read_all(files)
    pieces = []
    for place, low, high in zip(places, [0] + cuts, cuts + [None]):
        zero = 0 if options["--keep-times"] else low
        piece = []
        for cue in cues:
            if high is not None and cue.start >= high:
                continue
            if cue.end > low or cue.start == cue.end == low:
                end = cue.end if high is None else min(cue.end, high)
                piece.append(Cue(max(cue.start, low) - zero, end - zero, cue.lines))
        pieces.append((place, form, piece))
    write_all(pieces)
    return 0


COMMANDS = {
    "check": (check, {"--max-line": Option(parse_integer, 42),
                      "--max-rate": Option(parse_integer, 20),
                      "--min-time": Option(parse_integer, 500),
                      "--ignore": Option(one_of(KINDS), repeat=True)}),
    "shift": (shift, {"--by": Option(parse_offset), "--from": Option(parse_time, 0),
                      "--until": Option(parse_time), **OUT_OR_IN_PLACE}),
    "stretch": (stretch, {"--pair": Option(parse_pair, repeat=True), **OUT_OR_IN_PLACE}),
    "join": (join, {"--output": Option(str), "--length": Option(parse_time, repeat=True)}),
    "split": (split, {"--at": Option(parse_cut, repeat=True), "--keep-times": Option(), **OUT}),
}


def main(args):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        require(args and args[0] in COMMANDS, "unknown or missing COMMAND")
        command, options = COMMANDS[args[0]]
        return command(*parse_arguments(options, args[1:]))
    except UsageError as error:
        print("subtitles: %s" % error, file=sys.stderr)
        return 2
    except FileError as error:
        print(error)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
