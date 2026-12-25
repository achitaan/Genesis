"""Stage 1: reading the files and the form of their lines."""
import os

from items import is_name, item_range
from model import Failure, Line, Program


def read_text(path):
    """The text of a file, or None if it cannot be read."""
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8", "surrogateescape")
    except OSError:
        return None


def clean_path(path):
    """The path from the current folder without . and .. parts."""
    return os.path.relpath(path)


def parts_of(line):
    text = line.split("#")[0]
    return [part for part in text.replace("\t", " ").split(" ") if part != ""]


def parse_rule(line, parts):
    """Fills in a rule line; False if it has not the form of one."""
    words = parts[1:]
    if len(words) > 0 and words[-1] == "log":
        line.log = True
        words = words[:-1]
    if words.count("->") != 1 or words.count(":") != 1:
        return False
    arrow = words.index("->")
    colon = words.index(":")
    if colon < arrow:
        return False
    line.action = parts[0]
    line.sources = words[:arrow]
    line.targets = words[arrow + 1:colon]
    line.services = words[colon + 1:]
    return len(line.sources) > 0 and len(line.targets) > 0 and len(line.services) > 0


class Loader:
    def __init__(self):
        self.program = Program()
        self.seen = set()

    def load(self, path, text):
        program = self.program
        self.seen.add(path)
        file_number = len(program.files)
        program.files.append(path)
        policy = None
        number = 0
        for source in text.split("\n"):
            number += 1
            parts = parts_of(source)
            if len(parts) == 0:
                continue
            place = path + ":" + str(number)
            if policy is not None:
                if len(parts) == 1 and parts[0] == "}":
                    policy = None
                else:
                    self.body_line(policy, parts, Line("rule", file_number, number, place))
            elif parts[0] == "policy":
                policy = self.policy_line(parts, Line("policy", file_number, number, place))
            elif parts[0] == "include":
                self.include_line(path, parts, file_number, number)
            else:
                self.definition_line(parts, Line(parts[0], file_number, number, place))
        if policy is not None:
            self.syntax_error(policy)

    def syntax_error(self, line):
        for failure in self.program.syntax_errors:
            if failure.file_number == line.file_number and failure.number == line.number:
                return
        self.program.syntax_errors.append(
            Failure(line.file_number, line.number, line.place, "syntax error"))

    def policy_line(self, parts, line):
        good = (len(parts) == 5 and is_name(parts[1]) and parts[2] == "default"
                and (parts[3] == "allow" or parts[3] == "deny") and parts[4] == "{")
        if good:
            line.name = parts[1]
            line.action = parts[3]
            self.program.lines.append(line)
        else:
            self.syntax_error(line)
        return line

    def body_line(self, policy, parts, line):
        if parts[0] == "use" and len(parts) == 2 and is_name(parts[1]):
            line.kind = "use"
            line.name = parts[1]
        elif not ((parts[0] == "allow" or parts[0] == "deny") and parse_rule(line, parts)):
            self.syntax_error(line)
            return
        policy.body.append(line)
        self.program.lines.append(line)
        self.check_items(line)

    def definition_line(self, parts, line):
        if ((parts[0] != "address" and parts[0] != "service") or len(parts) < 4
                or not is_name(parts[1]) or parts[2] != "="):
            self.syntax_error(line)
            return
        line.name = parts[1]
        line.items = parts[3:]
        self.program.lines.append(line)
        self.check_items(line)

    def check_items(self, line):
        for kind, items in line.item_lists():
            for item in items:
                word = item
                if word.startswith("!"):
                    word = word[1:]
                if not is_name(word) and item_range(word, kind) is None:
                    self.program.item_errors.append(Failure(
                        line.file_number, line.number, line.place, "bad item " + item))
                    return

    def include_line(self, path, parts, file_number, number):
        place = path + ":" + str(number)
        if len(parts) != 2:
            self.syntax_error(Line("include", file_number, number, place))
            return
        target = clean_path(os.path.join(os.path.dirname(path), parts[1]))
        if target in self.seen:
            return
        text = read_text(target)
        if text is None:
            self.program.item_errors.append(
                Failure(file_number, number, place, "cannot read " + target))
        else:
            self.load(target, text)


def load_program(path, text):
    loader = Loader()
    loader.load(path, text)
    return loader.program
