import sys

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_CHARS = LOWER + UPPER + "0123456789-"
MARKS = ">/!,_#()*@0"


class Bad(Exception):
    pass


def require(condition):
    if not condition:
        raise Bad()


def blank_parts(line):
    parts = []
    for part in line.replace("\t", " ").split(" "):
        if part != "":
            parts.append(part)
    return parts


def all_in(word, chars):
    if word == "":
        return False
    for c in word:
        if c not in chars:
            return False
    return True


class Language:
    """Everything a rules file declares."""

    def __init__(self):
        self.sounds = set()  # those of two or more letters
        self.longest = 1
        self.classes = {}
        self.rules = []
        self.stages = []     # names, each with the number of rules above it
        self.positions = []

    def split(self, word):
        result = []
        i = 0
        length = len(word)
        while i < length:
            size = min(self.longest, length - i)
            while size > 1 and word[i:i + size] not in self.sounds:
                size -= 1
            result.append(word[i:i + size])
            i += size
        return result


class Token:
    def __init__(self, kind, text, glued):
        self.kind = kind    # "sound", "class" or a mark
        self.text = text
        self.glued = glued  # no blank before it


def tokenize(language, text):
    tokens = []
    i = 0
    glued = False
    while i < len(text):
        c = text[i]
        if c == " " or c == "\t":
            glued = False
            i += 1
            continue
        if c in LOWER:
            j = i
            while j < len(text) and text[j] in LOWER:
                j += 1
            for sound in language.split(text[i:j]):
                tokens.append(Token("sound", sound, glued))
                glued = True
            i = j
            continue
        if c in UPPER:
            require(c in language.classes)
            tokens.append(Token("class", c, glued))
        else:
            require(c in MARKS)
            tokens.append(Token(c, c, glued))
        glued = True
        i += 1
    return tokens


class Item:
    """One item of a pattern: the sounds that fit it."""

    def __init__(self, members, class_name):
        self.members = members
        self.fits = set(members)
        self.class_name = class_name  # empty for a sound


def make_item(language, token):
    if token.kind == "class":
        return Item(language.classes[token.text], token.text)
    require(token.kind == "sound")
    return Item([token.text], "")


class Element:
    """A part of a place: one item, or a group in parentheses."""

    def __init__(self, items, optional, repeated):
        self.items = items
        self.optional = optional
        self.repeated = repeated


class Place:
    def __init__(self):
        self.left = []   # from the target outwards
        self.right = []
        self.left_edge = False
        self.right_edge = False


def parse_side(language, tokens, place, is_left):
    elements = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token.kind == "#":
            if is_left:
                require(i == 0)
                place.left_edge = True
            else:
                require(i == len(tokens) - 1)
                place.right_edge = True
            i += 1
        elif token.kind == "(":
            items = []
            i += 1
            while i < len(tokens) and tokens[i].kind != ")":
                items.append(make_item(language, tokens[i]))
                i += 1
            require(i < len(tokens) and len(items) > 0)
            i += 1
            repeated = i < len(tokens) and tokens[i].kind == "*" and tokens[i].glued
            if repeated:
                i += 1
            if is_left:
                items.reverse()
            elements.append(Element(items, True, repeated))
        else:
            elements.append(Element([make_item(language, token)], False, False))
            i += 1
    if is_left:
        elements.reverse()
    return elements


def parse_places(language, tokens):
    groups = [[]]
    for token in tokens:
        if token.kind == ",":
            groups.append([])
        else:
            groups[-1].append(token)
    places = []
    for group in groups:
        marks = [i for i in range(len(group)) if group[i].kind == "_"]
        require(len(marks) == 1)
        middle = marks[0]
        place = Place()
        place.left = parse_side(language, group[:middle], place, True)
        place.right = parse_side(language, group[middle + 1:], place, False)
        places.append(place)
    return places


class Output:
    """One item of a result."""

    def __init__(self, kind, sound):
        self.kind = kind  # "sound", "@" or "class"
        self.sound = sound
        self.position = 0  # in the target, of the class that belongs to it
        self.source = []
        self.values = []


class Rule:
    def __init__(self, name, repeating):
        self.name = name
        self.repeating = repeating
        self.target = []
        self.result = []
        self.places = []
        self.exceptions = []
        self.count = 0


def index_of_mark(tokens, kind):
    found = [i for i in range(len(tokens)) if tokens[i].kind == kind]
    require(len(found) <= 1)
    if len(found) == 0:
        return -1
    return found[0]


def parse_change(language, rule, tokens):
    arrow = index_of_mark(tokens, ">")
    slash = index_of_mark(tokens, "/")
    bang = index_of_mark(tokens, "!")
    require(arrow >= 0)
    end = len(tokens)
    if bang >= 0:
        require(bang > arrow and bang > slash)
        rule.exceptions = parse_places(language, tokens[bang + 1:])
        end = bang
    if slash >= 0:
        require(slash > arrow)
        rule.places = parse_places(language, tokens[slash + 1:end])
        end = slash
    target = tokens[:arrow]
    result = tokens[arrow + 1:end]
    require(len(target) > 0 and len(result) > 0)
    inserting = len(target) == 1 and target[0].kind == "0"
    if inserting:
        require(slash >= 0)
    else:
        rule.target = [make_item(language, token) for token in target]
    if len(result) == 1 and result[0].kind == "0":
        return
    classes = [i for i in range(len(rule.target)) if rule.target[i].class_name != ""]
    used = 0
    for token in result:
        if token.kind == "sound":
            rule.result.append(Output("sound", token.text))
        elif token.kind == "@":
            require(not inserting)
            rule.result.append(Output("@", ""))
        else:
            require(token.kind == "class" and used < len(classes))
            output = Output("class", "")
            output.position = classes[used]
            output.source = rule.target[output.position].members
            output.values = language.classes[token.text]
            require(len(output.source) == len(output.values))
            used += 1
            rule.result.append(output)


class Reader:
    """Reads a rules file line by line."""

    def __init__(self):
        self.language = Language()
        self.started = False  # a class or rule line has been seen
        self.rule_names = set()

    def line(self, text):
        parts = blank_parts(text)
        keyword = parts[0]
        if keyword.startswith("rule"):
            self.rule(text)
        elif keyword == "sounds":
            require(not self.started and len(parts) > 1)
            for sound in parts[1:]:
                require(len(sound) >= 2 and all_in(sound, LOWER))
                self.language.sounds.add(sound)
                self.language.longest = max(self.language.longest, len(sound))
        elif keyword == "class":
            self.add_class(parts)
        else:
            require(keyword == "stage" and len(parts) == 2)
            name = parts[1]
            require(all_in(name, NAME_CHARS) and name not in self.language.stages)
            self.language.stages.append(name)
            self.language.positions.append(len(self.language.rules))

    def add_class(self, parts):
        language = self.language
        self.started = True
        require(len(parts) >= 4 and parts[2] == "=")
        name = parts[1]
        require(len(name) == 1 and name in UPPER and name not in language.classes)
        members = []
        seen = set()
        for part in parts[3:]:
            if len(part) == 1 and part in UPPER:
                require(part in language.classes)
                added = language.classes[part]
            else:
                require(all_in(part, LOWER) and (len(part) == 1 or part in language.sounds))
                added = [part]
            for sound in added:
                require(sound not in seen)
                seen.add(sound)
                members.append(sound)
        language.classes[name] = members

    def rule(self, text):
        self.started = True
        colon = text.find(":")
        require(colon >= 0)
        head = blank_parts(text[:colon])
        require(len(head) == 2 or (len(head) == 3 and head[2] == "repeat"))
        require(head[0] == "rule")
        name = head[1]
        require(all_in(name, NAME_CHARS) and name not in self.rule_names)
        self.rule_names.add(name)
        rule = Rule(name, len(head) == 3)
        parse_change(self.language, rule, tokenize(self.language, text[colon + 1:]))
        self.language.rules.append(rule)


def read_rules(text):
    reader = Reader()
    number = 0
    for line in text.split("\n"):
        number += 1
        content = line.split(";")[0].strip(" \t")
        if content == "":
            continue
        try:
            reader.line(content)
        except Bad:
            print("rules line " + str(number) + ": error")
            sys.exit(1)
    return reader.language


class Word:
    def __init__(self, word, attested, gloss):
        self.word = word
        self.attested = attested
        self.gloss = gloss


def read_words(text):
    words = []
    number = 0
    for line in text.split("\n"):
        number += 1
        parts = blank_parts(line)
        if len(parts) == 0:
            continue
        attested = ""
        rest = 1
        good = all_in(parts[0], LOWER)
        if len(parts) > 1 and parts[1] == "=":
            rest = 3
            if len(parts) > 2 and all_in(parts[2], LOWER):
                attested = parts[2]
            else:
                good = False
        if not good:
            print("words line " + str(number) + ": error")
            sys.exit(1)
        words.append(Word(parts[0], attested, " ".join(parts[rest:])))
    return words


def side_fits(sounds, start, step, elements, edge):
    """Whether the elements fit the sounds from start on, going by step."""
    length = len(sounds)
    reached = set()
    reached.add(start)
    for element in elements:
        frontier = reached
        while True:
            moved = frontier
            for item in element.items:
                following = set()
                for position in moved:
                    if position >= 0 and position < length and sounds[position] in item.fits:
                        following.add(position + step)
                moved = following
            if not element.optional:
                reached = moved
                break
            fresh = moved - reached
            reached = reached | fresh
            if not element.repeated or len(fresh) == 0:
                break
            frontier = fresh
        if len(reached) == 0:
            return False
    if edge:
        if step > 0:
            return length in reached
        return -1 in reached
    return True


def place_fits(places, sounds, start, end):
    for place in places:
        if side_fits(sounds, start - 1, -1, place.left, place.left_edge):
            if side_fits(sounds, end, 1, place.right, place.right_edge):
                return True
    return False


def rule_fits(rule, sounds, start):
    size = len(rule.target)
    if start + size > len(sounds):
        return False
    for k in range(size):
        if sounds[start + k] not in rule.target[k].fits:
            return False
    if len(rule.places) > 0 and not place_fits(rule.places, sounds, start, start + size):
        return False
    return not place_fits(rule.exceptions, sounds, start, start + size)


def replacement(rule, sounds, start, out):
    for output in rule.result:
        if output.kind == "sound":
            out.append(output.sound)
        elif output.kind == "@":
            for k in range(start, start + len(rule.target)):
                out.append(sounds[k])
        else:
            found = sounds[start + output.position]
            out.append(output.values[output.source.index(found)])


def apply_once(language, rule, word):
    sounds = language.split(word)
    out = []
    i = 0
    size = len(rule.target)
    if size == 0:
        for gap in range(len(sounds) + 1):
            if rule_fits(rule, sounds, gap):
                replacement(rule, sounds, gap, out)
            if gap < len(sounds):
                out.append(sounds[gap])
    else:
        while i < len(sounds):
            if rule_fits(rule, sounds, i):
                replacement(rule, sounds, i, out)
                i += size
            else:
                out.append(sounds[i])
                i += 1
    return "".join(out)


def apply_rule(language, rule, word):
    times = 20 if rule.repeating else 1
    for unused in range(times):
        following = apply_once(language, rule, word)
        if following == word:
            break
        word = following
    return word


def distance(first, second):
    previous = list(range(len(second) + 1))
    for i in range(len(first)):
        current = [i + 1]
        for j in range(len(second)):
            cost = previous[j] + (0 if first[i] == second[j] else 1)
            current.append(min(cost, previous[j + 1] + 1, current[j] + 1))
        previous = current
    return previous[-1]


def shown(form):
    if form == "":
        return "-"
    return form


class Derivation:
    def __init__(self):
        self.forms = []  # at each stage
        self.steps = []  # lines for -t
        self.changed_by = []
        self.result = ""


def derive(language, word):
    derivation = Derivation()
    form = word
    stage = 0
    for index in range(len(language.rules) + 1):
        while stage < len(language.stages) and language.positions[stage] == index:
            derivation.forms.append(form)
            stage += 1
        if index == len(language.rules):
            break
        rule = language.rules[index]
        following = apply_rule(language, rule, form)
        if following != form:
            derivation.changed_by.append(index)
            derivation.steps.append("    " + rule.name + ": " + shown(form) + " > " + shown(following))
            form = following
    derivation.result = form
    return derivation


def report(language, words, trace):
    print(" > ".join(["Word"] + language.stages + ["Result"]))
    cache = {}
    origins = {}
    results = []
    changed = 0
    attested = 0
    ok = 0
    for entry in words:
        if entry.word not in cache:
            cache[entry.word] = derive(language, entry.word)
        derivation = cache[entry.word]
        result = derivation.result
        forms = [entry.word] + derivation.forms + [result]
        line = " > ".join([shown(form) for form in forms])
        if entry.attested != "":
            attested += 1
            if result == entry.attested:
                ok += 1
                line += " = ok"
            else:
                steps = distance(language.split(result), language.split(entry.attested))
                line += " = " + entry.attested + " off by " + str(steps)
        if entry.gloss != "":
            line += " '" + entry.gloss + "'"
        print(line)
        if trace:
            for step in derivation.steps:
                print(step)
        for index in derivation.changed_by:
            language.rules[index].count += 1
        if result != entry.word:
            changed += 1
        if result not in origins:
            origins[result] = []
            results.append(result)
        if entry.word not in origins[result]:
            origins[result].append(entry.word)
    print("")
    print("Rules")
    for rule in language.rules:
        print(rule.name + ": " + str(rule.count))
    merged = [result for result in results if len(origins[result]) > 1]
    if len(merged) > 0:
        print("")
        print("Merged")
        for result in merged:
            print(shown(result) + ": " + ", ".join(origins[result]))
    print("")
    print("Total: %d words, %d changed, %d attested, %d ok" % (len(words), changed, attested, ok))


def decode(raw):
    return raw.decode("utf-8", "surrogateescape")


def main():
    args = sys.argv[1:]
    trace = False
    if len(args) > 0 and args[0] == "-t":
        trace = True
        args = args[1:]
    if len(args) < 1 or len(args) > 2:
        sys.stderr.write("usage: soundlaw.py [-t] RULES [WORDS]\n")
        sys.exit(2)
    rules_text = ""
    words_text = ""
    try:
        with open(args[0], "rb") as handle:
            rules_text = decode(handle.read())
        if len(args) == 2:
            with open(args[1], "rb") as handle:
                words_text = decode(handle.read())
        else:
            words_text = decode(sys.stdin.buffer.read())
    except OSError:
        sys.stderr.write("cannot read a file\n")
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    language = read_rules(rules_text)
    report(language, read_words(words_text), trace)


main()
