"""Text user-interface form validator.

The input describes screens of fields, then fills them in as a user would:

    form NAME "Title"
    field NAME TYPE [OPTION...]       TYPE: text, int, decimal, date, choice, check
        options: required  label="..."  min=N  max=N  length=A..B
                 pattern="regex"  values=a,b,c  default=...
                 when=FIELD:VALUE  (shown only if FIELD has VALUE)
    check "MESSAGE" FIELD OP FIELD    cross-field rule, OP: < <= = !=
    end
    open NAME                         start filling in a form
    set FIELD VALUE... / clear FIELD
    next / back                       move the cursor over the visible fields
    type VALUE...                     set the field under the cursor
    show / submit
"""

import operator
import re
import shlex
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

BOX_WIDTH = 58
VALUE_WIDTH = 20
TICKED = ("yes", "y", "on", "x")
COMPARISONS: dict[str, Callable[[Any, Any], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    "!=": operator.ne,
}


class FormError(Exception):
    """A mistake in a form definition or a command."""


class InvalidValue(ValueError):
    """A field value the user has to correct."""


# --------------------------------------------------------------- field types


def convert_int(text: str) -> int:
    if not re.fullmatch(r"[+-]?\d+", text):
        raise InvalidValue("must be a whole number")
    return int(text)


def convert_decimal(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise InvalidValue("must be a number") from None
    if not value.is_finite():
        raise InvalidValue("must be a number")
    return value


def convert_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InvalidValue("must be a date like 2025-01-31") from None


def convert_check(text: str) -> bool:
    lowered = text.lower()
    if lowered in TICKED:
        return True
    if lowered in ("no", "n", "off"):
        return False
    raise InvalidValue("must be yes or no")


CONVERTERS: dict[str, Callable[[str], Any]] = {
    "text": str,
    "choice": str,
    "int": convert_int,
    "decimal": convert_decimal,
    "date": convert_date,
    "check": convert_check,
}
RANGED_TYPES = ("int", "decimal", "date")

Validator = Callable[[Any], None]


def at_least(bound: Any) -> Validator:
    def validate(value: Any) -> None:
        if value < bound:
            raise InvalidValue(f"must be at least {bound}")

    return validate


def at_most(bound: Any) -> Validator:
    def validate(value: Any) -> None:
        if value > bound:
            raise InvalidValue(f"must be at most {bound}")

    return validate


def length_between(low: int, high: int) -> Validator:
    def validate(value: str) -> None:
        if not low <= len(value) <= high:
            raise InvalidValue(f"must have {low} to {high} characters, has {len(value)}")

    return validate


def matches(pattern: re.Pattern[str]) -> Validator:
    def validate(value: str) -> None:
        if not pattern.fullmatch(value):
            raise InvalidValue("has the wrong format")

    return validate


def one_of(choices: list[str]) -> Validator:
    def validate(value: str) -> None:
        if value not in choices:
            raise InvalidValue(f"must be one of {', '.join(choices)}")

    return validate


# --------------------------------------------------------------- definitions


@dataclass
class Field:
    name: str
    kind: str
    label: str
    required: bool = False
    default: str = ""
    validators: list[Validator] = field(default_factory=list)
    shown_when: Optional[tuple[str, str]] = None

    def parse(self, text: str) -> Any:
        """Convert and validate raw text; None stands for an empty field."""
        if not text:
            if self.required:
                raise InvalidValue("is required")
            return None
        value = CONVERTERS[self.kind](text)
        if self.kind == "check" and self.required and not value:
            raise InvalidValue("must be ticked")
        for validator in self.validators:
            validator(value)
        return value


@dataclass(frozen=True)
class CrossCheck:
    message: str
    left: str
    symbol: str
    right: str

    def holds(self, values: dict[str, Any]) -> bool:
        """Checks with a missing side pass; required fields report that."""
        left, right = values.get(self.left), values.get(self.right)
        if left is None or right is None:
            return True
        return COMPARISONS[self.symbol](left, right)


@dataclass
class Form:
    name: str
    title: str
    fields: dict[str, Field] = field(default_factory=dict)
    checks: list[CrossCheck] = field(default_factory=list)

    def field(self, name: str) -> Field:
        if name not in self.fields:
            raise FormError(f"form {self.name} has no field {name!r}")
        return self.fields[name]

    def add_field(self, args: list[str]) -> None:
        if len(args) < 2:
            raise FormError("usage: field NAME TYPE [OPTION...]")
        name, kind, *options = args
        if kind not in CONVERTERS:
            raise FormError(f"unknown field type {kind!r}")
        if name in self.fields:
            raise FormError(f"field {name!r} is defined twice")
        new = Field(name, kind, label=name.replace("_", " ").capitalize())
        for option in options:
            key, _, value = option.partition("=")
            self.apply_option(new, key, value)
        if kind == "choice" and not new.validators:
            raise FormError(f"choice field {name!r} needs values=...")
        if new.default:
            try:
                new.parse(new.default)
            except InvalidValue as error:
                raise FormError(f"default of {name!r} {error}") from error
        self.fields[name] = new

    def apply_option(self, target: Field, key: str, value: str) -> None:
        match key:
            case "required":
                target.required = True
            case "label" | "default":
                setattr(target, key, value)
            case "min" | "max" if target.kind in RANGED_TYPES:
                try:
                    bound = CONVERTERS[target.kind](value)
                except InvalidValue as error:
                    raise FormError(f"{key} {error}") from error
                target.validators.append(at_least(bound) if key == "min" else at_most(bound))
            case "length" if target.kind == "text":
                limits = re.fullmatch(r"(\d+)\.\.(\d+)", value)
                if limits is None:
                    raise FormError("length is written as length=A..B")
                target.validators.append(length_between(int(limits[1]), int(limits[2])))
            case "pattern" if target.kind == "text":
                try:
                    target.validators.append(matches(re.compile(value)))
                except re.error as error:
                    raise FormError(f"bad pattern: {error}") from error
            case "values" if target.kind == "choice":
                target.validators.append(one_of(value.split(",")))
            case "when":
                other, _, wanted = value.partition(":")
                self.field(other)
                target.shown_when = (other, wanted)
            case _:
                raise FormError(f"option {key!r} does not suit a {target.kind} field")

    def add_check(self, args: list[str]) -> None:
        match args:
            case [message, left, symbol, right] if symbol in COMPARISONS:
                if self.field(left).kind != self.field(right).kind:
                    raise FormError("a check must compare fields of the same type")
                self.checks.append(CrossCheck(message, left, symbol, right))
            case _:
                raise FormError('usage: check "MESSAGE" FIELD OP FIELD')


# ------------------------------------------------------------------ sessions


class FormSession:
    """One user filling in one form."""

    def __init__(self, form: Form) -> None:
        self.form = form
        self.entries = {name: item.default for name, item in form.fields.items()}
        self.touched: set[str] = set()
        self.cursor = next(iter(form.fields))

    def visible(self) -> list[Field]:
        shown: dict[str, Field] = {}
        for item in self.form.fields.values():
            if item.shown_when is not None:
                other, wanted = item.shown_when
                if other not in shown or self.entries[other] != wanted:
                    continue
            shown[item.name] = item
        return list(shown.values())

    def move(self, step: int) -> Field:
        names = [item.name for item in self.visible()]
        position = min(max(names.index(self.cursor) + step, 0), len(names) - 1)
        self.cursor = names[position]
        return self.form.fields[self.cursor]

    def set(self, name: str, text: str) -> Optional[str]:
        """Store raw text and return the error message, if any."""
        item = self.form.field(name)
        if item not in self.visible():
            raise FormError(f"field {name!r} is hidden")
        self.entries[name] = text
        self.touched.add(name)
        self.cursor = name
        return self.error_of(item)

    def error_of(self, item: Field) -> Optional[str]:
        try:
            item.parse(self.entries[item.name])
        except InvalidValue as error:
            return f"{item.label} {error}"
        return None

    def problems(self) -> list[str]:
        visible = self.visible()
        errors = [message for item in visible if (message := self.error_of(item))]
        if not errors:
            values = self.values()
            errors = [check.message for check in self.form.checks if not check.holds(values)]
        return errors

    def values(self) -> dict[str, Any]:
        return {item.name: item.parse(self.entries[item.name]) for item in self.visible()}

    def render(self) -> Iterator[str]:
        visible = self.visible()
        label_width = max(len(item.label) for item in visible) + 1
        yield f"+{f' {self.form.title} ':-^{BOX_WIDTH}}+"
        for item in visible:
            pointer = ">" if item.name == self.cursor else " "
            label = item.label + ("*" if item.required else "")
            text = f"{pointer} {label:<{label_width}} {self.render_value(item)}"
            if item.name in self.touched and self.error_of(item):
                text += " !"
            yield f"|{text:<{BOX_WIDTH}}|"
        yield f"+{'-' * BOX_WIDTH}+"

    def render_value(self, item: Field) -> str:
        entry = self.entries[item.name]
        if item.kind == "check":
            return "[x]" if entry.lower() in TICKED else "[ ]"
        if len(entry) > VALUE_WIDTH:
            entry = entry[: VALUE_WIDTH - 3] + "..."
        return f"[{entry:_<{VALUE_WIDTH}}]"


class Application:
    def __init__(self) -> None:
        self.forms: dict[str, Form] = {}
        self.draft: Optional[Form] = None
        self.active: Optional[FormSession] = None

    @property
    def session(self) -> FormSession:
        if self.active is None:
            raise FormError("no form is open")
        return self.active

    def execute(self, line: str) -> Iterator[str]:
        try:
            command, *args = shlex.split(line)
        except ValueError as error:
            raise FormError(f"cannot read line: {error}") from None
        if self.draft is not None:
            yield from self.define(self.draft, command, args)
            return
        match command, args:
            case "form", [name, title]:
                self.draft = Form(name, title)
            case "open", [name]:
                if name not in self.forms:
                    raise FormError(f"no form named {name!r}")
                self.active = FormSession(self.forms[name])
                yield f"opened {name}"
            case "set", [name, *words] if words:
                yield from self.store(name, " ".join(words))
            case "type", words if words:
                yield from self.store(self.session.cursor, " ".join(words))
            case "clear", [name]:
                yield from self.store(name, "")
            case ("next" | "back"), []:
                yield f"at {self.session.move(1 if command == 'next' else -1).label}"
            case "show", []:
                yield from self.session.render()
            case "submit", []:
                yield from self.submit()
            case _:
                raise FormError(f"cannot understand {command!r}")

    def define(self, form: Form, command: str, args: list[str]) -> Iterator[str]:
        match command:
            case "field":
                form.add_field(args)
            case "check":
                form.add_check(args)
            case "end":
                self.draft = None
                if not form.fields:
                    raise FormError(f"form {form.name} has no fields")
                self.forms[form.name] = form
                yield f"form {form.name}: {len(form.fields)} fields, {len(form.checks)} checks"
            case _:
                raise FormError(f"{command!r} is not allowed inside a form definition")

    def store(self, name: str, text: str) -> Iterator[str]:
        problem = self.session.set(name, text)
        yield f"! {problem}" if problem else f"{name} ok"

    def submit(self) -> Iterator[str]:
        session = self.session
        if problems := session.problems():
            session.touched.update(session.form.fields)
            yield f"not submitted, {len(problems)} problem(s):"
            yield from (f"  - {problem}" for problem in problems)
            return
        yield f"submitted {session.form.name}:"
        for name, value in session.values().items():
            yield f"  {name} = {format_value(value)}"
        self.active = None


def format_value(value: Any) -> str:
    match value:
        case None:
            return "-"
        case bool():
            return "yes" if value else "no"
    return str(value)


def main() -> None:
    application = Application()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            for output in application.execute(line):
                print(output)
        except FormError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
