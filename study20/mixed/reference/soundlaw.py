"""Derive words by ordered sound changes. See soundlaw.txt."""
import re
import sys

MAX_REPEAT = 20
NAME = re.compile(r"[A-Za-z0-9-]+")
WORD = re.compile(r"[a-z]+")


class LineError(Exception):
    """A line of an input file is wrong."""


def need(condition):
    if not condition:
        raise LineError()


class Sounds:
    """The sounds of the language; splits letters into sounds."""

    def __init__(self):
        self.long = set()
        self._regex = None
        self._cache = {}

    def add(self, sound):
        self.long.add(sound)
        self._regex = None

    def split(self, letters):
        if self._regex is None:
            ordered = sorted(self.long, key=len, reverse=True)
            self._regex = re.compile("|".join(ordered + ["[a-z]"]))
            self._cache = {}
        found = self._cache.get(letters)
        if found is None:
            found = self._cache[letters] = tuple(self._regex.findall(letters))
        return found


class Matcher:
    """One side of a place. Items are ("one", set), ("group", sets, many), ("edge",)."""

    def __init__(self, items, step):
        self.items = items if step == 1 else [self._mirror(i) for i in reversed(items)]
        self.step = step

    @staticmethod
    def _mirror(item):
        if item[0] == "group":
            return ("group", item[1][::-1], item[2])
        return item

    def _follow(self, word, position, sets):
        """Position after matching all sets from position, or None."""
        for members in sets:
            index = position if self.step == 1 else position - 1
            if not 0 <= index < len(word) or word[index] not in members:
                return None
            position += self.step
        return position

    def fits(self, word, start):
        positions = {start}
        for item in self.items:
            if item[0] == "edge":
                edge = len(word) if self.step == 1 else 0
                positions = {edge} & positions
            elif item[0] == "one":
                moved = (self._follow(word, p, (item[1],)) for p in positions)
                positions = {p for p in moved if p is not None}
            else:
                positions = self._optional(word, positions, item[1], item[2])
            if not positions:
                return False
        return True

    def _optional(self, word, positions, sets, many):
        reached = set(positions)
        fresh = positions
        while fresh:
            moved = {self._follow(word, p, sets) for p in fresh} - {None}
            fresh = moved - reached
            reached |= moved
            if not many:
                break
        return reached


class Rule:
    def __init__(self, name, repeat, target, result, places, exceptions):
        self.name = name
        self.repeat = repeat
        self.target = target          # list of (members, index of class or None)
        self.result = result          # list of ("sound", s), ("copy",), ("class", members, n)
        self.places = places          # list of (left, right) or None
        self.exceptions = exceptions
        self.uses = 0

    def _allowed(self, word, start, end):
        if self.places is not None and not self._any(self.places, word, start, end):
            return False
        return not (self.exceptions and self._any(self.exceptions, word, start, end))

    @staticmethod
    def _any(places, word, start, end):
        return any(left.fits(word, start) and right.fits(word, end)
                   for left, right in places)

    def _replacement(self, stretch):
        chosen = [members.index(sound)
                  for sound, (members, is_class) in zip(stretch, self.target) if is_class]
        out = []
        for item in self.result:
            if item[0] == "sound":
                out.append(item[1])
            elif item[0] == "copy":
                out.extend(stretch)
            else:
                out.append(item[1][chosen[item[2]]])
        return "".join(out)

    def once(self, word):
        """Apply the rule to a tuple of sounds; gives the letters."""
        if not self.target:
            return self._insert(word)
        size = len(self.target)
        out = []
        position = 0
        while position < len(word):
            end = position + size
            if (end <= len(word)
                    and all(word[position + i] in self.target[i][0] for i in range(size))
                    and self._allowed(word, position, end)):
                out.append(self._replacement(word[position:end]))
                position = end
            else:
                out.append(word[position])
                position += 1
        return "".join(out)

    def _insert(self, word):
        added = self._replacement(())
        out = []
        for gap in range(len(word) + 1):
            if self._allowed(word, gap, gap):
                out.append(added)
            if gap < len(word):
                out.append(word[gap])
        return "".join(out)

    def apply(self, letters, sounds):
        for _ in range(MAX_REPEAT if self.repeat else 1):
            after = self.once(sounds.split(letters))
            if after == letters:
                break
            letters = after
        return letters


class RuleFile:
    """Reads the rules file; steps are Rule objects and stage names (str)."""

    def __init__(self):
        self.sounds = Sounds()
        self.classes = {}
        self.steps = []
        self._closed = False          # no more sounds lines

    def read_line(self, line):
        line = line.split(";", 1)[0].strip()
        if not line:
            return
        keyword, _, rest = line.replace("\t", " ").partition(" ")
        readers = {"sounds": self._sounds, "class": self._class,
                   "stage": self._stage, "rule": self._rule}
        need(keyword in readers)
        readers[keyword](rest.strip())

    def _sounds(self, rest):
        need(not self._closed and rest)
        for sound in rest.split():
            need(WORD.fullmatch(sound) and len(sound) > 1)
            self.sounds.add(sound)

    def _class(self, rest):
        self._closed = True
        parts = rest.split()
        need(len(parts) >= 3 and parts[1] == "=")
        name = parts[0]
        need(re.fullmatch("[A-Z]", name) and name not in self.classes)
        members = []
        for part in parts[2:]:
            if part in self.classes:
                members.extend(self.classes[part])
            else:
                need(WORD.fullmatch(part) and len(self.sounds.split(part)) == 1)
                members.append(part)
        need(len(set(members)) == len(members))
        self.classes[name] = members

    def _stage(self, rest):
        need(NAME.fullmatch(rest) and rest not in self.stages())
        self.steps.append(rest)

    def _rule(self, rest):
        self._closed = True
        head, colon, change = rest.partition(":")
        words = head.split()
        need(colon and (len(words) == 1 or len(words) == 2 and words[1] == "repeat"))
        need(NAME.fullmatch(words[0]) and all(r.name != words[0] for r in self.rules()))
        change, bang, exceptions = change.partition("!")
        change, slash, places = change.partition("/")
        target, arrow, result = change.partition(">")
        need(arrow)
        target = self._target(target.strip())
        result = self._result(result.strip(), target)
        need(target or slash)
        self.steps.append(Rule(words[0], len(words) == 2, target, result,
                               self._places(places) if slash else None,
                               self._places(exceptions) if bang else None))

    def stages(self):
        return [s for s in self.steps if isinstance(s, str)]

    def rules(self):
        return [s for s in self.steps if isinstance(s, Rule)]

    def _tokens(self, text, extra=""):
        """Sounds, class names and the extra characters of a pattern."""
        tokens = []
        for piece in re.findall(r"[a-z]+|\S", text):
            if WORD.fullmatch(piece):
                tokens.extend(self.sounds.split(piece))
            else:
                need(piece in self.classes or piece in extra)
                tokens.append(piece)
        return tokens

    def _target(self, text):
        if text == "0":
            return []
        need(text)
        return [(self.classes[t], True) if t in self.classes else ([t], False)
                for t in self._tokens(text)]

    def _result(self, text, target):
        if text == "0":
            return []
        need(text)
        sources = [members for members, is_class in target if is_class]
        result = []
        used = 0
        for token in self._tokens(text, "@"):
            if token == "@":
                need(target)
                result.append(("copy",))
            elif token in self.classes:
                members = self.classes[token]
                need(used < len(sources) and len(sources[used]) == len(members))
                result.append(("class", members, used))
                used += 1
            else:
                result.append(("sound", token))
        return result

    def _places(self, text):
        places = []
        for place in text.split(","):
            sides = place.split("_")
            need(len(sides) == 2)
            left, right = self._side(sides[0]), self._side(sides[1])
            need(("edge",) not in left[1:] and ("edge",) not in right[:-1])
            places.append((Matcher(left, -1), Matcher(right, 1)))
        return places

    def _side(self, text):
        need(not re.search(r"(^|[^)])\*", text))
        items = []
        group = None
        for token in self._tokens(text, "()*#"):
            if token == "(":
                need(group is None)
                group = []
            elif token == ")":
                need(group)
                items.append(("group", group, False))
                group = None
            elif token == "*":
                items[-1] = ("group", items[-1][1], True)
            elif token == "#":
                need(group is None)
                items.append(("edge",))
            else:
                members = frozenset(self.classes.get(token, (token,)))
                if group is None:
                    items.append(("one", members))
                else:
                    group.append(members)
        need(group is None)
        return items


def read_word(line):
    """(word, attested or None, gloss) or None for a blank line."""
    parts = line.split()
    if not parts:
        return None
    need(WORD.fullmatch(parts[0]))
    if len(parts) > 1 and parts[1] == "=":
        need(len(parts) > 2 and WORD.fullmatch(parts[2]))
        return parts[0], parts[2], " ".join(parts[3:])
    return parts[0], None, " ".join(parts[1:])


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (x != y)))
    return row[-1]


def derive(word, laws):
    """All forms to show (word, stages, result) and the (rule, before, after) steps."""
    forms = [word]
    changes = []
    for step in laws.steps:
        if isinstance(step, str):
            forms.append(word)
            continue
        after = step.apply(word, laws.sounds)
        if after != word:
            step.uses += 1
            changes.append((step.name, word, after))
            word = after
    return forms + [word], changes


def report(laws, words, trace):
    lines = [" > ".join(["Word", *laws.stages(), "Result"])]
    origins = {}
    changed = attested_count = ok = 0
    for word, attested, gloss in words:
        forms, changes = derive(word, laws)
        result = forms[-1]
        origins.setdefault(result, {})[word] = True
        changed += result != word
        line = " > ".join(f or "-" for f in forms)
        if attested is not None:
            attested_count += 1
            if result == attested:
                ok += 1
                line += " = ok"
            else:
                off = distance(laws.sounds.split(result), laws.sounds.split(attested))
                line += f" = {attested} off by {off}"
        lines.append(line + (f" '{gloss}'" if gloss else ""))
        if trace:
            lines.extend(f"    {n}: {b or '-'} > {a or '-'}" for n, b, a in changes)
    lines += ["", "Rules"]
    lines.extend(f"{rule.name}: {rule.uses}" for rule in laws.rules())
    merged = [f"{form or '-'}: {', '.join(sources)}"
              for form, sources in origins.items() if len(sources) > 1]
    if merged:
        lines += ["", "Merged", *merged]
    lines += ["", f"Total: {len(words)} words, {changed} changed, "
                  f"{attested_count} attested, {ok} ok"]
    return "\n".join(lines) + "\n"


def read_all(lines, reader, label):
    """Read each line; the first wrong one ends the program."""
    results = []
    for number, line in enumerate(lines, 1):
        try:
            results.append(reader(line))
        except LineError:
            print(f"{label} line {number}: error")
            sys.exit(1)
    return [r for r in results if r is not None]


def main(args):
    trace = args[:1] == ["-t"]
    if trace:
        args = args[1:]
    if not 1 <= len(args) <= 2 or args[0].startswith("-"):
        sys.exit(2)
    try:
        with open(args[0]) as file:
            rule_lines = file.read().split("\n")
        if len(args) == 2:
            with open(args[1]) as file:
                word_lines = file.read().split("\n")
        else:
            word_lines = sys.stdin.read().split("\n")
    except OSError:
        sys.exit(2)
    laws = RuleFile()
    read_all(rule_lines, laws.read_line, "rules")
    words = read_all(word_lines, read_word, "words")
    sys.stdout.write(report(laws, words, trace))


if __name__ == "__main__":
    main(sys.argv[1:])
