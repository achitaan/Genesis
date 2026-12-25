"""The text and json forms of a list of risks."""
from jsontext import json_list, json_object, json_string
from risks.find import Risk


def text_risks(risks: list[Risk]) -> str:
    if len(risks) == 0:
        return "no risks\n"
    lines = [risk.level + " " + risk.name + ": " + risk.text + "\n" for risk in risks]
    return "".join(lines) + str(len(risks)) + " risks\n"


def json_risks(risks: list[Risk]) -> str:
    elements: list[str] = []
    for risk in risks:
        elements.append(json_object([
            ("level", json_string(risk.level)),
            ("name", json_string(risk.name)),
            ("text", json_string(risk.text)),
        ]))
    return json_list(elements) + "\n"
