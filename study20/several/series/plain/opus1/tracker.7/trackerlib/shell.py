"""Splitting a line of a batch into words, with shell quoting."""
from trackerlib.errors import usage_error


def split_words(line):
    words = []
    current = ""
    started = False
    position = 0
    while position < len(line):
        char = line[position]
        if char == "'" or char == '"':
            end = line.find(char, position + 1)
            if end == -1:
                raise usage_error()
            current += line[position + 1:end]
            started = True
            position = end + 1
            continue
        if char == " " or char == "\t" or char == "\r":
            if started:
                words.append(current)
            current = ""
            started = False
        else:
            current += char
            started = True
        position += 1
    if started:
        words.append(current)
    return words
