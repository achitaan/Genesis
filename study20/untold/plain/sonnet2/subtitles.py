#!/usr/bin/env python3
"""The subtitle bench of a film club: subtitles.py COMMAND [OPTION...] FILE..."""
import os
import re
import sys
from fractions import Fraction

TIME = re.compile(r"(?:([0-9]+)(?::([0-5][0-9]))?(?::([0-5][0-9]))?)(?:[.,]([0-9]{1,3}))?")
SRT_LINE = re.compile(r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3}) --> "
                      r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})")
VTT_STAMP = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
VTT_LINE = re.compile(VTT_STAMP + " --> " + VTT_STAMP + r"(?:[ \t].*)?")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
FORMATS = ("srt", "vtt")

# command -> options with a value, flags
OPTIONS = {
    "check": (("--max-line", "--max-rate", "--min-time", "--ignore"), ()),
    "shift": (("--by", "--from", "--until", "--out", "--to"), ("--in-place",)),
    "stretch": (("--pair", "--out", "--to"), ("--in-place",)),
    "join": (("--output", "--length"), ()),
    "split": (("--at", "--out", "--to"), ("--keep-times",)),
}
REPEATABLE = ("--ignore", "--pair", "--length", "--at")


class Usage(Exception):
    pass


class Faulty(Exception):
    """A file that is not right; line is None if it cannot be read."""

    def __init__(self, line=None):
        super().__init__(line)
        self.line = line


def require(condition, message="usage error"):
    if not condition:
        raise Usage(message)


def parse_time(text):
    """A TIME in milliseconds."""
    match = TIME.fullmatch(text)
    require(match, "bad time %s" % text)
    first, second, third, fraction = match.groups()
    seconds = int(first)
    for part in (second, third):
        if part is not None:
            seconds = seconds * 60 + int(part)
    return seconds * 1000 + int((fraction or "").ljust(3, "0"))


def parse_offset(text):
    sign = -1 if text.startswith("-") else 1
    return sign * parse_time(text[1:] if text[:1] in ("+", "-") else text)


def parse_integer(text):
    require(re.fullmatch(r"[0-9]+", text), "bad number %s" % text)
    return int(text)


def format_time(ms, mark):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return "%02d:%02d:%02d%s%03d" % (hours, minutes, seconds, mark, ms)


def milliseconds(hours, minutes, seconds, ms):
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(ms)


class Cue:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text

    def moved(self, start, end):
        return Cue(start, end, self.text)


def split_lines(content):
    pieces = content.split("\n")
    last = pieces.pop()
    lines = [p[:-1] if p.endswith("\r") else p for p in pieces]
    if last:
        lines.append(last)
    return [line.rstrip(" \t") for line in lines]


def blocks(lines, first):
    """(line number of its first line, lines) of every block from index first on."""
    block = []
    for index in range(first, len(lines)):
        if lines[index]:
            block.append(lines[index])
        elif block:
            yield index - len(block) + 1, block
            block = []
    if block:
        yield len(lines) - len(block) + 1, block


def timed_cue(pattern, number, block, at):
    """The cue whose timing line is block[at]."""
    if at >= len(block):
        raise Faulty(number + len(block) - 1)
    match = pattern.fullmatch(block[at])
    if not match:
        raise Faulty(number + at)
    groups = match.groups()
    start, end = milliseconds(*groups[:4]), milliseconds(*groups[4:8])
    if end < start:
        raise Faulty(number + at)
    return Cue(start, end, block[at + 1:])


def parse_srt(lines):
    cues = []
    for number, block in blocks(lines, 0):
        if not re.fullmatch(r"[0-9]+", block[0]):
            raise Faulty(number)
        cues.append(timed_cue(SRT_LINE, number, block, 1))
    return cues


def parse_vtt(lines):
    if not lines or not re.fullmatch(r"WEBVTT(?:[ \t].*)?", lines[0]):
        raise Faulty(1)
    header = 1
    while header < len(lines) and lines[header]:
        header += 1
    cues = []
    for number, block in blocks(lines, header):
        labelled = "-->" not in block[0]
        if labelled and block[0].split()[:1] in (["NOTE"], ["STYLE"], ["REGION"]):
            continue
        cues.append(timed_cue(VTT_LINE, number, block, 1 if labelled else 0))
    return cues


def format_of(path):
    return path[-3:] if path.endswith((".srt", ".vtt")) else None


def read_cues(path):
    try:
        with open(path, "rb") as handle:
            content = handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError):
        raise Faulty()
    parser = parse_srt if format_of(path) == "srt" else parse_vtt
    return parser(split_lines(content))


def render(cues, form):
    ordered = sorted(cues, key=lambda c: c.start)
    mark = "," if form == "srt" else "."
    chunks = []
    for number, cue in enumerate(ordered, 1):
        head = [str(number)] if form == "srt" else []
        head.append("%s --> %s" % (format_time(cue.start, mark), format_time(cue.end, mark)))
        chunks.append("".join(line + "\n" for line in head + cue.text))
    if form == "srt":
        return "\n".join(chunks)
    return "WEBVTT\n" + "".join("\n" + chunk for chunk in chunks)


class Arguments:
    def __init__(self, argv):
        require(argv and argv[0] in OPTIONS, "no or unknown command")
        self.command = argv[0]
        valued, flags = OPTIONS[self.command]
        self.options, self.files = {}, []
        rest = iter(argv[1:])
        for arg in rest:
            if not arg.startswith("-"):
                self.files.append(arg)
            elif arg in flags:
                self.options[arg] = True
            else:
                require(arg in valued, "unknown option %s" % arg)
                value = next(rest, None)
                require(value is not None, "missing value for %s" % arg)
                if arg in REPEATABLE:
                    self.options.setdefault(arg, []).append(value)
                else:
                    self.options[arg] = value
        require(self.files, "missing FILE")

    def get(self, name, default=None):
        return self.options.get(name, default)


def expand(files):
    """The paths meant by the FILEs of a command that allows folders.

    Returns (path, error); a folder that cannot be listed has an error.
    """
    paths = []
    for name in files:
        if os.path.isdir(name):
            base = name.rstrip("/")
            try:
                entries = sorted(os.listdir(name))
            except OSError:
                paths.append((name, Faulty()))
                continue
            for entry in entries:
                path = base + "/" + entry
                if format_of(entry) and os.path.isfile(path):
                    paths.append((path, None))
        else:
            require(format_of(name), "not a subtitle file: %s" % name)
            paths.append((name, None))
    return paths


def load(paths):
    """The cues of every (path, error); prints all faults and returns None if any."""
    result, faults = [], []
    for path, error in paths:
        try:
            if error:
                raise error
            result.append(read_cues(path))
        except Faulty as fault:
            if fault.line is None:
                faults.append("%s: cannot be read" % path)
            else:
                faults.append("%s: line %d: not understood" % (path, fault.line))
    if faults:
        print("\n".join(faults))
        return None
    return result


def check_folder(folder):
    """Refuses a folder to write into that exists and is not a folder."""
    require(folder != "", "empty folder name")
    path = folder
    while path and not os.path.lexists(path):
        path = os.path.dirname(path.rstrip("/"))
    require(not path or os.path.isdir(path), "not a folder: %s" % folder)


def write_all(outputs):
    """outputs: (path, format, cues)."""
    for path, form, cues in outputs:
        data = render(cues, form).encode("utf-8", "surrogateescape")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        print("wrote %s (%d cues)" % (path, len(cues)))


def check_command(args):
    max_line = parse_integer(args.get("--max-line", "42"))
    max_rate = parse_integer(args.get("--max-rate", "20"))
    min_time = parse_integer(args.get("--min-time", "500"))
    ignored = args.get("--ignore", [])
    require(all(kind in KINDS for kind in ignored), "unknown KIND")
    paths = expand(args.files)
    loaded = load(paths)
    if loaded is None:
        return 3
    total_cues = total_problems = 0
    for (path, _), cues in zip(paths, loaded):
        problems, previous = 0, None
        for number, cue in enumerate(cues, 1):
            found = []
            duration = cue.end - cue.start
            if previous and cue.start < previous.start:
                found.append(("order", None))
            elif previous and cue.start < previous.end:
                found.append(("overlap", "%d ms" % (previous.end - cue.start)))
            if duration < min_time:
                found.append(("short", "%d ms" % duration))
            characters = sum(map(len, cue.text))
            if characters * 1000 > max_rate * duration or (duration == 0 and characters):
                found.append(("fast", "%d characters in %d ms" % (characters, duration)))
            longest = max(map(len, cue.text), default=0)
            if longest > max_line:
                found.append(("long", "%d characters" % longest))
            if not cue.text:
                found.append(("empty", None))
            for kind, detail in found:
                if kind not in ignored:
                    problems += 1
                    print("%s: cue %d at %s: %s%s" % (path, number, format_time(cue.start, ","),
                                                     kind, ", " + detail if detail else ""))
            previous = cue
        print("%s: %d cues, %d problems" % (path, len(cues), problems))
        total_cues += len(cues)
        total_problems += problems
    print("total: %d files, %d cues, %d problems" % (len(paths), total_cues, total_problems))
    return 1 if total_problems else 0


def retime(args, transform):
    """shift and stretch: transform(cue) gives the new (start, end)."""
    out, in_place, to = args.get("--out"), args.get("--in-place"), args.get("--to")
    require((out is None) != (in_place is None), "exactly one of --out and --in-place")
    require(to is None or (out is not None and to in FORMATS), "bad --to")
    paths = expand(args.files)
    targets = []
    if out is not None:
        check_folder(out)
    for path, _ in paths:
        if out is None:
            targets.append(path)
            continue
        name = os.path.basename(path)
        if to:
            name = name[:-3] + to
        targets.append((out.rstrip("/") or ("" if out.startswith("/") else out)) + "/" + name)
    require(len({os.path.realpath(t) for t in targets}) == len(targets),
            "two files would be written to the same path")
    require(out is None or not any(os.path.isdir(t) for t in targets), "a folder is in the way")
    loaded = load(paths)
    if loaded is None:
        return 3
    outputs = []
    for target, cues in zip(targets, loaded):
        moved = []
        for cue in cues:
            start, end = transform(cue)
            if start < 0:
                if end <= 0:
                    continue
                start = 0
            moved.append(cue.moved(start, end))
        outputs.append((target, format_of(target), moved))
    write_all(outputs)
    return 0


def shift_command(args):
    require("--by" in args.options, "--by is needed")
    offset = parse_offset(args.get("--by"))
    low = parse_time(args.get("--from")) if "--from" in args.options else None
    high = parse_time(args.get("--until")) if "--until" in args.options else None

    def transform(cue):
        if (low is None or cue.start >= low) and (high is None or cue.start < high):
            return cue.start + offset, cue.end + offset
        return cue.start, cue.end

    return retime(args, transform)


def stretch_command(args):
    pairs = args.get("--pair", [])
    require(len(pairs) == 2, "--pair is needed exactly twice")
    points = []
    for pair in pairs:
        old, equals, new = pair.partition("=")
        require(equals, "bad --pair")
        points.append((parse_time(old), parse_time(new)))
    (old1, new1), (old2, new2) = sorted(points)
    require(old1 < old2 and new1 < new2, "the pairs do not fit")
    factor = Fraction(new2 - new1, old2 - old1)

    def moved(time):
        exact = new1 + (time - old1) * factor
        return (2 * exact.numerator + exact.denominator) // (2 * exact.denominator)

    return retime(args, lambda cue: (moved(cue.start), moved(cue.end)))


def join_command(args):
    output = args.get("--output")
    require(output is not None, "--output is needed")
    require(len(args.files) >= 2, "join needs two or more FILEs")
    lengths = [parse_time(t) for t in args.get("--length", [])]
    require(len(lengths) < len(args.files), "too many --length")
    require(format_of(output) and all(map(format_of, args.files)), "bad file name")
    require(not os.path.isdir(output), "--output is a folder")
    check_folder(os.path.dirname(output) or ".")
    loaded = load([(path, None) for path in args.files])
    if loaded is None:
        return 3
    joined, offset = [], 0
    for index, cues in enumerate(loaded):
        joined += [c.moved(c.start + offset, c.end + offset) for c in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((c.end for c in cues), default=0)
    write_all([(output, format_of(output), joined)])
    return 0


def split_command(args):
    out, to = args.get("--out"), args.get("--to")
    require(out is not None and "--at" in args.options, "--out and --at are needed")
    require(to is None or to in FORMATS, "bad --to")
    cuts = sorted({parse_time(t) for t in args.get("--at")})
    require(cuts[0] > 0, "--at must be above 0")
    require(len(args.files) == 1 and format_of(args.files[0]), "split needs one subtitle file")
    check_folder(out)
    path = args.files[0]
    name = os.path.basename(path)
    form = to or format_of(path)
    folder = out.rstrip("/") or ("" if out.startswith("/") else out)
    targets = ["%s/%s-%d.%s" % (folder, name[:-4], n, form) for n in range(1, len(cuts) + 2)]
    require(not any(os.path.isdir(t) for t in targets), "a folder is in the way")
    loaded = load([(path, None)])
    if loaded is None:
        return 3
    keep = args.get("--keep-times")
    outputs = []
    for target, low, high in zip(targets, [0] + cuts, cuts + [float("inf")]):
        base = 0 if keep else low
        piece = []
        for cue in loaded[0]:
            overlaps = cue.start < high and cue.end > low
            instant = cue.start == cue.end and low <= cue.start < high
            if overlaps or instant:
                piece.append(cue.moved(max(cue.start, low) - base, min(cue.end, high) - base))
        outputs.append((target, form, piece))
    write_all(outputs)
    return 0


COMMANDS = {"check": check_command, "shift": shift_command, "stretch": stretch_command,
            "join": join_command, "split": split_command}


def main(argv):
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        args = Arguments(argv)
        return COMMANDS[args.command](args)
    except (Usage, ValueError) as error:
        print("subtitles: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
