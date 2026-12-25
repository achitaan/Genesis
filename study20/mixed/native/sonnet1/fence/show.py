"""The show command."""

from checks import Meaning
from formats import address_set, flag_field, number_field, service_set, string_field
from report import Report


def show(meaning: Meaning, policy: str) -> Report:
    report = Report(["number", "action", "from", "to", "services", "log", "place"])
    number = 0
    for index in meaning.expanded[policy]:
        number += 1
        checked = meaning.checked[index]
        rule = checked.rule
        sources = address_set(checked.sources)
        targets = address_set(checked.targets)
        services = service_set(checked.services)
        option = " log" if rule.log else ""
        report.text.append(str(number) + ". " + rule.action + " " + sources + " -> " + targets
                           + " : " + services + option + " [" + rule.place.text() + "]")
        report.rows.append([
            number_field("number", number), string_field("action", rule.action),
            string_field("from", sources), string_field("to", targets),
            string_field("services", services), flag_field("log", rule.log),
            string_field("place", rule.place.text())])
    report.text.append("default " + meaning.policies[policy].default)
    return report
