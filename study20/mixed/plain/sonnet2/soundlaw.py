#!/usr/bin/env python3
"""soundlaw - derive the words of a daughter language (see soundlaw.txt)."""
import re
import sys

MAX_REPEATS = 20
TOKEN = re.compile(r"[ \t]+|[a-z]+|[A-Z]|\)\*?|[>/!,_#0@(]")
RULE_LINE = re.compile(
    r"rule[ \t]+([A-Za-z0-9-]+)(?:[ \t]+(repeat))?[ \t]*:(.*)")


class BadLine(Exception):
    pass


def require(condition):
    if not condition:
        raise BadLine


def blank_split(line):
    return [part for part in re.split(r"[ \t]+", line) if part]


class Sounds:
    """The inventory, and splitting of letters into sounds."""

    def __init__(self):
        self.declared = set()
        self.longest = 1

    def declare(self, sound):
        require(re.fullmatch(r"[a-z]{2,}", sound))
        self.declared.add(sound)
        self.longest = max(self.longest, len(sound))

    def split(self, letters):
        sounds, position = [], 0
        while position < len(letters):
            size = min(self.longest, len(letters) - position)
            while (size > 1
                   and letters[position:position + size] not in self.declared):
                size -= 1
            sounds.append(letters[position:position + size])
            position += size
        return sounds

    def is_sound(self, text):
        return (re.fullmatch(r"[a-z]", text) is not None
                or text in self.declared)


# Pattern items: ("sound", s), ("class", members), ("group", items, starred).

def match_sequence(items, word, positions, step):
    """The positions reachable after matching items from any of positions.

    step is 1 to read to the right and -1 to read to the left; in the latter
    case the items are taken from last to first.
    """
    for item in items[::step]:
        if not positions:
            break
        if item[0] == "group":
            inner, starred = item[1], item[2]
            reached = set(positions)
            frontier = positions
            while frontier:
                frontier = match_sequence(inner, word, frontier, step) - reached
                reached |= frontier
                if not starred:
                    break
            positions = reached
        else:
            allowed = item[1]
            offset = 0 if step == 1 else -1
            positions = {
                p + step for p in positions
                if 0 <= p + offset < len(word) and word[p + offset] in allowed}
    return positions


class Place:
    def __init__(self, left, right, at_start, at_end):
        self.left, self.right = left, right
        self.at_start, self.at_end = at_start, at_end

    def fits(self, word, begin, end):
        left = match_sequence(self.left, word, {begin}, -1)
        if not left or (self.at_start and 0 not in left):
            return False
        right = match_sequence(self.right, word, {end}, 1)
        return bool(right) and (not self.at_end or len(word) in right)


class Rule:
    def __init__(self, name, repeats, target, result, places, exceptions):
        self.name, self.repeats = name, repeats
        self.target = target      # list of sound/class items; [] for 0
        self.result = result      # list of ("sound", s), ("same",), ("map",..)
        self.places = places      # None if there is no "/"
        self.exceptions = exceptions
        self.count = 0

    def applies(self, word, begin):
        end = begin + len(self.target)
        for offset, item in enumerate(self.target):
            if word[begin + offset] not in item[1]:
                return False
        if (self.places is not None
                and not any(p.fits(word, begin, end) for p in self.places)):
            return False
        return not any(p.fits(word, begin, end) for p in self.exceptions)

    def replacement(self, matched):
        found = [item[1].index(sound)
                 for item, sound in zip(self.target, matched)
                 if item[0] == "class"]
        out, used = [], 0
        for item in self.result:
            if item[0] == "sound":
                out.append(item[1])
            elif item[0] == "same":
                out.extend(matched)
            else:
                out.append(item[1][found[used]])
                used += 1
        return out

    def apply_once(self, word):
        """word is a list of sounds; return the new letters."""
        size = len(self.target)
        out, position = [], 0
        while position <= len(word) - size:
            if self.applies(word, position):
                out += self.replacement(word[position:position + size])
                if size:
                    position += size
                    continue
            if position < len(word):
                out.append(word[position])
            position += 1
        out += word[position:]
        return "".join(out)

    def apply(self, letters, sounds):
        for _ in range(MAX_REPEATS if self.repeats else 1):
            changed = self.apply_once(sounds.split(letters))
            if changed == letters:
                break
            letters = changed
        return letters


class RulesFile:
    def __init__(self):
        self.sounds = Sounds()
        self.classes = {}
        self.stages = []
        self.steps = []          # Rules and None (a stage), in order
        self.rule_names = set()
        self.sounds_closed = False

    def add(self, line):
        keyword = blank_split(line)[0]
        if keyword == "sounds":
            words = blank_split(line)[1:]
            require(words and not self.sounds_closed)
            for word in words:
                self.sounds.declare(word)
        elif keyword == "class":
            self.add_class(blank_split(line)[1:])
        elif keyword == "stage":
            words = blank_split(line)[1:]
            require(len(words) == 1 and words[0] not in self.stages
                    and re.fullmatch(r"[A-Za-z0-9-]+", words[0]))
            self.stages.append(words[0])
            self.steps.append(None)
        else:
            match = RULE_LINE.fullmatch(line)
            require(match and match[1] not in self.rule_names)
            self.rule_names.add(match[1])
            self.sounds_closed = True
            self.steps.append(self.parse_change(match[1], bool(match[2]),
                                                match[3]))

    def add_class(self, words):
        require(len(words) >= 3 and words[1] == "=")
        name = words[0]
        require(re.fullmatch(r"[A-Z]", name) and name not in self.classes)
        members = []
        for word in words[2:]:
            if word in self.classes:
                members += self.classes[word]
            else:
                require(self.sounds.is_sound(word))
                members.append(word)
        require(len(members) == len(set(members)))
        self.classes[name] = members
        self.sounds_closed = True

    def tokenize(self, text):
        tokens, position = [], 0
        while position < len(text):
            match = TOKEN.match(text, position)
            require(match)
            position = match.end()
            token = match[0]
            if token[0] in " \t":
                continue
            if "a" <= token[0] <= "z":
                tokens += self.sounds.split(token)
            else:
                tokens.append(token)
        return tokens

    def item(self, token):
        """A sound or class name as a pattern item."""
        if token in self.classes:
            return ("class", self.classes[token])
        require("a" <= token[:1] <= "z")
        return ("sound", (token,))

    def parse_change(self, name, repeats, text):
        tokens = self.tokenize(text)
        require(">" in tokens)
        arrow = tokens.index(">")
        target_tokens, rest = tokens[:arrow], tokens[arrow + 1:]
        slash = rest.index("/") if "/" in rest else None
        bang = rest.index("!") if "!" in rest else None
        require(slash is None or bang is None or slash < bang)
        cuts = [c for c in (slash, bang, len(rest)) if c is not None]
        result_tokens = rest[:min(cuts)]
        places, exceptions = None, []
        if slash is not None:
            places = self.parse_places(
                rest[slash + 1:len(rest) if bang is None else bang])
        if bang is not None:
            exceptions = self.parse_places(rest[bang + 1:])

        require(target_tokens and result_tokens)
        target = ([] if target_tokens == ["0"]
                  else [self.item(t) for t in target_tokens])
        target_classes = [item[1] for item in target if item[0] == "class"]
        result, used = [], 0
        for token in ([] if result_tokens == ["0"] else result_tokens):
            if token == "@":
                require(target)
                result.append(("same",))
                continue
            kind, value = self.item(token)
            if kind == "sound":
                result.append(("sound", token))
            else:
                require(used < len(target_classes)
                        and len(target_classes[used]) == len(value))
                result.append(("map", value))
                used += 1
        require(target or places is not None)
        return Rule(name, repeats, target, result, places, exceptions)

    def parse_places(self, tokens):
        places, current = [], []
        for token in tokens + [","]:
            if token == ",":
                places.append(self.parse_place(current))
                current = []
            else:
                current.append(token)
        return places

    def parse_place(self, tokens):
        require(tokens.count("_") == 1)
        middle = tokens.index("_")
        left, right = tokens[:middle], tokens[middle + 1:]
        at_start = left[:1] == ["#"]
        at_end = right[-1:] == ["#"]
        return Place(self.parse_context(left[1:] if at_start else left),
                     self.parse_context(right[:-1] if at_end else right),
                     at_start, at_end)

    def parse_context(self, tokens):
        items, group = [], None
        for token in tokens:
            if token == "(":
                require(group is None)
                group = []
            elif token.startswith(")"):
                require(group)
                items.append(("group", group, token == ")*"))
                group = None
            else:
                (items if group is None else group).append(self.item(token))
        require(group is None)
        return items


def parse_word(line):
    """(word, attested or None, gloss or None)."""
    parts = blank_split(line)
    word, attested, rest = parts[0], None, parts[1:]
    require(re.fullmatch(r"[a-z]+", word))
    if rest[:1] == ["="]:
        require(len(rest) >= 2 and re.fullmatch(r"[a-z]+", rest[1]))
        attested, rest = rest[1], rest[2:]
    return word, attested, " ".join(rest) if rest else None


def distance(a, b):
    """Fewest insertions, deletions and replacements turning a into b."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1,
                                           previous + (x != y))
    return row[-1]


def shown(form):
    return form or "-"


def derive(word, rules):
    """Return (form at each stage, result, [(rule, before, after)])."""
    form, at_stages, changes = word, [], []
    for step in rules.steps:
        if step is None:
            at_stages.append(form)
            continue
        after = step.apply(form, rules.sounds)
        if after != form:
            changes.append((step, form, after))
            form = after
    return at_stages, form, changes


def report(rules, words, with_steps):
    lines = [" > ".join(["Word"] + rules.stages + ["Result"])]
    origins = {}   # result -> {word: None}, both in order of appearance
    changed = attested_count = ok = 0
    cache = {}
    for word, attested, gloss in words:
        if word not in cache:
            cache[word] = derive(word, rules)
        at_stages, result, changes = cache[word]
        line = " > ".join(shown(f) for f in [word] + at_stages + [result])
        if attested is not None:
            attested_count += 1
            if result == attested:
                ok += 1
                line += " = ok"
            else:
                line += " = %s off by %d" % (attested, distance(
                    rules.sounds.split(result), rules.sounds.split(attested)))
        if gloss is not None:
            line += " '%s'" % gloss
        lines.append(line)
        for rule, before, after in changes:
            rule.count += 1
            if with_steps:
                lines.append("    %s: %s > %s"
                             % (rule.name, shown(before), shown(after)))
        changed += result != word
        origins.setdefault(result, {})[word] = None
    lines += ["", "Rules"]
    lines += ["%s: %d" % (rule.name, rule.count)
              for rule in rules.steps if rule is not None]
    merged = ["%s: %s" % (shown(result), ", ".join(sources))
              for result, sources in origins.items() if len(sources) > 1]
    if merged:
        lines += ["", "Merged"] + merged
    lines += ["", "Total: %d words, %d changed, %d attested, %d ok"
              % (len(words), changed, attested_count, ok)]
    return "".join(line + "\n" for line in lines)


def decode_lines(data):
    text = data.decode("utf-8", "surrogateescape")
    return text.replace("\r\n", "\n").split("\n")


def emit(text):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))


def main(argv):
    with_steps = argv[:1] == ["-t"]
    names = argv[1:] if with_steps else argv
    if len(names) not in (1, 2) or any(n.startswith("-") for n in names):
        print("usage: soundlaw.py [-t] RULES [WORDS]", file=sys.stderr)
        return 2
    try:
        contents = []
        for name in names:
            with open(name, "rb") as handle:
                contents.append(decode_lines(handle.read()))
        if len(names) == 1:
            contents.append(decode_lines(sys.stdin.buffer.read()))
    except OSError as error:
        print("soundlaw: %s" % error, file=sys.stderr)
        return 2

    rules = RulesFile()
    for number, line in enumerate(contents[0], 1):
        line = line.split(";", 1)[0].strip(" \t")
        if line:
            try:
                rules.add(line)
            except BadLine:
                emit("rules line %d: error\n" % number)
                return 1
    words = []
    for number, line in enumerate(contents[1], 1):
        if line.strip(" \t"):
            try:
                words.append(parse_word(line))
            except BadLine:
                emit("words line %d: error\n" % number)
                return 1
    emit(report(rules, words, with_steps))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
