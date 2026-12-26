#!/usr/bin/env python3
"""subtitles: the subtitle bench of a film club (see subtitles.txt)."""
import collections
import os
import re
import sys

Cue = collections.namedtuple("Cue", "start end text")  # times in ms

FORMATS = ("srt", "vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
TIME = re.compile(r"([0-9]+)((?::[0-5][0-9]){0,2})(?:[.,]([0-9]{1,3}))?\Z")
SRT_STAMP = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
VTT_STAMP = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
SRT_TIMING = re.compile(SRT_STAMP + " --> " + SRT_STAMP + r"\Z")
VTT_TIMING = re.compile(VTT_STAMP + " --> " + VTT_STAMP + r"(?:[ \t].*)?\Z", re.DOTALL)

# command -> (options with a value, flags)
COMMANDS = {
    "check": (("--max-line", "--max-rate", "--min-time", "--ignore"), ()),
    "shift": (("--by", "--from", "--until", "--out", "--to"), ("--in-place",)),
    "stretch": (("--pair", "--out", "--to"), ("--in-place",)),
    "join": (("--output", "--length"), ()),
    "split": (("--at", "--out", "--to"), ("--keep-times",)),
}
REPEATABLE = ("--ignore", "--pair", "--length", "--at")


class UsageError(Exception):
    pass


class Faulty(Exception):
    """A subtitle file is not right; the argument describes how."""


def require(truth, message="wrong value"):
    if not truth:
        raise UsageError(message)


# ---- values on the command line ----

def parse_time(text):
    match = TIME.match(text)
    require(match, "not a TIME: %s" % text)
    first, rest, fraction = match.groups()
    seconds = int(first)
    for part in rest.split(":")[1:]:
        seconds = seconds * 60 + int(part)
    return seconds * 1000 + int((fraction or "").ljust(3, "0"))


def parse_offset(text):
    sign = -1 if text.startswith("-") else 1
    if text[:1] in ("+", "-"):
        text = text[1:]
    return sign * parse_time(text)


def parse_integer(text):
    require(re.match(r"[0-9]+\Z", text), "not an INTEGER: %s" % text)
    return int(text)


def parse_pairs(texts):
    require(len(texts) == 2, "--pair is needed twice")
    pairs = []
    for text in texts:
        old, equals, new = text.partition("=")
        require(equals, "not a pair")
        pairs.append((parse_time(old), parse_time(new)))
    pairs.sort()
    require(pairs[0][0] < pairs[1][0] and pairs[0][1] < pairs[1][1], "bad pairs")
    return pairs


def parse_command_line(argv):
    require(argv and argv[0] in COMMANDS, "unknown or missing command")
    command = argv[0]
    valued, flags = COMMANDS[command]
    options, files = {}, []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("-"):
            files.append(arg)
        elif arg in flags:
            options[arg] = True
        else:
            require(arg in valued, "unknown option %s" % arg)
            value = next(rest, None)
            require(value is not None, "missing value for %s" % arg)
            if arg in REPEATABLE:
                options.setdefault(arg, []).append(value)
            else:
                options[arg] = value
    require(files, "no FILE")
    return command, options, files


def ending(path):
    for extension in FORMATS:
        if path.endswith("." + extension):
            return extension
    return None


def check_folder(path):
    """DIR may be made: nothing on the way to it is something else."""
    require(path, "empty DIR")
    while path and not os.path.exists(path):
        require(not os.path.islink(path), "not a folder")
        path = os.path.dirname(path.rstrip("/"))
    require(not path or os.path.isdir(path), "%s is not a folder" % path)


def expand(files):
    """The paths the FILEs stand for; None marks a folder that cannot be listed."""
    paths = []
    for name in files:
        if os.path.isdir(name):
            prefix = name.rstrip("/")
            try:
                for entry in sorted(os.listdir(name)):
                    full = prefix + "/" + entry
                    if ending(entry) and not os.path.isdir(full):
                        paths.append((full, True))
            except OSError:
                paths.append((name, False))
        else:
            require(ending(name), "not .srt or .vtt: %s" % name)
            paths.append((name, True))
    return paths


# ---- reading and writing subtitle files ----

def stamp_value(hours, minutes, seconds, millis):
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis)


def split_blocks(lines, first):
    """Yields (line number, lines) for each block from index `first` on."""
    block, start = [], 0
    for index in range(first, len(lines)):
        if lines[index]:
            if not block:
                start = index + 1
            block.append(lines[index])
        elif block:
            yield start, block
            block = []
    if block:
        yield start, block


def read_cue(pattern, timing_at, number, block):
    """The cue of a block whose timing line has index timing_at."""
    if len(block) <= timing_at:
        raise Faulty(number + len(block) - 1)
    match = pattern.match(block[timing_at])
    if not match:
        raise Faulty(number + timing_at)
    groups = match.groups()
    start, end = stamp_value(*groups[:4]), stamp_value(*groups[4:])
    if end < start:
        raise Faulty(number + timing_at)
    return Cue(start, end, tuple(block[timing_at + 1:]))


def parse_subtitles(content, kind):
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    lines = [(line[:-1] if line.endswith("\r") else line).rstrip(" \t") for line in lines]
    cues = []
    if kind == "srt":
        for number, block in split_blocks(lines, 0):
            if not re.match(r"[0-9]+\Z", block[0]):
                raise Faulty(number)
            cues.append(read_cue(SRT_TIMING, 1, number, block))
        return cues
    if not lines or not re.match(r"WEBVTT(?:[ \t]|\Z)", lines[0]):
        raise Faulty(1)
    body = lines.index("") if "" in lines else len(lines)
    for number, block in split_blocks(lines, body):
        labelled = "-->" not in block[0]
        if labelled and block[0].split()[:1] in (["NOTE"], ["STYLE"], ["REGION"]):
            continue
        cues.append(read_cue(VTT_TIMING, 1 if labelled else 0, number, block))
    return cues


def load(paths):
    """The cues of every file, or prints what is wrong and returns None."""
    loaded, faults = [], []
    for path, listable in paths:
        try:
            if not listable or not os.path.isfile(path):
                raise OSError()
            with open(path, "rb") as handle:
                content = handle.read().decode("utf-8", "surrogateescape")
            loaded.append((path, parse_subtitles(content, ending(path))))
        except (OSError, ValueError):
            faults.append("%s: cannot be read" % path)
        except Faulty as fault:
            faults.append("%s: line %d: not understood" % (path, fault.args[0]))
    if faults:
        print("\n".join(faults))
        return None
    return loaded


def stamp(ms, mark):
    seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return "%02d:%02d:%02d%s%03d" % (hours, minutes, seconds, mark, millis)


def render(cues, kind):
    mark = "," if kind == "srt" else "."
    blocks = []
    for number, cue in enumerate(sorted(cues, key=lambda c: c.start), 1):
        lines = ["%s --> %s" % (stamp(cue.start, mark), stamp(cue.end, mark))]
        if kind == "srt":
            lines.insert(0, str(number))
        lines.extend(cue.text)
        blocks.append("".join(line + "\n" for line in lines))
    if kind == "srt":
        return "\n".join(blocks)
    return "WEBVTT\n" + "".join("\n" + block for block in blocks)


def write_all(outputs):
    """outputs: a list of (path, cues)."""
    for path, _ in outputs:
        require(not os.path.isdir(path), "%s is a folder" % path)
    for path, cues in outputs:
        data = render(cues, ending(path)).encode("utf-8", "surrogateescape")
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(data)
        except OSError as error:
            raise UsageError("cannot write %s: %s" % (path, error))
        print("wrote %s (%d cues)" % (path, len(cues)))


def renamed(path, kind):
    """The file name of path, ending in kind if that is given."""
    name = os.path.basename(path)
    if kind:
        name = name[:-3] + kind
    return name


# ---- the commands ----

def command_check(options, files):
    limits = {name: parse_integer(options.get("--" + name, default))
              for name, default in
              (("max-line", "42"), ("max-rate", "20"), ("min-time", "500"))}
    ignored = set(options.get("--ignore", []))
    require(ignored <= set(KINDS), "unknown KIND")
    loaded = load(expand(files))
    if loaded is None:
        return 3
    total_cues = total_problems = 0
    for path, cues in loaded:
        problems = 0
        previous = None
        for number, cue in enumerate(cues, 1):
            found = []
            duration = cue.end - cue.start
            if previous and cue.start < previous.start:
                found.append(("order", None))
            elif previous and cue.start < previous.end:
                found.append(("overlap", "%d ms" % (previous.end - cue.start)))
            if duration < limits["min-time"]:
                found.append(("short", "%d ms" % duration))
            characters = sum(len(line) for line in cue.text)
            if characters * 1000 > limits["max-rate"] * duration or (not duration and characters):
                found.append(("fast", "%d characters in %d ms" % (characters, duration)))
            longest = max((len(line) for line in cue.text), default=0)
            if longest > limits["max-line"]:
                found.append(("long", "%d characters" % longest))
            if not cue.text:
                found.append(("empty", None))
            for kind, detail in found:
                if kind not in ignored:
                    problems += 1
                    print("%s: cue %d at %s: %s%s" % (
                        path, number, stamp(cue.start, ","), kind,
                        ", " + detail if detail else ""))
            previous = cue
        print("%s: %d cues, %d problems" % (path, len(cues), problems))
        total_cues += len(cues)
        total_problems += problems
    print("total: %d files, %d cues, %d problems" % (len(loaded), total_cues, total_problems))
    return 1 if total_problems else 0


def moved(cue, start, end):
    """The cue at its new times, or None if it is dropped."""
    if start < 0:
        if end <= 0:
            return None
        start = 0
    return Cue(start, end, cue.text)


def command_move(command, options, files):
    """shift and stretch."""
    if command == "shift":
        require("--by" in options, "--by is missing")
        offset = parse_offset(options["--by"])
        low = parse_time(options["--from"]) if "--from" in options else None
        high = parse_time(options["--until"]) if "--until" in options else None

        def change(cue):
            if (low is not None and cue.start < low) or (high is not None and cue.start >= high):
                return cue
            return moved(cue, cue.start + offset, cue.end + offset)
    else:
        (old1, new1), (old2, new2) = parse_pairs(options.get("--pair", []))
        span = old2 - old1

        def fit(time):
            exact = new1 * span + (time - old1) * (new2 - new1)  # times span
            return (2 * exact + span) // (2 * span)

        def change(cue):
            return moved(cue, fit(cue.start), fit(cue.end))

    folder, kind = options.get("--out"), options.get("--to")
    require((folder is not None) != ("--in-place" in options),
            "give one of --out and --in-place")
    if kind is not None:
        require(kind in FORMATS and folder is not None, "bad --to")
    paths = expand(files)
    if folder is None:
        targets = [path for path, _ in paths]
        keys = [os.path.realpath(path) for path in targets]
    else:
        check_folder(folder)
        targets = [folder.rstrip("/") + "/" + renamed(path, kind) for path, _ in paths]
        # a folder that cannot be listed is reported, not compared
        keys = [t for t, (_, listable) in zip(targets, paths) if listable]
    require(len(set(keys)) == len(keys), "two files with the same PATH")
    loaded = load(paths)
    if loaded is None:
        return 3
    outputs = []
    for target, (_, cues) in zip(targets, loaded):
        changed = [change(cue) for cue in cues]
        outputs.append((target, [c for c in changed if c is not None]))
    write_all(outputs)
    return 0


def command_join(options, files):
    output = options.get("--output")
    require(output is not None, "--output is missing")
    require(ending(output), "bad --output ending")
    require(not os.path.isdir(output), "--output is a folder")
    check_folder(os.path.dirname(output) or ".")
    lengths = [parse_time(t) for t in options.get("--length", [])]
    require(len(files) >= 2, "join needs two or more files")
    require(len(lengths) < len(files), "too many --length")
    require(all(ending(f) for f in files), "not .srt or .vtt")
    loaded = load([(f, True) for f in files])
    if loaded is None:
        return 3
    joined = []
    offset = 0
    for index, (_, cues) in enumerate(loaded):
        joined += [Cue(c.start + offset, c.end + offset, c.text) for c in cues]
        if index < len(lengths):
            offset += lengths[index]
        else:
            offset += max((c.end for c in cues), default=0)
    write_all([(output, joined)])
    return 0


def command_split(options, files):
    require("--at" in options and "--out" in options, "--at or --out is missing")
    cuts = sorted({parse_time(t) for t in options["--at"]})
    require(cuts[0] > 0, "--at must be above 0")
    folder, kind = options["--out"], options.get("--to")
    require(kind is None or kind in FORMATS, "bad --to")
    require(len(files) == 1, "split takes one file")
    require(ending(files[0]), "not .srt or .vtt")
    check_folder(folder)
    loaded = load([(files[0], True)])
    if loaded is None:
        return 3
    cues = loaded[0][1]
    name = renamed(files[0], kind)
    stem, extension = name[:-4], name[-4:]
    outputs = []
    bounds = [0] + cuts + [float("inf")]  # the last piece has no end
    for number, (begin, end) in enumerate(zip(bounds, bounds[1:]), 1):
        shift = 0 if "--keep-times" in options else begin
        piece = [Cue(max(c.start, begin) - shift, min(c.end, end) - shift, c.text)
                 for c in cues
                 if (c.start < end and c.end > begin)
                 or (c.start == c.end and begin <= c.start < end)]
        outputs.append(("%s/%s-%d%s" % (folder.rstrip("/"), stem, number, extension), piece))
    write_all(outputs)
    return 0


def run(argv):
    command, options, files = parse_command_line(argv)
    if command == "check":
        return command_check(options, files)
    if command == "join":
        return command_join(options, files)
    if command == "split":
        return command_split(options, files)
    return command_move(command, options, files)


def main():
    sys.stdout.reconfigure(errors="surrogateescape")
    try:
        return run(sys.argv[1:])
    except UsageError as error:
        print("subtitles: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.exit(main())
