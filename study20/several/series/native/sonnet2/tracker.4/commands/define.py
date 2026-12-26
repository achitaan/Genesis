"""The command field: a new field of the project."""
import sys

from cli import Request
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
