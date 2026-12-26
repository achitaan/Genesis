import sys


def main():
    rows = [p for p in (l.split() for l in sys.stdin.read().split('\n')) if p]
    default = rows[0][0]
    rules = {}
    allowed = denied = 0
    for row in rows[1:]:
        if row[0] == 'rule':
            _, who, path, decision = row
            rules[who, path] = decision
            continue
        _, who, path = row
        parts = [] if path == '/' else path[1:].split('/')
        result, source = default, 'default'
        for n in range(len(parts), -1, -1):
            prefix = '/' + '/'.join(parts[:n])
            key = (who, prefix) if (who, prefix) in rules else ('*', prefix)
            if key in rules:
                result, source = rules[key], key[0] + ':' + prefix
                break
        if result == 'allow':
            allowed += 1
        else:
            denied += 1
        print(result, source)
    print('allowed', allowed, 'denied', denied)


if __name__ == '__main__':
    main()
