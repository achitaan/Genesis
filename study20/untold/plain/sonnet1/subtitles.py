"""subtitles - the subtitle bench of a film club (see subtitles.txt)."""
import os
import re
import sys
from typing import NamedTuple

FORMATS = ("srt", "vtt")
KINDS = ("order", "overlap", "short", "fast", "long", "empty")
OUTPUT_OPTIONS = {"out": "value", "in-place": "flag", "to": "value"}
# command -> option -> "value", "flag" or "repeat"
OPTIONS = {
    "check": {"max-line": "value", "max-rate": "value", "min-time": "value", "ignore": "repeat"},
    "shift": dict(OUTPUT_OPTIONS, by="value", **{"from": "value", "until": "value"}),
    "stretch": dict(OUTPUT_OPTIONS, pair="repeat"),
    "join": {"output": "value", "length": "repeat"},
    "split": {"at": "repeat", "keep-times": "flag", "out": "value", "to": "value"},
}
TIME = re.compile(r"(?:(?:(?P<h>[0-9]+):(?P<hm>[0-5][0-9])|(?P<m>[0-9]+)):(?P<s2>[0-5][0-9])"
                  r"|(?P<s>[0-9]+))(?:[.,](?P<f>[0-9]{1,3}))?")
SRT_STAMP = r"([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})"
SRT_TIMES = re.compile(SRT_STAMP + " --> " + SRT_STAMP)
VTT_STAMP = r"(?:([0-9]{2,}):)?([0-5][0-9]):([0-5][0-9])\.([0-9]{3})"
VTT_TIMES = re.compile(VTT_STAMP + " --> " + VTT_STAMP + r"(?:[ \t].*)?")


class Usage(Exception):
    pass


class Faulty(Exception):
    """A subtitle file that breaks the rules; holds the line number."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


class Cue(NamedTuple):
    start: int  # ms
    end: int
    text: tuple


def require(condition, message="usage error"):
    if not condition:
        raise Usage(message)


# ---- reading and writing --------------------------------------------------

def to_ms(hours, minutes, seconds, ms):
    return ((int(hours or 0) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(ms)


def stamp(ms, mark=","):
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return "%02d:%02d:%02d%s%03d" % (hours, minutes, seconds, mark, ms)


def blocks(lines, first):
    """Runs of non-empty lines from index first, as (line number, lines)."""
    block, number = [], 0
    for index in range(first, len(lines)):
        if lines[index]:
            if not block:
                number = index + 1
            block.append(lines[index])
        elif block:
            yield number, block
            block = []
    if block:
        yield number, block


def cue_from(pattern, number, block, position):
    """The cue whose timing line is block[position]."""
    if len(block) <= position:
        raise Faulty(number + len(block) - 1)
    match = pattern.fullmatch(block[position])
    if not match:
        raise Faulty(number + position)
    parts = match.groups()
    start, end = to_ms(*parts[:4]), to_ms(*parts[4:8])
    if end < start:
        raise Faulty(number + position)
    return Cue(start, end, tuple(block[position + 1:]))


def parse(content, form):
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    lines = [(line[:-1] if line.endswith("\r") else line).rstrip(" \t") for line in lines]
    cues = []
    if form == "srt":
        for number, block in blocks(lines, 0):
            if not re.fullmatch(r"[0-9]+", block[0]):
                raise Faulty(number)
            cues.append(cue_from(SRT_TIMES, number, block, 1))
        return cues
    if not lines or not re.fullmatch(r"WEBVTT(?:[ \t].*)?", lines[0]):
        raise Faulty(1)
    body = 1
    while body < len(lines) and lines[body]:
        body += 1
    for number, block in blocks(lines, body):
        label = "-->" not in block[0]
        if label and re.split(r"[ \t]+", block[0].lstrip(" \t"))[0] in ("NOTE", "STYLE", "REGION"):
            continue
        cues.append(cue_from(VTT_TIMES, number, block, 1 if label else 0))
    return cues


def render(cues, form):
    cues = sorted(cues, key=lambda cue: cue.start)
    mark = "," if form == "srt" else "."
    pieces = []
    for number, cue in enumerate(cues, 1):
        lines = ["%s --> %s" % (stamp(cue.start, mark), stamp(cue.end, mark))] + list(cue.text)
        if form == "srt":
            lines.insert(0, str(number))
        pieces.append("".join(line + "\n" for line in lines))
    if form == "srt":
        return "\n".join(pieces)
    return "\n".join(["WEBVTT\n"] + pieces)


def format_of(path):
    return path[-3:]


def has_ending(path):
    return path.endswith((".srt", ".vtt"))


def load(paths):
    """The cues of every file, or None after printing what is wrong."""
    result, problems = [], []
    for path in paths:
        try:
            if os.path.exists(path) and not os.path.isfile(path):
                raise OSError("not a file")
            with open(path, "rb") as handle:
                content = handle.read().decode("utf-8", "surrogateescape")
            result.append(parse(content, format_of(path)))
        except (OSError, ValueError):
            problems.append("%s: cannot be read" % path)
        except Faulty as fault:
            problems.append("%s: line %d: not understood" % (path, fault.line))
    if problems:
        print("\n".join(problems))
        return None
    return result


def write(outputs):
    """outputs: [(path, cues)]; writes all and reports them."""
    for path, cues in outputs:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(render(cues, format_of(path)).encode("utf-8", "surrogateescape"))
    for path, cues in outputs:
        print("wrote %s (%d cues)" % (path, len(cues)))


# ---- command line ---------------------------------------------------------

def parse_command_line(argv):
    require(argv and argv[0] in OPTIONS, "unknown or missing command")
    command, files, options = argv[0], [], {}
    rest = iter(argv[1:])
    for argument in rest:
        if not argument.startswith("-"):
            files.append(argument)
            continue
        name = argument[2:]
        require(argument.startswith("--") and name in OPTIONS[command],
                "unknown option %s" % argument)
        kind = OPTIONS[command][name]
        if kind == "flag":
            options[name] = True
            continue
        value = next(rest, None)
        require(value is not None, "missing value for %s" % argument)
        if kind == "repeat":
            options.setdefault(name, []).append(value)
        else:
            options[name] = value
    require(files, "no FILE")
    return command, files, options


def time_value(text):
    match = TIME.fullmatch(text)
    require(match, "wrong TIME %r" % text)
    seconds = match["s2"] or match["s"]
    minutes = match["hm"] or match["m"] or 0
    return to_ms(match["h"], minutes, seconds, (match["f"] or "").ljust(3, "0"))


def integer(text):
    require(re.fullmatch(r"[0-9]+", text), "wrong INTEGER %r" % text)
    return int(text)


def expand(files):
    """Folders are replaced by their subtitle files."""
    paths = []
    for file in files:
        if os.path.isdir(file):
            try:
                names = sorted(os.listdir(file), key=os.fsencode)
            except OSError:
                paths.append(file)  # reported as unreadable
                continue
            folder = file.rstrip("/")
            paths += [folder + "/" + n for n in names
                      if has_ending(n) and os.path.isfile(folder + "/" + n)]
        else:
            require(has_ending(file), "wrong ending: %s" % file)
            paths.append(file)
    return paths


def check_folder(path):
    """path is a folder, or can be made one."""
    while path and not os.path.lexists(path):
        path = os.path.dirname(path.rstrip("/"))
    require(not path or os.path.isdir(path), "not a folder: %s" % path)


def check_targets(targets):
    seen = set()
    for target in targets:
        check_folder(os.path.dirname(target))
        require(not os.path.isdir(target), "a folder is in the way: %s" % target)
        real = os.path.realpath(target)
        require(real not in seen, "two files would be written to %s" % target)
        seen.add(real)


def output_name(path, options):
    name = os.path.basename(path)
    if "to" in options:
        name = name[:-3] + options["to"]
    return name


def check_output_options(options):
    require("to" not in options or options["to"] in FORMATS, "wrong FORMAT")
    if "out" in options:
        require(options["out"], "empty DIR")
        check_folder(options["out"])


def in_folder(folder, name):
    return folder.rstrip("/") + "/" + name


# ---- commands -------------------------------------------------------------

def problems_of(cue, previous, limits):
    """(kind, detail) of one cue, in the order of KINDS."""
    max_line, max_rate, min_time = limits
    if previous and cue.start < previous.start:
        yield "order", None
    elif previous and cue.start < previous.end:
        yield "overlap", "%d ms" % (previous.end - cue.start)
    duration = cue.end - cue.start
    if duration < min_time:
        yield "short", "%d ms" % duration
    characters = sum(map(len, cue.text))
    if characters and (duration == 0 or characters * 1000 > max_rate * duration):
        yield "fast", "%d characters in %d ms" % (characters, duration)
    longest = max(map(len, cue.text), default=0)
    if longest > max_line:
        yield "long", "%d characters" % longest
    if not cue.text:
        yield "empty", None


def command_check(files, options):
    limits = tuple(integer(options.get(name, default)) for name, default in
                   (("max-line", "42"), ("max-rate", "20"), ("min-time", "500")))
    ignored = set(options.get("ignore", []))
    require(ignored <= set(KINDS), "wrong KIND")
    paths = expand(files)
    loaded = load(paths)
    if loaded is None:
        return 3
    cue_total = problem_total = 0
    for path, cues in zip(paths, loaded):
        count, previous = 0, None
        for number, cue in enumerate(cues, 1):
            for kind, detail in problems_of(cue, previous, limits):
                if kind in ignored:
                    continue
                count += 1
                line = "%s: cue %d at %s: %s" % (path, number, stamp(cue.start), kind)
                print(line if detail is None else "%s, %s" % (line, detail))
            previous = cue
        print("%s: %d cues, %d problems" % (path, len(cues), count))
        cue_total += len(cues)
        problem_total += count
    print("total: %d files, %d cues, %d problems" % (len(paths), cue_total, problem_total))
    return 1 if problem_total else 0


def shifter(options):
    require("by" in options, "--by is needed")
    text = options["by"]
    sign = -1 if text.startswith("-") else 1
    offset = sign * time_value(text[1:] if text[:1] in ("+", "-") else text)
    begin = time_value(options["from"]) if "from" in options else 0
    until = time_value(options["until"]) if "until" in options else None

    def move(cue):
        if cue.start < begin or (until is not None and cue.start >= until):
            return cue
        return cue._replace(start=cue.start + offset, end=cue.end + offset)
    return move


def stretcher(options):
    pairs = options.get("pair", [])
    require(len(pairs) == 2, "--pair is needed twice")
    points = []
    for pair in pairs:
        old, equals, new = pair.partition("=")
        require(equals, "wrong pair")
        points.append((time_value(old), time_value(new)))
    (old1, new1), (old2, new2) = sorted(points)
    require(old1 < old2 and new1 < new2, "the pairs do not fit")
    span, stretched = old2 - old1, new2 - new1

    def place(time):
        return new1 + (2 * (time - old1) * stretched + span) // (2 * span)

    return lambda cue: cue._replace(start=place(cue.start), end=place(cue.end))


def not_before_zero(cues):
    for cue in cues:
        if cue.start >= 0:
            yield cue
        elif cue.end > 0:
            yield cue._replace(start=0)


def command_move(command, files, options):
    move = (shifter if command == "shift" else stretcher)(options)
    require(("out" in options) != ("in-place" in options),
            "exactly one of --out and --in-place is needed")
    require("to" not in options or "out" in options, "--to needs --out")
    check_output_options(options)
    paths = expand(files)
    if "out" in options:
        targets = [in_folder(options["out"], output_name(p, options)) for p in paths]
    else:
        targets = paths
    check_targets(targets)
    loaded = load(paths)
    if loaded is None:
        return 3
    write([(target, list(not_before_zero(map(move, cues))))
           for target, cues in zip(targets, loaded)])
    return 0


def command_join(files, options):
    output = options.get("output")
    require(output is not None, "--output is needed")
    require(len(files) >= 2, "two or more FILEs are needed")
    require(all(map(has_ending, files + [output])), "wrong ending")
    lengths = [time_value(t) for t in options.get("length", [])]
    require(len(lengths) < len(files), "too many --length")
    check_targets([output])
    loaded = load(files)
    if loaded is None:
        return 3
    joined, offset = [], 0
    for index, cues in enumerate(loaded):
        joined += [c._replace(start=c.start + offset, end=c.end + offset) for c in cues]
        offset += (lengths[index] if index < len(lengths)
                   else max((c.end for c in cues), default=0))
    write([(output, joined)])
    return 0


def piece(cues, begin, until, keep):
    """The cues between two cuts; until is None for the last piece."""
    base = 0 if keep else begin
    for cue in cues:
        starts_before = until is None or cue.start < until
        if starts_before and (cue.end > begin or (cue.start == cue.end and cue.start >= begin)):
            end = cue.end if until is None else min(cue.end, until)
            yield cue._replace(start=max(cue.start, begin) - base, end=end - base)


def command_split(files, options):
    cuts = [time_value(t) for t in options.get("at", [])]
    require(cuts and all(cuts), "--at is needed, above 0")
    require("out" in options, "--out is needed")
    require(len(files) == 1 and has_ending(files[0]), "one subtitle FILE is needed")
    check_output_options(options)
    edges = [0] + sorted(set(cuts)) + [None]
    name = output_name(files[0], options)
    targets = [in_folder(options["out"], "%s-%d%s" % (name[:-4], i, name[-4:]))
               for i in range(1, len(edges))]
    check_targets(targets)
    loaded = load(files)
    if loaded is None:
        return 3
    keep = options.get("keep-times", False)
    write([(target, list(piece(loaded[0], begin, until, keep)))
           for target, begin, until in zip(targets, edges, edges[1:])])
    return 0


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    try:
        command, files, options = parse_command_line(argv)
        if command == "check":
            return command_check(files, options)
        if command == "join":
            return command_join(files, options)
        if command == "split":
            return command_split(files, options)
        return command_move(command, files, options)
    except (Usage, OSError) as error:
        print("subtitles: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
