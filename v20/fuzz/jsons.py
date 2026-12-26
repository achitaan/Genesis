import json
import sys

for line in sys.stdin:
    text = line.rstrip("\n").replace("^", "\n")
    try:
        x = json.loads(text)
        print(x)
        print(json.dumps(x), json.dumps(x, indent=1, sort_keys=True), json.dumps(x, ensure_ascii=False, separators=(",", ":")))
    except json.JSONDecodeError as e:
        print("error", e)
