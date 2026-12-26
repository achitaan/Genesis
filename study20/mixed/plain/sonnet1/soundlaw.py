"""Derive words by sound laws. Usage: python3 soundlaw.py [-t] RULES [WORDS]"""

import re
import string
import sys

BLANKS = re.compile(r"[ \t]+")
NAME = r"[A-Za-z0-9-]+"
RULE_LINE = re.compile(
    r"rule[ \t]+(%s)([ \t]+repeat)?[ \t]*:(.*)" % NAME, re.DOTALL)
LETTERS = re.compile(r"[a-z]+")
TOKEN = re.compile(r"[ \t]+|[a-z]+|[A-Z]|\)\*|[>/!_,()#@0]")
REPEAT_LIMIT = 20


class Fault(Exception):
    pass


def require(condition):
    if not condition:
        raise Fault


def blank_split(text):
    return [part for part in BLANKS.split(text) if part]


class Sounds:
    def __init__(self):
        self.long = set()
        self.longest = 1

    def declare(self, sound):
        require(len(sound) >= 2 and LETTERS.fullmatch(sound))
        self.long.add(sound)
        self.longest = max(self.longest, len(sound))

    def known(self, text):
        return (len(text) == 1 and "a" <= text <= "z") or text in self.long

    def split(self, letters):
        result = []
        at = 0
        while at < len(letters):
            size = min(self.longest, len(letters) - at)
            while size > 1 and letters[at:at + size] not in self.long:
                size -= 1
            result.append(letters[at:at + size])
            at += size
        return result


# Patterns. An item is ("sound", s), ("class", members) or, in places only,
# ("maybe", items) and ("many", items).

def fits(item, sound):
    if item[0] == "sound":
        return sound == item[1]
    return sound in item[1]


def reach(items, sounds, starts, step):
    """Positions reachable from starts by matching items.

    step is 1 to read rightwards from a position, -1 to read leftwards
    (then items are given nearest first).
    """
    positions = starts
    for item in items:
        kind = item[0]
        if kind == "maybe":
            positions = positions | reach(item[1], sounds, positions, step)
        elif kind == "many":
            found = set(positions)
            fresh = positions
            while fresh:
                fresh = reach(item[1], sounds, fresh, step) - found
                found |= fresh
            positions = found
        else:
            following = set()
            for position in positions:
                index = position if step == 1 else position - 1
                if 0 <= index < len(sounds) and fits(item, sounds[index]):
                    following.add(position + step)
            positions = following
        if not positions:
            break
    return positions


class Place:
    def __init__(self, left, right):
        self.at_start = bool(left) and left[0] == ("edge",)
        self.at_end = bool(right) and right[-1] == ("edge",)
        if self.at_start:
            left = left[1:]
        if self.at_end:
            right = right[:-1]
        require(("edge",) not in left and ("edge",) not in right)
        self.left = [
            (item[0], item[1][::-1]) if item[0] in ("maybe", "many") else item
            for item in reversed(left)]
        self.right = right

    def fits(self, sounds, start, end):
        found = reach(self.left, sounds, {start}, -1)
        if not found or (self.at_start and 0 not in found):
            return False
        found = reach(self.right, sounds, {end}, 1)
        return bool(found) and (not self.at_end or len(sounds) in found)


class Rule:
    def __init__(self, name, repeat):
        self.name = name
        self.repeat = repeat
        self.target = []      # sounds and classes; empty to insert
        self.result = []      # ("sound", s), ("same",) or ("class", members)
        self.places = None    # list of Place, or None without "/"
        self.exceptions = []
        self.count = 0

    def matches(self, sounds, at):
        end = at + len(self.target)
        if end > len(sounds):
            return False
        if not all(fits(item, sounds[at + i])
                   for i, item in enumerate(self.target)):
            return False
        if self.places is not None and not any(
                p.fits(sounds, at, end) for p in self.places):
            return False
        return not any(p.fits(sounds, at, end) for p in self.exceptions)

    def replacement(self, matched):
        numbers = iter([item[1].index(sound)
                        for item, sound in zip(self.target, matched)
                        if item[0] == "class"])
        output = []
        for item in self.result:
            if item[0] == "sound":
                output.append(item[1])
            elif item[0] == "same":
                output.extend(matched)
            else:
                output.append(item[1][next(numbers)])
        return output

    def apply_once(self, sounds):
        output = []
        if not self.target:
            for gap in range(len(sounds) + 1):
                if self.matches(sounds, gap):
                    output.extend(self.replacement([]))
                if gap < len(sounds):
                    output.append(sounds[gap])
            return "".join(output)
        at = 0
        while at < len(sounds):
            if self.matches(sounds, at):
                end = at + len(self.target)
                output.extend(self.replacement(sounds[at:end]))
                at = end
            else:
                output.append(sounds[at])
                at += 1
        return "".join(output)

    def apply(self, word, inventory):
        for _ in range(REPEAT_LIMIT if self.repeat else 1):
            changed = self.apply_once(inventory.split(word))
            if changed == word:
                break
            word = changed
        return word


class Laws:
    def __init__(self):
        self.sounds = Sounds()
        self.classes = {}
        self.steps = []  # Rule objects and stage names, in order
        self.stage_names = []
        self.rule_names = set()
        self.sounds_closed = False

    def read_line(self, line):
        words = blank_split(line)
        keyword = words[0]
        if keyword == "sounds":
            require(not self.sounds_closed and len(words) > 1)
            for sound in words[1:]:
                self.sounds.declare(sound)
        elif keyword == "class":
            self.sounds_closed = True
            self.read_class(words[1:])
        elif keyword == "stage":
            require(len(words) == 2 and re.fullmatch(NAME, words[1]))
            require(words[1] not in self.stage_names)
            self.stage_names.append(words[1])
            self.steps.append(words[1])
        elif keyword == "rule":
            self.sounds_closed = True
            self.read_rule(line)
        else:
            raise Fault

    def read_class(self, words):
        require(len(words) >= 3 and words[1] == "=")
        name = words[0]
        require(len(name) == 1 and name in string.ascii_uppercase)
        require(name not in self.classes)
        members = []
        for word in words[2:]:
            if word in self.classes:
                members.extend(self.classes[word])
            else:
                require(self.sounds.known(word))
                members.append(word)
        require(len(set(members)) == len(members))
        self.classes[name] = members

    def read_rule(self, line):
        match = RULE_LINE.fullmatch(line)
        require(match)
        name = match.group(1)
        require(name not in self.rule_names)
        rule = Rule(name, bool(match.group(2)))
        self.read_change(rule, self.tokens(match.group(3)))
        self.rule_names.add(name)
        self.steps.append(rule)

    def tokens(self, text):
        """Tokens of a change; runs of letters are split into sounds."""
        result = []
        at = 0
        while at < len(text):
            match = TOKEN.match(text, at)
            require(match)
            at = match.end()
            token = match.group()
            if LETTERS.fullmatch(token):
                result.extend(("sound", s) for s in self.sounds.split(token))
            elif "A" <= token <= "Z":
                require(token in self.classes)
                result.append(("class", self.classes[token]))
            elif token.strip(" \t"):
                result.append(token)
        return result

    def read_change(self, rule, tokens):
        require(tokens.count(">") == 1)
        arrow = tokens.index(">")
        target, rest = tokens[:arrow], tokens[arrow + 1:]
        end = next((i for i, t in enumerate(rest) if t in ("/", "!")),
                   len(rest))
        result, rest = rest[:end], rest[end:]

        require(target and result)
        if target != ["0"]:
            require(all(isinstance(t, tuple) for t in target))
            rule.target = target
        if result != ["0"]:
            for token in result:
                require(isinstance(token, tuple) or token == "@")
                rule.result.append(("same",) if token == "@" else token)
        classes = [t[1] for t in rule.target if t[0] == "class"]
        given = [t[1] for t in rule.result if t[0] == "class"]
        require(len(given) <= len(classes))
        require(all(len(a) == len(b) for a, b in zip(classes, given)))

        if rest and rest[0] == "/":
            end = rest.index("!") if "!" in rest else len(rest)
            rule.places = self.read_places(rest[1:end])
            rest = rest[end:]
        if rest:
            require(rest[0] == "!")
            rule.exceptions = self.read_places(rest[1:])
        if not rule.target:
            require(rule.places is not None)
            require(all(t[0] == "sound" for t in rule.result))

    def read_places(self, tokens):
        places = []
        sides = [[]]
        group = None
        for token in tokens + [","]:
            if isinstance(token, tuple):
                (sides[-1] if group is None else group).append(token)
            elif token == "(":
                require(group is None)
                group = []
            elif token in (")", ")*"):
                require(group)
                sides[-1].append(("maybe" if token == ")" else "many", group))
                group = None
            elif token == "#":
                require(group is None)
                sides[-1].append(("edge",))
            elif token == "_":
                require(group is None)
                sides.append([])
            elif token == ",":
                require(group is None and len(sides) == 2)
                left, right = sides
                # An edge may only be outermost.
                require(("edge",) not in left[1:])
                require(("edge",) not in right[:-1])
                places.append(Place(left, right))
                sides = [[]]
            else:
                raise Fault
        return places


class Word:
    def __init__(self, parts):
        require(LETTERS.fullmatch(parts[0]))
        self.text = parts[0]
        self.attested = None
        rest = parts[1:]
        if rest and rest[0] == "=":
            require(len(rest) >= 2 and LETTERS.fullmatch(rest[1]))
            self.attested = rest[1]
            rest = rest[2:]
        self.gloss = " ".join(rest)


def distance(first, second):
    row = list(range(len(second) + 1))
    for i, a in enumerate(first, 1):
        previous, row[0] = row[0], i
        for j, b in enumerate(second, 1):
            previous, row[j] = row[j], min(
                row[j] + 1, row[j - 1] + 1, previous + (a != b))
    return row[-1]


def shown(form):
    return form or "-"


def derive(laws, words, trace):
    lines = [" > ".join(["Word"] + laws.stage_names + ["Result"])]
    cache = {}
    origins = {}  # result -> words, both in order of first occurrence
    order = []    # (first line of word, result), to order the merged results
    changed = attested = correct = 0
    rules = [s for s in laws.steps if isinstance(s, Rule)]
    for word in words:
        if word.text not in cache:
            form = word.text
            forms = [form]
            history = []
            for step in laws.steps:
                if not isinstance(step, Rule):
                    forms.append(form)
                    continue
                after = step.apply(form, laws.sounds)
                if after != form:
                    history.append((step, form, after))
                    form = after
            forms.append(form)
            cache[word.text] = (forms, history)
        forms, history = cache[word.text]
        result = forms[-1]
        line = " > ".join(map(shown, forms))
        changed += result != word.text
        if word.attested is not None:
            attested += 1
            if result == word.attested:
                correct += 1
                line += " = ok"
            else:
                line += " = %s off by %d" % (word.attested, distance(
                    laws.sounds.split(result),
                    laws.sounds.split(word.attested)))
        if word.gloss:
            line += " '%s'" % word.gloss
        lines.append(line)
        for rule, before, after in history:
            rule.count += 1
            if trace:
                lines.append("    %s: %s > %s"
                             % (rule.name, shown(before), shown(after)))
        origins.setdefault(result, {})[word.text] = True

    lines += ["", "Rules"]
    lines += ["%s: %d" % (rule.name, rule.count) for rule in rules]
    merged = ["%s: %s" % (shown(result), ", ".join(sources))
              for result, sources in origins.items() if len(sources) > 1]
    if merged:
        lines += ["", "Merged"] + merged
    lines += ["", "Total: %d words, %d changed, %d attested, %d ok"
              % (len(words), changed, attested, correct)]
    return lines


def file_lines(data):
    lines = data.decode("utf-8", "surrogateescape").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def emit(lines):
    text = "".join(line + "\n" for line in lines)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def main(argv):
    trace = bool(argv) and argv[0] == "-t"
    paths = argv[1:] if trace else argv
    if len(paths) not in (1, 2) or any(p.startswith("-") for p in paths):
        print("usage: soundlaw.py [-t] RULES [WORDS]", file=sys.stderr)
        return 2
    try:
        rule_data = read_bytes(paths[0])
        word_data = (read_bytes(paths[1]) if len(paths) == 2
                     else sys.stdin.buffer.read())
    except (OSError, ValueError) as error:
        print("soundlaw: %s" % error, file=sys.stderr)
        return 2

    laws = Laws()
    for number, line in enumerate(file_lines(rule_data), 1):
        line = line.split(";", 1)[0].strip(" \t")
        if not line:
            continue
        try:
            laws.read_line(line)
        except Fault:
            emit(["rules line %d: error" % number])
            return 1
    words = []
    for number, line in enumerate(file_lines(word_data), 1):
        parts = blank_split(line)
        if not parts:
            continue
        try:
            words.append(Word(parts))
        except Fault:
            emit(["words line %d: error" % number])
            return 1
    emit(derive(laws, words, trace))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
