import sys

LOWER = "abcdefghijklmnopqrstuvwxyz"
CAPITALS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_CHARS = LOWER + CAPITALS + "0123456789-"
MAX_REPEATS = 20


class Bad(Exception):
    pass


class Item:
    """One item of a target or result: a sound, "@" or a class."""

    def __init__(self, kind: str, sound: str, members: list[str]):
        self.kind = kind
        self.sound = sound
        self.members = members


class Element:
    """One element of a place: "one", "opt", "star" or "edge"."""

    def __init__(self, kind: str, choices: list[set[str]]):
        self.kind = kind
        self.choices = choices


class Place:
    def __init__(self, left: list[Element], right: list[Element]):
        self.left = left
        self.right = right


class Rule:
    def __init__(self, name: str, repeat: bool):
        self.name = name
        self.repeat = repeat
        self.target: list[Item] = []
        self.result: list[Item] = []
        self.wanted: list[Place] = []
        self.unwanted: list[Place] = []


class Laws:
    def __init__(self):
        self.sounds: set[str] = set()
        self.longest = 1
        self.classes: dict[str, list[str]] = {}
        self.rules: list[Rule] = []
        self.rule_names: set[str] = set()
        self.stages: list[str] = []
        # For each stage the number of rules above it.
        self.stage_at: list[int] = []
        self.sounds_closed = False


def require(condition: bool) -> None:
    if not condition:
        raise Bad()


def all_in(text: str, allowed: str) -> bool:
    if text == "":
        return False
    for ch in text:
        if ch not in allowed:
            return False
    return True


def split_words(line: str) -> list[str]:
    return [w for w in line.replace("\t", " ").split(" ") if w != ""]


def split_sounds(letters: str, laws: Laws) -> list[str]:
    result: list[str] = []
    position = 0
    while position < len(letters):
        length = min(laws.longest, len(letters) - position)
        while length > 1 and letters[position:position + length] not in laws.sounds:
            length -= 1
        result.append(letters[position:position + length])
        position += length
    return result


def tokenize(pattern: str, laws: Laws) -> list[str]:
    """Sounds, class names and the marks of a pattern; ")*" is one mark."""
    tokens: list[str] = []
    position = 0
    while position < len(pattern):
        ch = pattern[position]
        if ch == " " or ch == "\t":
            position += 1
        elif ch in LOWER:
            end = position
            while end < len(pattern) and pattern[end] in LOWER:
                end += 1
            tokens.extend(split_sounds(pattern[position:end], laws))
            position = end
        elif pattern[position:position + 2] == ")*":
            tokens.append(")*")
            position += 2
        else:
            require(ch in CAPITALS or ch in "@0()#")
            require(ch not in CAPITALS or ch in laws.classes)
            tokens.append(ch)
            position += 1
    return tokens


def is_sound(token: str) -> bool:
    return token[0] in LOWER


def parse_items(tokens: list[str], laws: Laws, allow_at: bool) -> list[Item]:
    require(len(tokens) > 0)
    if len(tokens) == 1 and tokens[0] == "0":
        return []
    items: list[Item] = []
    for token in tokens:
        if is_sound(token):
            items.append(Item("sound", token, []))
        elif token in laws.classes:
            items.append(Item("class", "", laws.classes[token]))
        else:
            require(token == "@" and allow_at)
            items.append(Item("all", "", []))
    return items


def choice_of(token: str, laws: Laws) -> set[str]:
    if is_sound(token):
        return {token}
    require(token in laws.classes)
    return set(laws.classes[token])


def parse_side(tokens: list[str], laws: Laws, is_left: bool) -> list[Element]:
    elements: list[Element] = []
    position = 0
    while position < len(tokens):
        token = tokens[position]
        if token == "#":
            require(position == 0 if is_left else position == len(tokens) - 1)
            elements.append(Element("edge", []))
            position += 1
        elif token == "(":
            position += 1
            choices: list[set[str]] = []
            while position < len(tokens) and tokens[position] != ")" and tokens[position] != ")*":
                choices.append(choice_of(tokens[position], laws))
                position += 1
            require(position < len(tokens) and len(choices) > 0)
            kind = "star" if tokens[position] == ")*" else "opt"
            elements.append(Element(kind, choices))
            position += 1
        else:
            elements.append(Element("one", [choice_of(token, laws)]))
            position += 1
    return elements


def parse_places(text: str, laws: Laws) -> list[Place]:
    places: list[Place] = []
    for part in text.split(","):
        sides = part.split("_")
        require(len(sides) == 2)
        left = parse_side(tokenize(sides[0], laws), laws, True)
        right = parse_side(tokenize(sides[1], laws), laws, False)
        places.append(Place(left, right))
    return places


def parse_change(rule: Rule, change: str, laws: Laws) -> None:
    halves = change.split(">")
    require(len(halves) == 2)
    rest = halves[1]
    excluded = rest.split("!")
    require(len(excluded) <= 2)
    included = excluded[0].split("/")
    require(len(included) <= 2)
    target_tokens = tokenize(halves[0], laws)
    result_tokens = tokenize(included[0], laws)
    rule.target = parse_items(target_tokens, laws, False)
    rule.result = parse_items(result_tokens, laws, True)
    if len(included) == 2:
        rule.wanted = parse_places(included[1], laws)
    if len(excluded) == 2:
        require("/" not in excluded[1])
        rule.unwanted = parse_places(excluded[1], laws)
    target_classes = [item for item in rule.target if item.kind == "class"]
    result_classes = [item for item in rule.result if item.kind == "class"]
    require(len(result_classes) <= len(target_classes))
    for i in range(len(result_classes)):
        require(len(result_classes[i].members) == len(target_classes[i].members))
    if len(rule.target) == 0:
        require(len(included) == 2)
        for item in rule.result:
            require(item.kind == "sound")


def parse_sounds(words: list[str], laws: Laws) -> None:
    require(not laws.sounds_closed and len(words) >= 2)
    for word in words[1:]:
        require(len(word) >= 2 and all_in(word, LOWER))
        laws.sounds.add(word)
        laws.longest = max(laws.longest, len(word))


def parse_class(words: list[str], laws: Laws) -> None:
    laws.sounds_closed = True
    require(len(words) >= 4 and words[2] == "=")
    name = words[1]
    require(len(name) == 1 and name in CAPITALS and name not in laws.classes)
    members: list[str] = []
    seen: set[str] = set()
    for word in words[3:]:
        added: list[str] = []
        if word in laws.classes:
            added = laws.classes[word]
        else:
            require(all_in(word, LOWER) and (len(word) == 1 or word in laws.sounds))
            added = [word]
        for sound in added:
            require(sound not in seen)
            seen.add(sound)
            members.append(sound)
    laws.classes[name] = members


def parse_rule(line: str, laws: Laws) -> None:
    laws.sounds_closed = True
    colon = line.find(":")
    require(colon >= 0)
    head = split_words(line[:colon])
    require(len(head) == 2 or (len(head) == 3 and head[2] == "repeat"))
    require(head[0] == "rule")
    name = head[1]
    require(all_in(name, NAME_CHARS) and name not in laws.rule_names)
    rule = Rule(name, len(head) == 3)
    parse_change(rule, line[colon + 1:], laws)
    laws.rules.append(rule)
    laws.rule_names.add(name)


def parse_line(line: str, laws: Laws) -> None:
    words = split_words(line)
    keyword = words[0]
    if keyword == "sounds":
        parse_sounds(words, laws)
    elif keyword == "class":
        parse_class(words, laws)
    elif keyword == "stage":
        require(len(words) == 2)
        require(all_in(words[1], NAME_CHARS) and words[1] not in laws.stages)
        laws.stages.append(words[1])
        laws.stage_at.append(len(laws.rules))
    else:
        parse_rule(line, laws)


# ---------------------------------------------------------------- applying

def step_back(positions: set[int], choice: set[str], word: list[str]) -> set[int]:
    return {p - 1 for p in positions if p > 0 and word[p - 1] in choice}


def step_on(positions: set[int], choice: set[str], word: list[str]) -> set[int]:
    return {p + 1 for p in positions if p < len(word) and word[p] in choice}


def pass_group(positions: set[int], choices: list[set[str]], word: list[str],
               backwards: bool) -> set[int]:
    current = positions
    if backwards:
        for i in range(len(choices) - 1, -1, -1):
            current = step_back(current, choices[i], word)
    else:
        for choice in choices:
            current = step_on(current, choice, word)
    return current


def side_fits(elements: list[Element], word: list[str], start: int, backwards: bool) -> bool:
    positions = {start}
    count = len(elements)
    for i in range(count):
        element = elements[count - 1 - i] if backwards else elements[i]
        if element.kind == "edge":
            edge = 0 if backwards else len(word)
            positions = {p for p in positions if p == edge}
        elif element.kind == "one":
            positions = pass_group(positions, element.choices, word, backwards)
        elif element.kind == "opt":
            positions = positions | pass_group(positions, element.choices, word, backwards)
        else:
            fresh = positions
            while len(fresh) > 0:
                fresh = pass_group(fresh, element.choices, word, backwards) - positions
                positions = positions | fresh
        if len(positions) == 0:
            return False
    return True


def some_place_fits(places: list[Place], word: list[str], first: int, after: int) -> bool:
    for place in places:
        if side_fits(place.left, word, first, True) and side_fits(place.right, word, after, False):
            return True
    return False


def place_allows(rule: Rule, word: list[str], first: int, after: int) -> bool:
    if len(rule.wanted) > 0 and not some_place_fits(rule.wanted, word, first, after):
        return False
    return not some_place_fits(rule.unwanted, word, first, after)


def target_at(rule: Rule, word: list[str], position: int) -> bool:
    if position + len(rule.target) > len(word):
        return False
    for i in range(len(rule.target)):
        item = rule.target[i]
        sound = word[position + i]
        if item.kind == "sound":
            if sound != item.sound:
                return False
        elif sound not in item.members:
            return False
    return True


def replacement(rule: Rule, word: list[str], position: int) -> list[str]:
    found: list[int] = []
    for i in range(len(rule.target)):
        item = rule.target[i]
        if item.kind == "class":
            found.append(item.members.index(word[position + i]))
    output: list[str] = []
    used = 0
    for item in rule.result:
        if item.kind == "sound":
            output.append(item.sound)
        elif item.kind == "class":
            output.append(item.members[found[used]])
            used += 1
        else:
            output.extend(word[position:position + len(rule.target)])
    return output


def apply_once(rule: Rule, word: list[str]) -> list[str]:
    output: list[str] = []
    size = len(rule.target)
    position = 0
    if size == 0:
        while position <= len(word):
            if place_allows(rule, word, position, position):
                output.extend(replacement(rule, word, position))
            if position < len(word):
                output.append(word[position])
            position += 1
        return output
    while position < len(word):
        if target_at(rule, word, position) and place_allows(rule, word, position, position + size):
            output.extend(replacement(rule, word, position))
            position += size
        else:
            output.append(word[position])
            position += 1
    return output


def apply_rule(rule: Rule, letters: str, laws: Laws) -> str:
    current = letters
    times = MAX_REPEATS if rule.repeat else 1
    for _ in range(times):
        following = "".join(apply_once(rule, split_sounds(current, laws)))
        if following == current:
            break
        current = following
    return current


def distance(first: list[str], second: list[str]) -> int:
    previous: list[int] = []
    for j in range(len(second) + 1):
        previous.append(j)
    for i in range(len(first)):
        current = [i + 1]
        for j in range(len(second)):
            cost = 0 if first[i] == second[j] else 1
            current.append(min(previous[j] + cost, previous[j + 1] + 1, current[j] + 1))
        previous = current
    return previous[len(second)]


# ---------------------------------------------------------------- the program

class Entry:
    def __init__(self, word: str, attested: str, gloss: str):
        self.word = word
        self.attested = attested
        self.gloss = gloss


def parse_entry(words: list[str]) -> Entry:
    require(all_in(words[0], LOWER))
    attested = ""
    rest = 1
    if len(words) > 1 and words[1] == "=":
        require(len(words) > 2 and all_in(words[2], LOWER))
        attested = words[2]
        rest = 3
    return Entry(words[0], attested, " ".join(words[rest:]))


def shown(form: str) -> str:
    return form if form != "" else "-"


def report(laws: Laws, entries: list[Entry], trace: bool) -> None:
    print(" > ".join(["Word"] + laws.stages + ["Result"]))
    changes = [0] * len(laws.rules)
    results: list[str] = []
    sources: dict[str, list[str]] = {}
    seen: set[tuple[str, str]] = set()
    changed = 0
    attested = 0
    right = 0
    for entry in entries:
        form = entry.word
        forms = [shown(form)]
        steps: list[str] = []
        stage = 0
        for number in range(len(laws.rules) + 1):
            while stage < len(laws.stages) and laws.stage_at[stage] == number:
                forms.append(shown(form))
                stage += 1
            if number == len(laws.rules):
                break
            rule = laws.rules[number]
            following = apply_rule(rule, form, laws)
            if following != form:
                changes[number] += 1
                steps.append("    " + rule.name + ": " + shown(form) + " > " + shown(following))
                form = following
        forms.append(shown(form))
        line = " > ".join(forms)
        if entry.attested != "":
            attested += 1
            if form == entry.attested:
                right += 1
                line += " = ok"
            else:
                off = distance(split_sounds(form, laws), split_sounds(entry.attested, laws))
                line += " = " + entry.attested + " off by " + str(off)
        if entry.gloss != "":
            line += " '" + entry.gloss + "'"
        print(line)
        if trace:
            for step in steps:
                print(step)
        if form != entry.word:
            changed += 1
        if form not in sources:
            results.append(form)
            sources[form] = []
        if (form, entry.word) not in seen:
            seen.add((form, entry.word))
            sources[form].append(entry.word)
    print("")
    print("Rules")
    for number in range(len(laws.rules)):
        print(laws.rules[number].name + ": " + str(changes[number]))
    merged = [form for form in results if len(sources[form]) > 1]
    if len(merged) > 0:
        print("")
        print("Merged")
        for form in merged:
            print(shown(form) + ": " + ", ".join(sources[form]))
    print("")
    print("Total: " + str(len(entries)) + " words, " + str(changed) + " changed, "
          + str(attested) + " attested, " + str(right) + " ok")


def read_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def main() -> int:
    arguments = sys.argv[1:]
    trace = False
    if len(arguments) > 0 and arguments[0] == "-t":
        trace = True
        arguments = arguments[1:]
    usage = len(arguments) < 1 or len(arguments) > 2
    for argument in arguments:
        if argument.startswith("-"):
            usage = True
    if usage:
        sys.stderr.write("usage: soundlaw.py [-t] RULES [WORDS]\n")
        return 2
    rules_text = ""
    words_text = ""
    try:
        rules_text = read_text(arguments[0])
        if len(arguments) == 2:
            words_text = read_text(arguments[1])
        else:
            words_text = sys.stdin.read()
    except OSError:
        sys.stderr.write("cannot read a file\n")
        return 2
    laws = Laws()
    lines = rules_text.split("\n")
    for index in range(len(lines)):
        line = lines[index].split(";")[0]
        if len(split_words(line)) == 0:
            continue
        try:
            parse_line(line, laws)
        except Bad:
            print("rules line " + str(index + 1) + ": error")
            return 1
    entries: list[Entry] = []
    lines = words_text.split("\n")
    for index in range(len(lines)):
        words = split_words(lines[index])
        if len(words) == 0:
            continue
        try:
            entries.append(parse_entry(words))
        except Bad:
            print("words line " + str(index + 1) + ": error")
            return 1
    report(laws, entries, trace)
    return 0


sys.exit(main())
