"""Runs commands read from standard input."""
import sys

from cli import parse_command_line
from commands.dispatch import run_request
from readers import UsageError


def split_words(line: str) -> list[str]:
    """Words separated by white space, with quoted parts."""
    words: list[str] = []
    word = ""
    started = False
    position = 0
    while position < len(line):
        char = line[position]
        if char == "'" or char == '"':
            end = line.find(char, position + 1)
            if end < 0:
                raise UsageError("quote not closed")
            word += line[position + 1:end]
            started = True
            position = end + 1
            continue
        if char == " " or char == "\t" or char == "\r":
            if started:
                words.append(word)
            word = ""
            started = False
        else:
            word += char
            started = True
        position += 1
    if started:
        words.append(word)
    return words


def run_line(line: str, folder: str) -> int:
    try:
        words = split_words(line)
        if "--store" in words:
            raise UsageError("--store in a line")
        request = parse_command_line(words)
        if request.command == "batch":
            raise UsageError("batch in a line")
    except UsageError as problem:
        sys.stderr.write("usage error: " + str(problem) + "\n")
        return 2
    request.store = folder
    return run_request(request)


def run_batch(folder: str) -> int:
    number = 0
    for line in sys.stdin.read().split("\n"):
        number += 1
        content = line.strip()
        if content == "" or content.startswith("#"):
            continue
        status = run_line(content, folder)
        if status != 0:
            sys.stdout.write("stopped at line " + str(number) + "\n")
            return status
    return 0
