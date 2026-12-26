"""Checking a command line; nothing here looks at the store."""
from dataclasses import dataclass

from . import values
from .errors import UsageError
from .query import parse_query
from .reports.board import GROUPINGS
from .sorting import parse_sort


@dataclass
class Request:
    command: str
    store: str
    args: dict


def _choice(*choices):
    def parse(value):
        if value not in choices:
            raise values.Invalid("expected one of " + ", ".join(choices))
        return value
    return parse


def _folder(value):
    if not value or value.endswith("/"):
        raise values.Invalid("not a folder name: " + value)
    return value


def _owner_or_nobody(value):
    return values.word(value) if value else ""


_FIELDS = {"title": values.text, "priority": values.priority,
           "owner": _owner_or_nobody, "labels": values.labels,
           "status": values.status, "needs": values.numbers}


def _assignment(value):
    name, equals, rest = value.partition("=")
    if not equals or name not in _FIELDS:
        raise values.Invalid("not FIELD=VALUE: " + value)
    return name, _FIELDS[name](rest.strip())


_CHANGE = {"by": values.word, "on": values.date}

# command: (positional names, required options, optional options)
_SPECS = {
    "init": (("name",), {"people": values.people},
             {"labels": values.distinct_words}),
    "new": (("title",), _CHANGE,
            {"priority": values.priority, "owner": values.word,
             "labels": values.labels}),
    "set": (("id", "assignments..."), _CHANGE, {}),
    "say": (("id", "text"), _CHANGE, {}),
    "show": (("id",), {}, {"format": _choice("text", "markdown", "json")}),
    "list": (("query?",), {}, {"sort": parse_sort,
                               "format": _choice("table", "csv", "json")}),
    "board": (("query?",), {}, {"by": _choice(*GROUPINGS)}),
    "batch": ((), {}, {}),
}

_POSITIONALS = {"name": values.text, "title": values.text,
                "text": values.text, "id": values.number,
                "query": parse_query}


def _split(words):
    positionals, options = [], {}
    words = iter(words)
    for word in words:
        if not word.startswith("--"):
            positionals.append(word)
            continue
        name = word[2:]
        value = next(words, None)
        if name in options or value is None or value.startswith("-"):
            raise UsageError("bad option " + word)
        options[name] = value
    return positionals, options


def _positionals(names, words):
    result = {}
    if names and names[-1] == "assignments...":
        names, rest = names[:-1], words[len(names) - 1:]
        if not rest:
            raise UsageError("nothing to set")
        words = words[:len(names)]
        result["assignments"] = [_assignment(w) for w in rest]
    optional = bool(names) and names[-1] == "query?"
    if len(words) > len(names) or len(words) < len(names) - optional:
        raise UsageError("wrong number of arguments")
    for name, word in zip(names, words):
        name = name.rstrip("?")
        result[name] = _POSITIONALS[name](word)
    return result


def parse(argv, in_batch=False):
    if not argv or argv[0] not in _SPECS:
        raise UsageError("expected one of: " + ", ".join(_SPECS))
    command = argv[0]
    names, required, optional = _SPECS[command]
    words, options = _split(argv[1:])
    if in_batch and (command == "batch" or "store" in options):
        raise UsageError("not allowed in a batch")
    allowed = dict(required, store=_folder, **optional)
    unknown = set(options) - set(allowed)
    missing = set(required) - set(options)
    if unknown or missing:
        raise UsageError("unknown or missing option")
    try:
        args = _positionals(names, words)
        args.update((name, allowed[name](value))
                    for name, value in options.items())
    except values.Invalid as error:
        raise UsageError(str(error))
    return Request(command, args.pop("store", "issues"), args)
