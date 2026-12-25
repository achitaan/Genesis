"""The files of the run command."""
import re

import commands
from errors import Failure, Usage


def read(path):
    try:
        with open(path, encoding='utf-8', errors='surrogateescape', newline='') as file:
            return file.read().split('\n')
    except (OSError, ValueError):
        raise Usage()


def split(line):
    """The words of a line; a word in double quotes may contain blanks."""
    words = []
    pattern = re.compile(r'[ \t\r]*(?:"([^"]*)"(?=[ \t\r]|$)|([^" \t\r][^ \t\r]*)|$)')
    position = 0
    while position < len(line):
        match = pattern.match(line, position)
        if not match:
            raise Usage()
        word = match[1] if match[1] is not None else match[2]
        if word is not None:
            words.append(word)
        position = match.end()
    return words


def run(lines, session, output):
    """Carry out the lines; return the exit status."""
    for number, line in enumerate(lines, 1):
        if line.startswith('#') or not line.strip(' \t\r'):
            continue
        try:
            for text in commands.parse(split(line))(session):
                output(text)
        except Failure as failure:
            output('line %d: %s' % (number, failure))
            return failure.status
    return 0
