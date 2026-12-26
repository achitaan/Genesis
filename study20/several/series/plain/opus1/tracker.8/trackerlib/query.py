"""The query language: tokens, a parser and the tests it builds."""
from trackerlib import values
from trackerlib.errors import refused
from trackerlib.errors import usage_error
from trackerlib.ownfields import is_field_name
from trackerlib.worktime import parse_time
from trackerlib.worktime import time_text

WORD_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
OPERATORS = ["!=", "<=", ">=", "=", "~", "<", ">"]
ORDERINGS = ["<", "<=", ">", ">="]
FIELDS = ["id", "title", "status", "priority", "owner", "due", "label", "needs", "created", "updated",
          "blocked", "worked"]
ORDERED_FIELDS = ["id", "priority", "due", "created", "updated", "worked"]


class Token:
    """`kind` is word, quoted, operator, ( or )."""

    def __init__(self, kind, text):
        self.kind = kind
        self.text = text


def operator_at(text, position):
    for operator in OPERATORS:
        if text.startswith(operator, position):
            return operator
    return ""


def tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        char = text[position]
        operator = operator_at(text, position)
        if char.isspace():
            position += 1
        elif char == "(" or char == ")":
            tokens.append(Token(char, char))
            position += 1
        elif operator != "":
            tokens.append(Token("operator", operator))
            position += len(operator)
        elif char == '"':
            end = text.find('"', position + 1)
            if end == -1:
                raise usage_error()
            tokens.append(Token("quoted", text[position + 1:end]))
            position = end + 1
        elif char in WORD_CHARS:
            end = position
            while end < len(text) and text[end] in WORD_CHARS:
                end += 1
            tokens.append(Token("word", text[position:end]))
            position = end
        else:
            raise usage_error()
    return tokens


class Node:
    """One node of a query. `kind` is and, or, not or compare."""

    def __init__(self, kind):
        self.kind = kind
        self.children = []
        self.field = ""
        self.operator = ""
        self.value = ""


def joined(kind, children):
    if len(children) == 1:
        return children[0]
    node = Node(kind)
    node.children = children
    return node


def check_comparison(field, operator, value):
    if field not in FIELDS:
        if is_field_name(field):
            return  # maybe an own field; check_with_project decides
        raise usage_error()
    if operator == "~" and field not in ["title", "owner", "label"]:
        raise usage_error()
    if operator in ORDERINGS and field not in ORDERED_FIELDS:
        raise usage_error()
    if field in ["id", "priority", "needs"] and values.parse_number(value) == 0:
        raise usage_error()
    if field == "status" and not values.is_name(value):
        raise usage_error()
    if field in ["created", "updated"] and not values.is_date(value):
        raise usage_error()
    if field == "due" and not values.is_date(value) and (value != "none" or operator in ORDERINGS):
        raise usage_error()
    if field == "worked" and value != "0m" and parse_time(value) == 0:
        raise usage_error()
    if field == "blocked" and value != "yes" and value != "no":
        raise usage_error()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.depth = 0

    def next_is(self, kind, text):
        if self.position >= len(self.tokens):
            return False
        token = self.tokens[self.position]
        return token.kind == kind and token.text == text

    def take(self):
        if self.position >= len(self.tokens):
            raise usage_error()
        token = self.tokens[self.position]
        self.position += 1
        return token

    def parse_or(self):
        children = [self.parse_and()]
        while self.next_is("word", "or"):
            self.position += 1
            children.append(self.parse_and())
        return joined("or", children)

    def parse_and(self):
        children = [self.parse_factor()]
        while self.next_is("word", "and"):
            self.position += 1
            children.append(self.parse_factor())
        return joined("and", children)

    def parse_factor(self):
        self.depth += 1
        if self.depth > 150:
            raise usage_error()
        if self.next_is("word", "not"):
            self.position += 1
            node = Node("not")
            node.children = [self.parse_factor()]
        elif self.next_is("(", "("):
            self.position += 1
            node = self.parse_or()
            if not self.next_is(")", ")"):
                raise usage_error()
            self.position += 1
        else:
            node = self.parse_comparison()
        self.depth -= 1
        return node

    def parse_comparison(self):
        field = self.take()
        operator = self.take()
        value = self.take()
        if field.kind != "word" or operator.kind != "operator":
            raise usage_error()
        if value.kind != "word" and value.kind != "quoted":
            raise usage_error()
        check_comparison(field.text, operator.text, value.text)
        node = Node("compare")
        node.field = field.text
        node.operator = operator.text
        node.value = value.text
        return node


def parse_query(text):
    parser = Parser(tokenize(text))
    node = parser.parse_or()
    if parser.position != len(parser.tokens):
        raise usage_error()
    return node


def order_holds(left, operator, right):
    """An ordering operator applied to two values of the same type."""
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


def texts_of(project, issue, field):
    """The texts that = and ~ look at."""
    if field == "title":
        return [issue.title]
    if field == "status":
        return [issue.status]
    if field == "owner":
        return [issue.owner if issue.owner != "" else "none"]
    if field == "due":
        return [issue.due if issue.due != "" else "none"]
    if field == "label":
        return issue.labels if len(issue.labels) > 0 else ["none"]
    if field == "needs":
        return [str(number) for number in issue.needs]
    if field == "id":
        return [str(issue.number)]
    if field == "priority":
        return [str(issue.priority)]
    if field == "created":
        return [issue.created()]
    if field == "updated":
        return [issue.updated()]
    if field == "blocked":
        return ["yes" if project.is_blocked(issue) else "no"]
    if field == "worked":
        return [time_text(issue.minutes())]
    value = issue.field_text(field)
    return [value if value != "" else "none"]


def compare_holds(node, project, issue):
    field = node.field
    operator = node.operator
    value = node.value
    if operator == "=":
        return value in texts_of(project, issue, field)
    if operator == "!=":
        return value not in texts_of(project, issue, field)
    if operator == "~":
        wanted = value.lower()
        for text in texts_of(project, issue, field):
            if wanted in text.lower():
                return True
        return False
    if field == "id":
        return order_holds(issue.number, operator, int(value))
    if field == "priority":
        return order_holds(issue.priority, operator, int(value))
    if field == "due":
        return issue.due != "" and order_holds(issue.due, operator, value)
    if field == "created":
        return order_holds(issue.created(), operator, value)
    if field == "updated":
        return order_holds(issue.updated(), operator, value)
    if field == "worked":
        return order_holds(issue.minutes(), operator, parse_time(value))
    own = project.field(field)
    present = issue.field_text(field)
    return present != "" and order_holds(own.rank(present), operator, own.rank(value))


def matches(node, project, issue):
    if node.kind == "compare":
        return compare_holds(node, project, issue)
    if node.kind == "not":
        return not matches(node.children[0], project, issue)
    for child in node.children:
        found = matches(child, project, issue)
        if node.kind == "or" and found:
            return True
        if node.kind == "and" and not found:
            return False
    return node.kind == "and"


def check_with_project(node, project):
    """Refuse comparisons that do not fit the statuses and own fields of the project."""
    for child in node.children:
        check_with_project(child, project)
    if node.kind == "compare" and node.field == "status":
        project.check_status(node.value)
    if node.kind == "compare" and node.field not in FIELDS:
        field = project.known_field(node.field)
        if not field.allows_comparison(node.operator, node.value):
            raise refused(node.field + " cannot be compared with " + node.operator + " " + node.value)


def find(project, query, with_archived=False):
    """The issues that the query (or None) selects, by number."""
    issues = [issue for issue in project.issues if with_archived or not issue.archived]
    if query is None:
        return issues
    check_with_project(query, project)
    return [issue for issue in issues if matches(query, project, issue)]
