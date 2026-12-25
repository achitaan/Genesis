"""Builds JSON text, indented by two spaces per level."""

import json


def json_text(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _enclosed(opening: str, parts: list[str], closing: str) -> str:
    """The parts on lines of their own; line ends occur only between parts."""
    if not parts:
        return opening + closing
    indented = ["  " + part.replace("\n", "\n  ") for part in parts]
    return opening + "\n" + ",\n".join(indented) + "\n" + closing


def json_list(elements: list[str]) -> str:
    """A list of elements that are JSON already."""
    return _enclosed("[", elements, "]")


def json_object(members: list[tuple[str, str]]) -> str:
    """An object from its keys and their values, which are JSON already."""
    return _enclosed("{", [f"{json_text(key)}: {value}" for key, value in members], "}")
