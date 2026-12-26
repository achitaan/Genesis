"""An issue and what happened to it."""

from project.values import NOBODY, parse_ids, split_list


class Event:
    def __init__(self, day: str, person: str, text: str) -> None:
        self.day = day
        self.person = person
        self.text = text


class Issue:
    def __init__(self, number: int, title: str) -> None:
        self.number = number
        self.title = title
        self.status = "open"
        self.priority = "3"
        self.owner = ""
        self.due = ""  # a date, or empty
        self.labels: list[str] = []
        self.needs: list[int] = []
        self.own_values: dict[str, str] = {}  # the project's own fields that have a value
        self.events: list[Event] = []

    def is_closed(self) -> bool:
        return self.status == "done" or self.status == "dropped"

    def created(self) -> str:
        return self.events[0].day

    def updated(self) -> str:
        return self.events[-1].day

    def field(self, name: str) -> str:
        """A field as it is written in the file; empty if it has no value."""
        if name == "title":
            return self.title
        if name == "status":
            return self.status
        if name == "priority":
            return self.priority
        if name == "owner":
            return self.owner
        if name == "due":
            return self.due
        if name == "labels":
            return ", ".join(self.labels)
        if name == "needs":
            return ", ".join([str(number) for number in self.needs])
        return self.own_values.get(name, "")

    def set_field(self, name: str, value: str) -> None:
        """Sets a field from its form in the file."""
        if name == "title":
            self.title = value
        elif name == "status":
            self.status = value
        elif name == "priority":
            self.priority = value
        elif name == "owner":
            self.owner = value
        elif name == "due":
            self.due = value
        elif name == "labels":
            self.labels = split_list(value)
        elif name == "needs":
            self.needs = parse_ids(value) or []
        elif value != "":
            self.own_values[name] = value
        else:
            self.own_values.pop(name, None)


def or_none(value: str) -> str:
    """The value as it is shown; `none` for an empty one."""
    return value if value != "" else NOBODY
