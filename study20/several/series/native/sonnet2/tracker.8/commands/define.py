"""The commands that change project.txt: field and steps."""
import sys

from request import Request
from commands.rules import Refused
from model.store import Store, save_project


def define_field(store: Store, request: Request) -> int:
    for own in request.new_fields:
        if store.project.find_field(own.name) >= 0:
            raise Refused("field " + own.name + " exists")
        store.project.fields.append(own)
        save_project(store.folder, store.project)
        sys.stdout.write("added field " + own.name + "\n")
    return 0


def set_steps(store: Store, request: Request) -> int:
    project = store.project
    if project.steps == request.new_steps:
        sys.stdout.write("no change\n")
        return 0
    project.steps = request.new_steps
    for issue in store.issues:
        if issue.status not in project.statuses():
            raise Refused("#" + str(issue.number) + " is " + issue.status)
    save_project(store.folder, project)
    way = ["open"] + project.steps + ["done"]
    sys.stdout.write("steps " + " -> ".join(way) + "\n")
    return 0
