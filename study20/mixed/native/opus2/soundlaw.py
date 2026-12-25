"""Derive the words of a daughter language by sound laws."""
import sys

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_CHARS = LOWER + UPPER + "0123456789-"
MAX_REPEATS = 20

# Kinds of elements of a place.
ONE = 0        # a sound or a class
OPTIONAL = 1   # (ITEMS)
STARRED = 2    # (ITEMS)*
EDGE = 3       # #


class BadLine(Exception):
    """A line does not follow the description."""


class Item:
    """A sound or a class; `numbers` gives each sound that fits and its place in the class."""

    def __init__(self, text: str, is_class: bool, members: list[str]) -> None:
        self.text = text
        self.is_class = is_class
        self.members = members
        self.numbers: dict[str, int] = {}
        for i in range(len(members)):
            self.numbers[members[i]] = i


class Element:
    def __init__(self, kind: int, items: list[Item]) -> None:
        self.kind = kind
        self.items = items


class Place:
    """LEFT is kept in the order in which it is compared: away from the target."""

    def __init__(self, left: list[Element], right: list[Element]) -> None:
        self.left = left
        self.right = right


class Rule:
    def __init__(self, name: str, repeat: bool) -> None:
        self.name = name
        self.repeat = repeat
        self.target: list[Item] = []  # empty for 0
        self.result: list[Item] = []  # the item @ has the text @
        self.has_places = False
        self.places: list[Place] = []
        self.exceptions: list[Place] = []
        self.count = 0


class Step:
    """One line of the rules that matters later: a stage or a rule."""

    def __init__(self, is_stage: bool, rule: Rule) -> None:
        self.is_stage = is_stage
        self.rule = rule


class Language:
    def __init__(self) -> None:
        self.sounds: set[str] = set(LOWER)
        self.longest = 1
        self.classes: dict[str, list[str]] = {}
        self.stages: list[str] = []
        self.rules: list[Rule] = []
        self.steps: list[Step] = []
        self.sounds_closed = False

    def split(self, letters: str) -> list[str]:
        """The sounds of a word, always the longest one that fits."""
        found: list[str] = []
        position = 0
        while position < len(letters):
            size = min(self.longest, len(letters) - position)
            while size > 1 and letters[position:position + size] not in self.sounds:
                size -= 1
            found.append(letters[position:position + size])
            position += size
        return found


def split_blanks(text: str) -> list[str]:
    return [part for part in text.replace("\t", " ").split(" ") if part != ""]


def consists_of(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in allowed:
            return False
    return True


# ----------------------------------------------------------------- the rules

class ChangeReader:
    """Reads the CHANGE of a rule. Tokens are sounds and single characters, but also `)*`."""

    def __init__(self, language: Language, text: str) -> None:
        self.language = language
        self.tokens: list[str] = []
        self.position = 0
        i = 0
        while i < len(text):
            end = i + 1
            if text[i] == " " or text[i] == "\t":
                i = end
                continue
            if text[i] in LOWER:
                while end < len(text) and text[end] in LOWER:
                    end += 1
                self.tokens += language.split(text[i:end])
            elif text[i:i + 2] == ")*":
                end = i + 2
                self.tokens.append(")*")
            else:
                self.tokens.append(text[i])
            i = end

    def peek(self) -> str:
        """The next token, or an empty text."""
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return ""

    def accept(self, token: str) -> bool:
        if self.peek() == token:
            self.position += 1
            return True
        return False

    def at_item(self) -> bool:
        token = self.peek()
        return token != "" and (token[0] in LOWER or token in UPPER)

    def item(self) -> Item:
        if not self.at_item():
            raise BadLine()
        token = self.peek()
        self.position += 1
        if token[0] in LOWER:
            return Item(token, False, [token])
        if token not in self.language.classes:
            raise BadLine()
        return Item(token, True, self.language.classes[token])

    def items(self) -> list[Item]:
        found = [self.item()]
        while self.at_item():
            found.append(self.item())
        return found

    def result(self) -> list[Item]:
        found: list[Item] = []
        while self.at_item() or self.peek() == "@":
            if self.accept("@"):
                found.append(Item("@", False, []))
            else:
                found.append(self.item())
        if len(found) == 0:
            raise BadLine()
        return found

    def elements(self) -> list[Element]:
        """Items and parentheses, perhaps none."""
        found: list[Element] = []
        while True:
            if self.at_item():
                found.append(Element(ONE, [self.item()]))
            elif self.accept("("):
                items = self.items()
                if self.accept(")*"):
                    found.append(Element(STARRED, items))
                elif self.accept(")"):
                    found.append(Element(OPTIONAL, items))
                else:
                    raise BadLine()
            else:
                return found

    def place(self) -> Place:
        left: list[Element] = []
        if self.accept("#"):
            left.append(Element(EDGE, []))
        left += self.elements()
        if not self.accept("_"):
            raise BadLine()
        right = self.elements()
        if self.accept("#"):
            right.append(Element(EDGE, []))
        left.reverse()
        for element in left:
            element.items.reverse()
        return Place(left, right)

    def places(self) -> list[Place]:
        found = [self.place()]
        while self.accept(","):
            found.append(self.place())
        return found


def check_result(rule: Rule) -> None:
    """Compare the classes of RESULT with those of TARGET."""
    classes = [item for item in rule.target if item.is_class]
    used = 0
    for item in rule.result:
        if len(rule.target) == 0 and (item.is_class or item.text == "@"):
            raise BadLine()
        if item.is_class:
            if used == len(classes) or len(classes[used].members) != len(item.members):
                raise BadLine()
            used += 1


def read_change(language: Language, rule: Rule, text: str) -> None:
    reader = ChangeReader(language, text)
    if not reader.accept("0"):
        rule.target = reader.items()
    if not reader.accept(">"):
        raise BadLine()
    if not reader.accept("0"):
        rule.result = reader.result()
    check_result(rule)
    if reader.accept("/"):
        rule.has_places = True
        rule.places = reader.places()
    elif len(rule.target) == 0:
        raise BadLine()
    if reader.accept("!"):
        rule.exceptions = reader.places()
    if reader.peek() != "":
        raise BadLine()


def read_sounds(language: Language, parts: list[str]) -> None:
    if language.sounds_closed or len(parts) < 2:
        raise BadLine()
    for sound in parts[1:]:
        if len(sound) < 2 or not consists_of(sound, LOWER):
            raise BadLine()
        language.sounds.add(sound)
        language.longest = max(language.longest, len(sound))


def read_class(language: Language, parts: list[str]) -> None:
    language.sounds_closed = True
    if len(parts) < 4 or parts[2] != "=":
        raise BadLine()
    name = parts[1]
    if len(name) != 1 or name not in UPPER or name in language.classes:
        raise BadLine()
    members: list[str] = []
    for part in parts[3:]:
        if part in language.classes:
            members += language.classes[part]
        elif part in language.sounds:
            members.append(part)
        else:
            raise BadLine()
    if len(set(members)) != len(members):
        raise BadLine()
    language.classes[name] = members


def read_stage(language: Language, parts: list[str]) -> None:
    if len(parts) != 2 or not consists_of(parts[1], NAME_CHARS) or parts[1] in language.stages:
        raise BadLine()
    language.stages.append(parts[1])
    language.steps.append(Step(True, Rule(parts[1], False)))


def read_rule(language: Language, line: str) -> None:
    language.sounds_closed = True
    colon = line.find(":")
    if colon < 0:
        raise BadLine()
    head = split_blanks(line[:colon])
    if len(head) < 2 or len(head) > 3 or not consists_of(head[1], NAME_CHARS):
        raise BadLine()
    if len(head) == 3 and head[2] != "repeat":
        raise BadLine()
    for other in language.rules:
        if other.name == head[1]:
            raise BadLine()
    rule = Rule(head[1], len(head) == 3)
    read_change(language, rule, line[colon + 1:])
    language.rules.append(rule)
    language.steps.append(Step(False, rule))


def read_rules_line(language: Language, line: str) -> None:
    comment = line.find(";")
    if comment >= 0:
        line = line[:comment]
    parts = split_blanks(line)
    if len(parts) == 0:
        return
    if parts[0] == "sounds":
        read_sounds(language, parts)
    elif parts[0] == "class":
        read_class(language, parts)
    elif parts[0] == "stage":
        read_stage(language, parts)
    elif parts[0] == "rule":
        read_rule(language, line)
    else:
        raise BadLine()


# --------------------------------------------------------------- application

def follow_items(word: list[str], start: int, step: int, items: list[Item]) -> int:
    """Where one gets from the gap `start` by passing the items, or -1."""
    gap = start
    for item in items:
        index = gap if step > 0 else gap - 1
        if index < 0 or index >= len(word) or word[index] not in item.numbers:
            return -1
        gap += step
    return gap


def side_fits(word: list[str], start: int, step: int, elements: list[Element]) -> bool:
    """Whether the elements fit from the gap `start` on; step is 1 to the right, -1 to the left."""
    gaps = [start]  # all gaps that can be reached
    for element in elements:
        reached: list[int] = []
        if element.kind == EDGE:
            edge = len(word) if step > 0 else 0
            if edge in gaps:
                reached.append(edge)
        elif element.kind == ONE:
            for gap in gaps:
                after = follow_items(word, gap, step, element.items)
                if after >= 0:
                    reached.append(after)
        else:
            reached = gaps.copy()
            i = 0
            count = len(gaps)
            while i < len(reached) and (element.kind == STARRED or i < count):
                after = follow_items(word, reached[i], step, element.items)
                if after >= 0 and after not in reached:
                    reached.append(after)
                i += 1
        if len(reached) == 0:
            return False
        gaps = reached
    return True


def any_place_fits(word: list[str], start: int, end: int, places: list[Place]) -> bool:
    for place in places:
        if side_fits(word, start, -1, place.left) and side_fits(word, end, 1, place.right):
            return True
    return False


def replacement(rule: Rule, stretch: list[str]) -> str:
    """What is written for a stretch that TARGET matched."""
    numbers: list[int] = []
    for i in range(len(stretch)):
        if rule.target[i].is_class:
            numbers.append(rule.target[i].numbers[stretch[i]])
    text = ""
    used = 0
    for item in rule.result:
        if item.is_class:
            text += item.members[numbers[used]]
            used += 1
        elif item.text == "@":
            text += "".join(stretch)
        else:
            text += item.text
    return text


def apply_once(rule: Rule, word: list[str]) -> str:
    size = len(rule.target)
    text = ""
    position = 0
    while position <= len(word):
        end = follow_items(word, position, 1, rule.target)
        applies = end >= 0
        if applies and rule.has_places:
            applies = any_place_fits(word, position, end, rule.places)
        if applies:
            applies = not any_place_fits(word, position, end, rule.exceptions)
        if applies:
            text += replacement(rule, word[position:end])
        if applies and size > 0:
            position = end
        else:
            if position < len(word):
                text += word[position]
            position += 1
    return text


def apply_rule(language: Language, rule: Rule, word: str) -> str:
    rounds = MAX_REPEATS if rule.repeat else 1
    for _ in range(rounds):
        after = apply_once(rule, language.split(word))
        if after == word:
            break
        word = after
    return word


# ------------------------------------------------------------- the word list

class Entry:
    def __init__(self, word: str, attested: str, gloss: str) -> None:
        self.word = word
        self.attested = attested  # empty if there is none
        self.gloss = gloss


def read_word_line(line: str, entries: list[Entry]) -> None:
    parts = split_blanks(line)
    if len(parts) == 0:
        return
    if not consists_of(parts[0], LOWER):
        raise BadLine()
    attested = ""
    rest = 1
    if len(parts) > 1 and parts[1] == "=":
        if len(parts) < 3 or not consists_of(parts[2], LOWER):
            raise BadLine()
        attested = parts[2]
        rest = 3
    entries.append(Entry(parts[0], attested, " ".join(parts[rest:])))


def distance(first: list[str], second: list[str]) -> int:
    """The smallest number of sounds to insert, delete or replace."""
    row = list(range(len(second) + 1))
    for i in range(len(first)):
        following = [i + 1]
        for j in range(len(second)):
            change = 0 if first[i] == second[j] else 1
            best = min(row[j] + change, row[j + 1] + 1, following[j] + 1)
            following.append(best)
        row = following
    return row[len(second)]


def show(form: str) -> str:
    return "-" if form == "" else form


class Report:
    def __init__(self, language: Language, with_steps: bool) -> None:
        self.language = language
        self.with_steps = with_steps
        self.lines = [" > ".join(["Word"] + language.stages + ["Result"])]
        self.sources: dict[str, list[str]] = {}  # the different words behind each result
        self.words = 0
        self.changed = 0
        self.attested = 0
        self.ok = 0

    def add(self, entry: Entry) -> None:
        forms = [entry.word]
        changes: list[str] = []
        word = entry.word
        for step in self.language.steps:
            if step.is_stage:
                forms.append(show(word))
                continue
            after = apply_rule(self.language, step.rule, word)
            if after != word:
                step.rule.count += 1
                changes.append(f"    {step.rule.name}: {show(word)} > {show(after)}")
            word = after
        forms.append(show(word))
        line = " > ".join(forms)
        if entry.attested != "":
            line += self.compare(word, entry.attested)
        if entry.gloss != "":
            line += " '" + entry.gloss + "'"
        self.lines.append(line)
        if self.with_steps:
            self.lines += changes
        self.words += 1
        if word != entry.word:
            self.changed += 1
        if word not in self.sources:
            self.sources[word] = []
        if entry.word not in self.sources[word]:
            self.sources[word].append(entry.word)

    def compare(self, result: str, attested: str) -> str:
        self.attested += 1
        if result == attested:
            self.ok += 1
            return " = ok"
        off = distance(self.language.split(result), self.language.split(attested))
        return f" = {attested} off by {off}"

    def finish(self) -> None:
        self.lines.append("")
        self.lines.append("Rules")
        for rule in self.language.rules:
            self.lines.append(f"{rule.name}: {rule.count}")
        merged: list[str] = []
        for result in self.sources:
            if len(self.sources[result]) > 1:
                merged.append(show(result) + ": " + ", ".join(self.sources[result]))
        if len(merged) > 0:
            self.lines.append("")
            self.lines.append("Merged")
            self.lines += merged
        self.lines.append("")
        self.lines.append(f"Total: {self.words} words, {self.changed} changed, "
                          f"{self.attested} attested, {self.ok} ok")


def main() -> int:
    args = sys.argv[1:]
    with_steps = len(args) > 0 and args[0] == "-t"
    if with_steps:
        args = args[1:]
    usable = len(args) == 1 or len(args) == 2
    for arg in args:
        if arg.startswith("-"):
            usable = False
    if not usable:
        print("usage: soundlaw.py [-t] RULES [WORDS]", file=sys.stderr)
        return 2
    texts: list[str] = []
    for path in args:
        try:
            with open(path, encoding="utf-8") as file:
                texts.append(file.read())
        except (OSError, ValueError):
            print("cannot read " + path, file=sys.stderr)
            return 2
    if len(texts) == 1:
        texts.append(sys.stdin.read())
    language = Language()
    number = 0
    for line in texts[0].split("\n"):
        number += 1
        try:
            read_rules_line(language, line)
        except BadLine:
            print(f"rules line {number}: error")
            return 1
    entries: list[Entry] = []
    number = 0
    for line in texts[1].split("\n"):
        number += 1
        try:
            read_word_line(line, entries)
        except BadLine:
            print(f"words line {number}: error")
            return 1
    report = Report(language, with_steps)
    for entry in entries:
        report.add(entry)
    report.finish()
    print("\n".join(report.lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
