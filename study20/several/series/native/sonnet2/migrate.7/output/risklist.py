"""Shows risks as text and as JSON."""

from changes.risks import Risk
from output.jsontext import json_list, json_object, json_string


def risks_as_text(risks: list[Risk]) -> str:
    if not risks:
        return "no risks\n"
    lines = [f"{risk.level} {risk.name}: {risk.text}\n" for risk in risks]
    return "".join(lines) + f"{len(risks)} risks\n"


def risks_as_json(risks: list[Risk]) -> str:
    elements: list[str] = []
    for risk in risks:
        elements.append(json_object([
            ("level", json_string(risk.level)),
            ("name", json_string(risk.name)),
            ("text", json_string(risk.text)),
        ]))
    return json_list(elements) + "\n"
