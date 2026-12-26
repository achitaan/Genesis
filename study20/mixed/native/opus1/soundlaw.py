"""Derive the words of a daughter language by sound laws (see soundlaw.txt)."""
import sys

MAX_REPEATS = 20

# Kinds of pattern items
SOUND = "sound"    # one of the members (a class, or a single sound)
GROUP = "group"    # items in parentheses, there or not
REPEAT = "repeat"  # the same with a *
EDGE = "edge"      # the edge of the word
WHOLE = "whole"    # @ in a result


class BadLine(Exception):
    """The line does not follow the description."""


class Item:
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.is_class = False
        self.members: list[str] = []
        self.inner: list["Item"] = []


class Place:
    def __init__(self, left: list[Item], right: list[Item]) -> None:
        self.left = left    # in the order in which they are compared: from right to left
        self.right = right


class Rule:
    def __init__(self, name: str, repeats: bool) -> None:
        self.name = name
        self.repeats = repeats
        self.target: list[Item] = []  # empty: the rule inserts
        self.result: list[Item] = []
        self.has_places = False
        self.places: list[Place] = []
        self.exceptions: list[Place] = []
        self.changed = 0  # lines of the word list


class Stage:
    def __init__(self, name: str, position: int) -> None:
        self.name = name
        self.position = position  # number of rules above


def words_of(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def is_letters(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if ch < "a" or ch > "z":
            return False
    return True


def is_capital(word: str) -> bool:
    return len(word) == 1 and "A" <= word <= "Z"


def is_name(word: str) -> bool:
    if word == "":
        return False
    for ch in word:
        if not ("a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9" or ch == "-"):
            return False
    return True


# --- The file with the sound changes -----------------------------------------------------

class Laws:
    def __init__(self) -> None:
        self.long_sounds: set[str] = set()
        self.longest = 1
        self.sounds_closed = False
        self.classes: dict[str, list[str]] = {}
        self.rules: list[Rule] = []
        self.stages: list[Stage] = []

    def split(self, word: str) -> list[str]:
        """Splits letters into sounds, always taking the longest one that fits."""
        sounds: list[str] = []
        at = 0
        while at < len(word):
            size = min(self.longest, len(word) - at)
            while size > 1 and word[at:at + size] not in self.long_sounds:
                size -= 1
            sounds.append(word[at:at + size])
            at += size
        return sounds

    def add_line(self, line: str) -> None:
        words = words_of(line)
        if words[0] == "sounds":
            self.add_sounds(words[1:])
        elif words[0] == "class":
            self.add_class(words)
        elif words[0] == "stage":
            self.add_stage(words)
        elif words[0] == "rule":
            self.add_rule(line)
        else:
            raise BadLine()

    def add_sounds(self, sounds: list[str]) -> None:
        if self.sounds_closed or len(sounds) == 0:
            raise BadLine()
        for sound in sounds:
            if len(sound) < 2 or not is_letters(sound):
                raise BadLine()
            self.long_sounds.add(sound)
            self.longest = max(self.longest, len(sound))

    def add_class(self, words: list[str]) -> None:
        self.sounds_closed = True
        if len(words) < 4 or words[2] != "=":
            raise BadLine()
        name = words[1]
        if not is_capital(name) or name in self.classes:
            raise BadLine()
        members: list[str] = []
        for word in words[3:]:
            if word in self.classes:
                members.extend(self.classes[word])
            elif is_letters(word) and (len(word) == 1 or word in self.long_sounds):
                members.append(word)
            else:
                raise BadLine()
        if len(set(members)) != len(members):
            raise BadLine()
        self.classes[name] = members

    def add_stage(self, words: list[str]) -> None:
        if len(words) != 2 or not is_name(words[1]):
            raise BadLine()
        for stage in self.stages:
            if stage.name == words[1]:
                raise BadLine()
        self.stages.append(Stage(words[1], len(self.rules)))

    def add_rule(self, line: str) -> None:
        self.sounds_closed = True
        colon = line.find(":")
        if colon < 0:
            raise BadLine()
        head = words_of(line[:colon])
        if len(head) < 2 or len(head) > 3 or not is_name(head[1]):
            raise BadLine()
        if len(head) == 3 and head[2] != "repeat":
            raise BadLine()
        for other in self.rules:
            if other.name == head[1]:
                raise BadLine()
        rule = Rule(head[1], len(head) == 3)
        self.read_change(rule, line[colon + 1:])
        self.rules.append(rule)

    def read_change(self, rule: Rule, text: str) -> None:
        rest = text
        bang = rest.find("!")
        if bang >= 0:
            rule.exceptions = self.read_places(rest[bang + 1:])
            rest = rest[:bang]
        slash = rest.find("/")
        if slash >= 0:
            rule.has_places = True
            rule.places = self.read_places(rest[slash + 1:])
            rest = rest[:slash]
        halves = rest.split(">")
        if len(halves) != 2:
            raise BadLine()
        if halves[0].strip(" \t") != "0":
            rule.target = self.read_items(halves[0], False)
            if len(rule.target) == 0:
                raise BadLine()
        if halves[1].strip(" \t") != "0":
            rule.result = self.read_items(halves[1], True)
            if len(rule.result) == 0:
                raise BadLine()
        self.check_result(rule)

    def check_result(self, rule: Rule) -> None:
        if len(rule.target) == 0:
            if not rule.has_places:
                raise BadLine()
            for item in rule.result:
                if item.kind == WHOLE or item.is_class:
                    raise BadLine()
            return
        sizes = [len(item.members) for item in rule.target if item.is_class]
        used = 0
        for item in rule.result:
            if item.is_class:
                if used >= len(sizes) or sizes[used] != len(item.members):
                    raise BadLine()
                used += 1

    def read_items(self, text: str, with_whole: bool) -> list[Item]:
        """Sounds and class names, and @ if it is allowed."""
        items: list[Item] = []
        at = 0
        while at < len(text):
            ch = text[at]
            start = at
            at += 1
            if ch == " " or ch == "\t":
                continue
            if is_letters(ch):
                while at < len(text) and is_letters(text[at]):
                    at += 1
                for sound in self.split(text[start:at]):
                    item = Item(SOUND)
                    item.members.append(sound)
                    items.append(item)
            elif ch in self.classes:
                item = Item(SOUND)
                item.is_class = True
                item.members = self.classes[ch]
                items.append(item)
            elif ch == "@" and with_whole:
                items.append(Item(WHOLE))
            else:
                raise BadLine()
        return items

    def read_side(self, text: str) -> list[Item]:
        """LEFT or RIGHT without the edge of the word."""
        items: list[Item] = []
        rest = text
        while True:
            start = rest.find("(")
            if start < 0:
                break
            end = rest.find(")")
            if end < start:
                raise BadLine()
            items.extend(self.read_items(rest[:start], False))
            group = Item(GROUP)
            group.inner = self.read_items(rest[start + 1:end], False)
            if len(group.inner) == 0:
                raise BadLine()
            rest = rest[end + 1:]
            if rest.startswith("*"):
                group.kind = REPEAT
                rest = rest[1:]
            items.append(group)
        items.extend(self.read_items(rest, False))
        return items

    def read_places(self, text: str) -> list[Place]:
        places: list[Place] = []
        for part in text.split(","):
            sides = part.split("_")
            if len(sides) != 2:
                raise BadLine()
            left_text = sides[0].strip(" \t")
            right_text = sides[1].strip(" \t")
            left_edge = left_text.startswith("#")
            right_edge = right_text.endswith("#")
            if left_edge:
                left_text = left_text[1:]
            if right_edge:
                right_text = right_text[:-1]
            left = self.read_side(left_text)
            for item in left:
                item.inner.reverse()
            left.reverse()
            right = self.read_side(right_text)
            if left_edge:
                left.append(Item(EDGE))
            if right_edge:
                right.append(Item(EDGE))
            places.append(Place(left, right))
        return places


# --- Applying rules ----------------------------------------------------------------------

def follow_sounds(items: list[Item], sounds: list[str], spots: set[int], step: int) -> set[int]:
    """Where one can stand after passing the items, all of the kind SOUND, from the spots.

    A spot is the number of sounds before it; step is 1 to go right and -1 to go left.
    """
    now = spots
    for item in items:
        after: set[int] = set()
        for spot in now:
            index = spot if step > 0 else spot - 1
            if 0 <= index < len(sounds) and sounds[index] in item.members:
                after.add(spot + step)
        now = after
    return now


def side_fits(items: list[Item], sounds: list[str], spot: int, step: int) -> bool:
    now: set[int] = {spot}
    for item in items:
        if item.kind == SOUND:
            now = follow_sounds([item], sounds, now, step)
        elif item.kind == EDGE:
            edge = len(sounds) if step > 0 else 0
            now = {s for s in now if s == edge}
        else:
            reached: set[int] = set(now)
            fresh = now
            while len(fresh) > 0:
                passed = follow_sounds(item.inner, sounds, fresh, step)
                fresh = {s for s in passed if s not in reached}
                for found in fresh:
                    reached.add(found)
                if item.kind == GROUP:
                    break
            now = reached
        if len(now) == 0:
            return False
    return True


def any_fits(places: list[Place], sounds: list[str], start: int, end: int) -> bool:
    for place in places:
        if side_fits(place.left, sounds, start, -1) and side_fits(place.right, sounds, end, 1):
            return True
    return False


def applies(rule: Rule, sounds: list[str], start: int) -> bool:
    end = start + len(rule.target)
    if end > len(sounds):
        return False
    for index, item in enumerate(rule.target):
        if sounds[start + index] not in item.members:
            return False
    if rule.has_places and not any_fits(rule.places, sounds, start, end):
        return False
    return not any_fits(rule.exceptions, sounds, start, end)


def replacement(rule: Rule, stretch: list[str]) -> str:
    found: list[int] = []
    for index, item in enumerate(rule.target):
        if item.is_class:
            found.append(item.members.index(stretch[index]))
    text = ""
    used = 0
    for item in rule.result:
        if item.kind == WHOLE:
            text += "".join(stretch)
        elif item.is_class:
            text += item.members[found[used]]
            used += 1
        else:
            text += item.members[0]
    return text


def apply_once(rule: Rule, sounds: list[str]) -> str:
    size = len(rule.target)
    pieces: list[str] = []
    at = 0
    while at <= len(sounds):
        if applies(rule, sounds, at):
            pieces.append(replacement(rule, sounds[at:at + size]))
            if size > 0:
                at += size
                continue
        if at < len(sounds):
            pieces.append(sounds[at])
        at += 1
    return "".join(pieces)


def apply_rule(laws: Laws, rule: Rule, word: str) -> str:
    before = word
    for _ in range(MAX_REPEATS if rule.repeats else 1):
        after = apply_once(rule, laws.split(before))
        if after == before:
            break
        before = after
    return before


# --- Word list and report ----------------------------------------------------------------

class Entry:
    def __init__(self, word: str, attested: str, gloss: str) -> None:
        self.word = word
        self.attested = attested  # empty if there is none
        self.gloss = gloss


def parse_entry(line: str) -> Entry:
    words = words_of(line)
    attested = ""
    rest = words[1:]
    if len(words) > 1 and words[1] == "=":
        if len(words) < 3 or not is_letters(words[2]):
            raise BadLine()
        attested = words[2]
        rest = words[3:]
    if not is_letters(words[0]):
        raise BadLine()
    return Entry(words[0], attested, " ".join(rest))


def distance(first: list[str], second: list[str]) -> int:
    """The smallest number of sounds to insert, delete or replace."""
    row = list(range(len(second) + 1))
    for index, sound in enumerate(first):
        above = row
        row = [index + 1]
        for column, other in enumerate(second):
            best = above[column] + (0 if sound == other else 1)
            best = min(best, above[column + 1] + 1, row[column] + 1)
            row.append(best)
    return row[len(second)]


def shown(form: str) -> str:
    return "-" if form == "" else form


class Report:
    def __init__(self, laws: Laws, with_steps: bool) -> None:
        self.laws = laws
        self.with_steps = with_steps
        self.lines: list[str] = []
        self.words = 0
        self.changed = 0
        self.attested = 0
        self.correct = 0
        self.sources: dict[str, list[str]] = {}  # the different words of each result

    def add_heading(self) -> None:
        names = ["Word"]
        for stage in self.laws.stages:
            names.append(stage.name)
        names.append("Result")
        self.lines.append(" > ".join(names))

    def add_entry(self, entry: Entry) -> None:
        laws = self.laws
        steps: list[str] = []
        forms = [entry.word]  # after each number of rules
        form = entry.word
        for rule in laws.rules:
            after = apply_rule(laws, rule, form)
            if after != form:
                rule.changed += 1
                steps.append("    " + rule.name + ": " + shown(form) + " > " + shown(after))
            form = after
            forms.append(form)

        parts = [entry.word]
        for stage in laws.stages:
            parts.append(shown(forms[stage.position]))
        parts.append(shown(form))
        line = " > ".join(parts)
        if entry.attested != "":
            self.attested += 1
            if entry.attested == form:
                self.correct += 1
                line += " = ok"
            else:
                off = distance(laws.split(form), laws.split(entry.attested))
                line += " = " + entry.attested + " off by " + str(off)
        if entry.gloss != "":
            line += " '" + entry.gloss + "'"
        self.lines.append(line)
        if self.with_steps:
            self.lines.extend(steps)

        self.words += 1
        if form != entry.word:
            self.changed += 1
        if form not in self.sources:
            self.sources[form] = []
        if entry.word not in self.sources[form]:
            self.sources[form].append(entry.word)

    def add_summary(self) -> None:
        self.lines.append("")
        self.lines.append("Rules")
        for rule in self.laws.rules:
            self.lines.append(rule.name + ": " + str(rule.changed))
        merged = [form for form in self.sources if len(self.sources[form]) > 1]
        if len(merged) > 0:
            self.lines.append("")
            self.lines.append("Merged")
            for form in merged:
                self.lines.append(shown(form) + ": " + ", ".join(self.sources[form]))
        self.lines.append("")
        self.lines.append("Total: " + str(self.words) + " words, " + str(self.changed)
                          + " changed, " + str(self.attested) + " attested, "
                          + str(self.correct) + " ok")


def is_blank(line: str) -> bool:
    return line.strip(" \t") == ""


def read_file(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def main() -> int:
    args = sys.argv[1:]
    with_steps = False
    if len(args) > 0 and args[0] == "-t":
        with_steps = True
        args = args[1:]
    usable = len(args) == 1 or len(args) == 2
    for arg in args:
        if arg.startswith("-"):
            usable = False
    if not usable:
        sys.stderr.write("usage: soundlaw.py [-t] RULES [WORDS]\n")
        return 2
    try:
        rules_text = read_file(args[0])
        if len(args) == 2:
            words_text = read_file(args[1])
        else:
            words_text = sys.stdin.read()
    except (OSError, ValueError):
        sys.stderr.write("soundlaw: cannot read a file\n")
        return 2

    laws = Laws()
    for index, line in enumerate(rules_text.split("\n")):
        text = line.split(";")[0]
        if is_blank(text):
            continue
        try:
            laws.add_line(text)
        except BadLine:
            print("rules line " + str(index + 1) + ": error")
            return 1

    entries: list[Entry] = []
    for index, line in enumerate(words_text.split("\n")):
        if is_blank(line):
            continue
        try:
            entries.append(parse_entry(line))
        except BadLine:
            print("words line " + str(index + 1) + ": error")
            return 1

    report = Report(laws, with_steps)
    report.add_heading()
    for entry in entries:
        report.add_entry(entry)
    report.add_summary()
    print("\n".join(report.lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
