import csv
import io
import sys

for line in sys.stdin:
    text = line.rstrip("\n").replace("~", "\n").replace("^", "\r")
    try:
        for row in csv.reader(io.StringIO(text, newline="")):
            print(row)
        for row in csv.reader(text.split("\n"), delimiter=";"):
            print(len(row), row)
    except csv.Error as e:
        print("error", e)
    try:
        for d in csv.DictReader(io.StringIO("a,b,c\n" + text)):
            print(d["a"], d.get("b"), d["c"])
    except csv.Error as e:
        print("error", e)
