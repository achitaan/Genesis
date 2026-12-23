import re, sys
lines = sys.stdin.read().split('|~|')
R0 = re.compile('[a-c]+')
R1 = re.compile('(a|ab)(c|bcd)*')
R2 = re.compile('(\\d+)-(\\d+)')
R3 = re.compile('\\bfoo\\b')
R4 = re.compile('(?P<k>\\w+)=(?P<v>[^;\\s]*)')
R5 = re.compile('a*?b')
R6 = re.compile('(a*)*b')
R7 = re.compile('^\\s*#.*$')
R8 = re.compile('(?i)ab[c-e]k')
R9 = re.compile('(.)\\1')
R10 = re.compile('(?=ab)a')
R11 = re.compile('(?<!a)b')
R12 = re.compile('(?<=-)\\w+')
R13 = re.compile('x*')
R14 = re.compile('(a)|(b)|c')
R15 = re.compile('(?:ab){2,3}')
R16 = re.compile('[^\\W\\d_]+')
R17 = re.compile('\\S+@\\S+\\.\\w{2,3}')
R18 = re.compile('(\\w)(\\d)?')
R19 = re.compile('a{2,}?')
R20 = re.compile('$')
R21 = re.compile('(?m)^\\w')
R22 = re.compile('(?s)a.b')
R23 = re.compile('(a|b)*?c')
R24 = re.compile('((a)|b)+')
R25 = re.compile('\\d+(?:\\.\\d+)?|[-+*/()]')
R26 = re.compile('(?:(a)|b)*')
R27 = re.compile('\\$\\{(\\w+)\\}')
for s in lines:
    print(0, R0.findall(s), [x.span() for x in R0.finditer(s)], R0.split(s), R0.sub('<\\g<0>>', s), R0.sub('', s, count=2))
    if m := R0.match(s):
        print(m.group(), m.start(), m.end())
    if m := R0.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R0.search(s):
        print(m.group(), m.start(), m.end())
    m = R0.match(s, 1)
    print(m[0] if m else None)
    print(1, R1.findall(s), [x.span() for x in R1.finditer(s)], R1.split(s), R1.sub('<\\g<0>>', s), R1.sub('', s, count=2))
    if m := R1.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R1.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R1.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R1.match(s, 1)
    print(m[0] if m else None)
    print(2, R2.findall(s), [x.span() for x in R2.finditer(s)], R2.split(s), R2.sub('<\\g<0>>', s), R2.sub('', s, count=2))
    if m := R2.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R2.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R2.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R2.match(s, 1)
    print(m[0] if m else None)
    print(3, R3.findall(s), [x.span() for x in R3.finditer(s)], R3.split(s), R3.sub('<\\g<0>>', s), R3.sub('', s, count=2))
    if m := R3.match(s):
        print(m.group(), m.start(), m.end())
    if m := R3.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R3.search(s):
        print(m.group(), m.start(), m.end())
    m = R3.match(s, 1)
    print(m[0] if m else None)
    print(4, R4.findall(s), [x.span() for x in R4.finditer(s)], R4.split(s), R4.sub('<\\g<0>>', s), R4.sub('', s, count=2))
    if m := R4.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1), m.groupdict(), m.lastgroup)
    if m := R4.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1), m.groupdict(), m.lastgroup)
    if m := R4.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1), m.groupdict(), m.lastgroup)
    m = R4.match(s, 1)
    print(m[0] if m else None)
    print(5, R5.findall(s), [x.span() for x in R5.finditer(s)], R5.split(s), R5.sub('<\\g<0>>', s), R5.sub('', s, count=2))
    if m := R5.match(s):
        print(m.group(), m.start(), m.end())
    if m := R5.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R5.search(s):
        print(m.group(), m.start(), m.end())
    m = R5.match(s, 1)
    print(m[0] if m else None)
    print(6, R6.findall(s), [x.span() for x in R6.finditer(s)], R6.split(s), R6.sub('<\\g<0>>', s), R6.sub('', s, count=2))
    if m := R6.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R6.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R6.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R6.match(s, 1)
    print(m[0] if m else None)
    print(7, R7.findall(s), [x.span() for x in R7.finditer(s)], R7.split(s), R7.sub('<\\g<0>>', s), R7.sub('', s, count=2))
    if m := R7.match(s):
        print(m.group(), m.start(), m.end())
    if m := R7.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R7.search(s):
        print(m.group(), m.start(), m.end())
    m = R7.match(s, 1)
    print(m[0] if m else None)
    print(8, R8.findall(s), [x.span() for x in R8.finditer(s)], R8.split(s), R8.sub('<\\g<0>>', s), R8.sub('', s, count=2))
    if m := R8.match(s):
        print(m.group(), m.start(), m.end())
    if m := R8.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R8.search(s):
        print(m.group(), m.start(), m.end())
    m = R8.match(s, 1)
    print(m[0] if m else None)
    print(9, R9.findall(s), [x.span() for x in R9.finditer(s)], R9.split(s), R9.sub('<\\g<0>>', s), R9.sub('', s, count=2))
    if m := R9.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R9.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R9.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R9.match(s, 1)
    print(m[0] if m else None)
    print(10, R10.findall(s), [x.span() for x in R10.finditer(s)], R10.split(s), R10.sub('<\\g<0>>', s), R10.sub('', s, count=2))
    if m := R10.match(s):
        print(m.group(), m.start(), m.end())
    if m := R10.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R10.search(s):
        print(m.group(), m.start(), m.end())
    m = R10.match(s, 1)
    print(m[0] if m else None)
    print(11, R11.findall(s), [x.span() for x in R11.finditer(s)], R11.split(s), R11.sub('<\\g<0>>', s), R11.sub('', s, count=2))
    if m := R11.match(s):
        print(m.group(), m.start(), m.end())
    if m := R11.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R11.search(s):
        print(m.group(), m.start(), m.end())
    m = R11.match(s, 1)
    print(m[0] if m else None)
    print(12, R12.findall(s), [x.span() for x in R12.finditer(s)], R12.split(s), R12.sub('<\\g<0>>', s), R12.sub('', s, count=2))
    if m := R12.match(s):
        print(m.group(), m.start(), m.end())
    if m := R12.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R12.search(s):
        print(m.group(), m.start(), m.end())
    m = R12.match(s, 1)
    print(m[0] if m else None)
    print(13, R13.findall(s), [x.span() for x in R13.finditer(s)], R13.split(s), R13.sub('<\\g<0>>', s), R13.sub('', s, count=2))
    if m := R13.match(s):
        print(m.group(), m.start(), m.end())
    if m := R13.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R13.search(s):
        print(m.group(), m.start(), m.end())
    m = R13.match(s, 1)
    print(m[0] if m else None)
    print(14, R14.findall(s), [x.span() for x in R14.finditer(s)], R14.split(s), R14.sub('<\\g<0>>', s), R14.sub('', s, count=2))
    if m := R14.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R14.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R14.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R14.match(s, 1)
    print(m[0] if m else None)
    print(15, R15.findall(s), [x.span() for x in R15.finditer(s)], R15.split(s), R15.sub('<\\g<0>>', s), R15.sub('', s, count=2))
    if m := R15.match(s):
        print(m.group(), m.start(), m.end())
    if m := R15.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R15.search(s):
        print(m.group(), m.start(), m.end())
    m = R15.match(s, 1)
    print(m[0] if m else None)
    print(16, R16.findall(s), [x.span() for x in R16.finditer(s)], R16.split(s), R16.sub('<\\g<0>>', s), R16.sub('', s, count=2))
    if m := R16.match(s):
        print(m.group(), m.start(), m.end())
    if m := R16.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R16.search(s):
        print(m.group(), m.start(), m.end())
    m = R16.match(s, 1)
    print(m[0] if m else None)
    print(17, R17.findall(s), [x.span() for x in R17.finditer(s)], R17.split(s), R17.sub('<\\g<0>>', s), R17.sub('', s, count=2))
    if m := R17.match(s):
        print(m.group(), m.start(), m.end())
    if m := R17.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R17.search(s):
        print(m.group(), m.start(), m.end())
    m = R17.match(s, 1)
    print(m[0] if m else None)
    print(18, R18.findall(s), [x.span() for x in R18.finditer(s)], R18.split(s), R18.sub('<\\g<0>>', s), R18.sub('', s, count=2))
    if m := R18.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R18.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R18.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R18.match(s, 1)
    print(m[0] if m else None)
    print(19, R19.findall(s), [x.span() for x in R19.finditer(s)], R19.split(s), R19.sub('<\\g<0>>', s), R19.sub('', s, count=2))
    if m := R19.match(s):
        print(m.group(), m.start(), m.end())
    if m := R19.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R19.search(s):
        print(m.group(), m.start(), m.end())
    m = R19.match(s, 1)
    print(m[0] if m else None)
    print(20, R20.findall(s), [x.span() for x in R20.finditer(s)], R20.split(s), R20.sub('<\\g<0>>', s), R20.sub('', s, count=2))
    if m := R20.match(s):
        print(m.group(), m.start(), m.end())
    if m := R20.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R20.search(s):
        print(m.group(), m.start(), m.end())
    m = R20.match(s, 1)
    print(m[0] if m else None)
    print(21, R21.findall(s), [x.span() for x in R21.finditer(s)], R21.split(s), R21.sub('<\\g<0>>', s), R21.sub('', s, count=2))
    if m := R21.match(s):
        print(m.group(), m.start(), m.end())
    if m := R21.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R21.search(s):
        print(m.group(), m.start(), m.end())
    m = R21.match(s, 1)
    print(m[0] if m else None)
    print(22, R22.findall(s), [x.span() for x in R22.finditer(s)], R22.split(s), R22.sub('<\\g<0>>', s), R22.sub('', s, count=2))
    if m := R22.match(s):
        print(m.group(), m.start(), m.end())
    if m := R22.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R22.search(s):
        print(m.group(), m.start(), m.end())
    m = R22.match(s, 1)
    print(m[0] if m else None)
    print(23, R23.findall(s), [x.span() for x in R23.finditer(s)], R23.split(s), R23.sub('<\\g<0>>', s), R23.sub('', s, count=2))
    if m := R23.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R23.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R23.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R23.match(s, 1)
    print(m[0] if m else None)
    print(24, R24.findall(s), [x.span() for x in R24.finditer(s)], R24.split(s), R24.sub('<\\g<0>>', s), R24.sub('', s, count=2))
    if m := R24.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R24.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R24.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R24.match(s, 1)
    print(m[0] if m else None)
    print(25, R25.findall(s), [x.span() for x in R25.finditer(s)], R25.split(s), R25.sub('<\\g<0>>', s), R25.sub('', s, count=2))
    if m := R25.match(s):
        print(m.group(), m.start(), m.end())
    if m := R25.fullmatch(s):
        print(m.group(), m.start(), m.end())
    if m := R25.search(s):
        print(m.group(), m.start(), m.end())
    m = R25.match(s, 1)
    print(m[0] if m else None)
    print(26, R26.findall(s), [x.span() for x in R26.finditer(s)], R26.split(s), R26.sub('<\\g<0>>', s), R26.sub('', s, count=2))
    if m := R26.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R26.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R26.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R26.match(s, 1)
    print(m[0] if m else None)
    print(27, R27.findall(s), [x.span() for x in R27.finditer(s)], R27.split(s), R27.sub('<\\g<0>>', s), R27.sub('', s, count=2))
    if m := R27.match(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R27.fullmatch(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    if m := R27.search(s):
        print(m.group(), m.start(), m.end(), m.groups(), m.span(1))
    m = R27.match(s, 1)
    print(m[0] if m else None)
    print(re.sub(r'(\w)(\w)', lambda m: m[2] + m[1], s), re.sub(r'(\w)(\w)?', r'\2\1', s))
