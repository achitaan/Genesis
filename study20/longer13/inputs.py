"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("braids", "blocks", "mobiles", "braille")
HAND = {}

HAND["braids"] = [
    """define @twist = ab
define @knot = [a, B]^2 (@twist ^-1)^2
info 3 @twist^3 a
draw 5 aCbdA
reduce 4 a b B A c @knot
links 3 aBaBaB
links 3 aabb
colours 2 3 aaa
colours 3 5 aBaB
normal 3 abaBB
normal 4 (abc)^4 A
same 3 aba, bab
same 3 aB, Ba
same 3 a^2, A^2
same 4 [a, c], 1
poly 2 aaa
poly 3 aBaB
switch 3 2 aBAbab
switch 3 1 aabAAB
switch 2 1 aa
switch 2 2 aaaa
info 3 abc
info 3 a(b
info 3 a^21 @none
info 9 a
info 3 a+b
twist 3 a
""",
    "",
    """# nothing

  # more
info
info 3
info x 3
info 3 (
info 3 ()
info 3 a^
info 3 a ^2
info 3 a^ 2
info 3 a^-
info 3 a^2^2
info 3 ^2
info 3 a^0
info 3 a^-0
info 3 a^-21
info 3 a^007
info 3 a, b
info 3 a = b
info 3 [a b]
info 3 [a, b
info 3 [a, b, a]
info 3 [, b]
info 3 h
info 3 2
info 3 11 1
info 3 1^5
info 3 @
info 3 @ x
info 3 @X
info 3 @xY
info 3 @x a^99
info 3 a^99 @x
info 3 (@q a^30)^0
info(3) a
info 3a
info 03 a
info 1 a
colours 3
colours 3 a
colours 3 61 a
colours 9 1 a
colours 3 1 a
switch 3 3 a
switch 3 a
same 3 a
same 3 a,
same 3 a b
same 3 a, b, a
same 2 a, bC
same 2 1, C
define
define @x
define @x =
define @x a
define x = a
define a = a
define @x = @x
define @x = a = b
define @x = abc, a
define @x = g
info 7 @x
Info 3 a
""",
    """info 2 1
draw 2 1
draw 8 1
reduce 3 1
links 4 1
colours 3 7 1
normal 5 1
same 3 1, 1
same 3 1, a
poly 2 1
poly 4 1
poly 8 1
switch 4 2 1
info 2 A
poly 2 A
poly 2 a
poly 2 aa
poly 2 AA
poly 2 aA
poly 3 ab
poly 3 aB
poly 3 [a,b]
poly 3 a^3 b^3
poly 3 A^3 b^3
poly 2 a^5
poly 2 a^20
poly 4 aBcBaB
normal 2 a^5
normal 2 A^5
normal 8 gfedcba
normal 8 GFEDCBA
normal 3 (aba)^3
normal 3 (aba)^-3
""",
    """define @a = a^20
define @a = @a^10
info 2 @a
info 2 @a a
info 2 @a^2
info 2 (((@a^20)^20)^20)^20
define @b = @a a
info 2 @b
same 2 @a a, @a^3
same 2 a, @a^3
info 2 [@a, 1]
info 2 @a^-1
poly 2 @a
normal 2 @a^-1
normal 2 @a
colours 2 60 @a
links 2 @a
switch 2 2 a^16 A^15
switch 2 2 a^15 A^15
switch 2 2 a^16 A^14
switch 2 2 a^17 A^13
switch 2 2 a^18 A^12
switch 2 1 a^17 A^13
define @a = a
info 2 @a
""",
    """draw 8 abcdefg
draw 8 GFEDCBA
draw 8 aCeGbDf
draw 8 (aCeG bDf)^3
draw 4 acac bb
draw 3 [a, b]
draw 3 [ab, @x]
define @x = Ba
draw 3 [ab, @x]^-2
reduce 3 [ab, @x]^-2 [ab, @x]^2
reduce 3 abAaBA
reduce 5 abcdDCBAa
reduce 5 abcdDCBA
reduce 4 acAC
same 4 acAC, 1
same 3 abAB, 1
same 5 abcdabcabaa, (abcd)^5
same 5 (abcd)^5 a, a (dcba)^5
same 4 (abcA)^3 b, b(abcA)^3
""",
    """links 6 abcde
links 6 aabbccddee
links 6 aBcDe aBcDe
links 5 (abcd)^5
links 5 AAcc
links 4 abcabc
info 6 abd
info 8 ab de g
info 8 (abc efg)^3
colours 2 2 aa
colours 2 6 aaa
colours 2 9 aaa
colours 2 60 a^12
colours 3 25 (aB)^3
colours 3 5 (aB)^2
colours 4 15 a^3 B^5 c^3
colours 4 12 a^4 b^6 C^10
colours 8 2 1
colours 8 60 1
colours 8 30 (aBcDeFg)^3
""",
    """normal 4 aBcAbC
normal 4 abcabcabc
normal 4 acbacb
normal 5 (aBcD)^4
normal 5 aacc bbdd
normal 6 eDcBaBcDe
normal 4 cbacba A
normal 4 abacba
normal 4 abacb
same 4 abacb, cabcb
same 4 abacbB, abac
switch 4 2 aBcAbC
switch 4 2 abcCBa
switch 3 2 abaBAb
switch 3 1 abaBAb
switch 3 2 aabb
switch 3 1 aabbAA
switch 3 2 [a, b]
switch 3 2 [aa, bb]
switch 5 2 (aBcD)^5
switch 5 2 (aBcD)^8
""",
]

HAND["blocks"] = [
    """board 6 8 sticky
drop I 0 1
drop L 3 5
show
drop O 0 5
play T tll
show
stats
plan OI
places S
route S 1 1 6
route S 0 3 2
turns S
undo 2
undo 9
fill 1 AAAAA.
fill 2 A...A.
fill 3 .BBB..
show
play J tttrrrr
show
stats
shape U #.# ###
drop U 0 5
drop W 0 1
board 3 9 plain
fall O
""",
    "",
    """# nothing

show
show 1
turns
turns T
turns Q
turns TT
drop T 0 1
drop T 4 1
drop T 0 13
drop t 0 1
drop T 0
drop Q 0 1
play T
play T x
play T -
play T l-
play T dlrtu
shape
shape A
shape A ##.
shape A ##. ##
shape A ##### #
shape A # # # # #
shape A # # # #
shape A #.#
shape A .# .#
shape A ... ###
shape A #. .#
shape A x
shape a #
shape A # 1
turns A
fill 1 A
undo 1
plan T
stats
board
board 5 5
board 5 5 soft
board 4 25 plain
board 13 4 plain
board x 4 soft
board 4 4 plain
fill 0 ....
fill 25 ....
fill 5 ....
fill 5 .....
fill 1 .....
fill 1 ABCD
fill 1 ABc.
fill 01 ABC.
undo 0
undo 1
undo 100
plan TTTT
plan t
plan TQW
plan Q
places Q
route Q 0 1 1
route T 0 25 1
route T 0 24 1
route T 0 1
show
Show
""",
    """board 4 4 plain
play I -
show
play I t
play O -
play O -
show
play O -
places O
route O 0 1 1
plan O
plan I
drop O 0 1
drop I 1 4
stats
undo 3
show
shape D # #
board 4 4 sticky
fill 1 AA.A
fill 2 C..C
fill 3 .B..
drop D 0 3
stats
show
undo 1
show
board 4 5 sticky
fill 1 AA.A
fill 2 C..C
fill 3 .B..
fill 4 EE.E
drop I 1 3
stats
show
board 4 4 sticky
stats
show
drop I 1 1
drop I 1 2
drop I 1 3
stats
show
places I
drop I 1 4
show
stats
undo 1
drop I 3 4
stats
undo 4
show
undo 1
drop O 0 4
drop I 0 2
""",
    """board 8 12 plain
fill 1 AAA..AAA
fill 2 AAAA.AAA
fill 3 AA...AAA
fill 4 AA..BBBB
show
stats
places T
places S
places I
route T 0 2 3
route J 0 1 4
route J 1 1 4
route J 2 1 4
route J 3 1 4
route T 2 2 4
route T 3 3 3
route O 0 5 1
route L 2 5 8
play T lttdddddddddd
show
undo 1
plan ZT
plan TZ
play O dddddddddddddddddr
play O ddrddrddrd
show
""",
    """shape P ### #.# ###
turns P
shape I #
shape C ## #.
turns I
turns C
shape X .#. ### .#.
turns X
shape B .### #### ###. .##.
turns B
board 12 24 sticky
play P ttt
play B uuulll
play X rrr
play C tr
show
places I
places B
plan IP
plan XC
stats
shape P ##
show
drop P 1 12
drop P 0 12
show
""",
    """board 5 10 sticky
fill 1 A.AAA
fill 2 BBB.B
fill 3 C.CCC
fill 4 ..D..
fill 5 .DDD.
fill 6 .D...
drop I 1 2
show
stats
fill 1 A.AAA
fill 2 A.AAA
fill 3 A.A.A
fill 4 A.AA.
fill 5 E.E.E
fill 6 EEE..
fill 7 ...FF
show
drop I 1 2
fill 6 .....
fill 7 .....
show
drop I 1 2
show
stats
undo 1
show
stats
board 5 10 plain
fill 1 A.AAA
fill 2 A.AAA
fill 3 A.A.A
fill 4 A.AA.
fill 5 E.E.E
drop I 1 2
show
stats
""",
    """board 10 20 plain
play I ll
play O rrrr
play T uuulllllllll
play S trrrrrrrrrr
play Z u
play J lllt
play L rrrtt
show
stats
plan IOT
plan SZ
plan J
places L
route L 2 1 9
route I 3 1 10
route Z 1 6 5
undo 3
show
stats
plan LJZ
""",
]

HAND["mobiles"] = [
    """define FISH = [2: 3, 1: 4 | 5: 2]
define TWO = [3: x | 1: FISH]
write [1/2: 6/4 | 3: TWO]
check [1: FISH | 1: 9]
check [2: [1: 1 | 2: 2], 1: 4 | 3: [1: 3 | 1: 2]]
level [2: 3 | 4: 1, 1: [1: 1 | 2: 2]]
solve TWO
solve [1: x | 2: [1: y | 3: z]]
solve [1: x, 2: 5 | 1: 3]
alike [1: 2, 3: 4 | 5: 6], [5: 6 | 3: 4, 1: 2]
alike FISH, TWO
draw 2 [4: FISH | 6: 1/2]
draw 1 [2: 25 | 1: 7]
draw 1 [1: 25 | 2: 7]
arrange 1, 2, 3, 6 = [2: x | 1: y]
build 6 1, 2, 3, 6
build 7 1, 2
write [1: 2 | 0: 3]
write [1: 2 | 3: BIRD]
write [1: 2, 3]
check TWO
draw 10 FISH
hang FISH
""",
    "",
    """# nothing

write
write 3
write 003/06
write 0
write 3/0
write 3/
write 10000
write 9999/9999
write /3
write x
write xy
write X
write X y
write [
write []
write [1: 2]
write [1: 2 | ]
write [ | 1: 2]
write [1 2 | 1: 2]
write [x: 2 | 1: 2]
write [1: 2 | 1: 2] 3
write [1: 2 | 1: 2 | 1: 2]
write [1: 2, | 1: 2]
write [1/2/3: 2 | 1: 2]
write [0: Q | 1: 2]
write [1: Q | 0: 2]
write 3 & 4
write -3
define
define X
define X =
define X = X
define x = 3
define 3 = 3
define X 3
define X = 3 = 4
define X = 3, 4
alike 3
alike 3,
alike 3, 3, 3
alike 3 3
draw
draw x
draw 1
draw 0 3
draw 3 Q
draw 3(3)
arrange
arrange 3
arrange 3 =
arrange = x
arrange x = x
arrange 3, = x
arrange 3 = 3
arrange 3 = x
arrange 3, 0 = x
arrange 1, 2, 3, 4, 5, 6, 7, 8, 9 = 3
build
build 3
build 1 3
build 61 3
build 3 x
build 3 3 3
build 3 1, 2, 3, 4, 5, 6, 7, 8, 9
build 3 9
build 3 1/2
Write 3
write3
""",
    """check 5
check [1: 1 | 1: 1]
check [1: 1 | 1: 2]
level 7/3
level [1: 1 | 1: 1]
level [1: 1 | 1: 2]
level [1: 1, 2: 1 | 9: 5]
level [1: 1, 1: 2, 3: 4 | 1: 1]
level [9: 8, 1: 1, 2: 3 | 1: 1]
level [3: 1, 1: 2, 5: 1 | 1: 1, 7/2: 6]
level [1: 5, 1: 6 | 2: 1, 2: 3]
level [2: [1: 1 | 1: 2] | 3: [4: 1/3 | 5: 2/7]]
solve x
solve 5
solve [1: 1 | 1: 1]
solve [1: x | 1: x]
solve [1: x | 2: x]
solve [1: x | 1: y]
solve [2: x, 1: 3 | 1: y, 3: 1]
solve [2: [1: x | 2: y] | 1: [2: x | 4: y]]
solve [2: [1: x | 2: y] | 1: [2: x | 3: y]]
solve [2: [1: x | 2: y] | 1: 6]
solve [2: [1: 1 | 2: 3] | 1: x]
solve [1: x, 1: 5 | 1: 3]
solve [1: b, 1: a | 1: 3, 1: c]
solve [1: [2: z | 3: 5] | 2: [1: y | 1/2: 7]]
""",
    """define A = [1: 1, 2: 2 | 3: 3]
define B = [1: A, 2: A | 3: A]
write B
define A = [1: x | 1: B]
write A
check B
define C = [1: B, 2: B | 1: B, 2: B]
check C
define D = [1: C | 1: C]
define E = [1: C | 1: 1]
check E
define E = [1: C, 1: B | 1: B, 1: [1: 1 | 1: [1: 5 | 2: 3]]]
check E
define E = [1: E | 1: A]
write D
alike D, 3
alike 3, D
alike B, C
alike x, x
alike x, y
alike 2/4, 1/2
alike 2, x
alike 2, [1: 1 | 1: 1]
alike [1: 1 | 1: 1], 2
alike [1: 1, 1: 2 | 2: 3], [2: 3 | 1: 2, 1: 1]
alike [1: 1, 1: 2 | 2: 3], [1: 1 | 1: 2, 2: 3]
alike [1: [1: x | 2: y] | 2: [3: 1 | 4: 1]], [2: [4: 1 | 3: 1] | 1: [1: x | 2: y]]
alike [1: [1: x | 2: y] | 1: 3], [1: [2: x | 1: y] | 1: 3]
alike [1: 1 | 2: 1], [2: 1 | 1: 1]
""",
    """draw 1 5
draw 9 13/27
draw 1 [1: 1 | 1: 1]
draw 1 [1: 12 | 1: 1]
draw 1 [1: 123 | 1: 1]
draw 9 [1: 123 | 1: 1]
draw 1 [1: 1, 1: 2 | 1: 1]
draw 1 [1: 1, 2: 2 | 1: 1]
draw 1 [1: [3: 1 | 3: 1] | 1: [3: 1 | 3: 1]]
draw 3 [1: [3: 1 | 3: 1] | 1: [3: 1 | 3: 1]]
draw 3 [4: [3: 1 | 3: 1] | 4: [3: 1 | 3: 1]]
draw 3 [4: [3: 1 | 3: 1] | 4: [3: 1, 5: [1: 4 | 1: 4/3] | 3: 1]]
draw 3 [1/2: 1 | 3/2: x]
draw 3 [1/2: 1 | 3/2: 1]
draw 3 [4/2: 1 | 1: [5/3: 1 | 1/2: 3]]
draw 3 [1: 1 | 1: [1/2: 1 | 1: x]]
draw 9 [11: 1 | 11: 1]
draw 9 [11: 1 | 11: 12]
draw 9 [12: 1 | 11: 1]
draw 1 [150: 1, 150: 2 | 100: 1]
draw 1 [1: 3 | 1: [4: 6 | 4: 1]]
draw 1 [1: 3 | 3: [4: 6 | 4: 1]]
""",
    """arrange 1, 2, 3 = x
arrange 1 = [1: x | 1: y]
arrange 1, 1 = [1: x | 1: y]
arrange 1, 1, 1 = [1: x | 1: y]
arrange 3, 2, 2, 3 = [1: x | 1: y]
arrange 1, 2, 3, 4, 5, 6, 7, 8 = [1: a, 2: b | 1: c, 2: d]
arrange 8, 7, 6, 5, 4, 3, 2, 1 = [1: a, 2: b | 1: c, 2: d]
arrange 1/2, 1/3, 1/6 = [1: a, 1: b | 1: c]
arrange 1/2, 1/3, 1/6 = [1: c | 1: b, 1: a]
arrange 1, 2, 3 = [1: 1 | 1: x]
arrange 1, 2, 3 = [1: 1 | 1: [1: 1 | 2: 3], 2: x]
arrange 1, 2, 3 = [1: x | 1: x]
arrange 1, 1, 2, 3, 3, 4, 4, 6 = [1: [1: a | 1: b] | 1: [1: c | 1: d]]
arrange 1, 1, 2, 3, 3, 4, 4, 6 = [1: [1: a | 1: b] | 1: [1: a | 1: b]]
arrange 1, 2, 3, 4, 5, 6, 7, 8 = [4: a, 3: b, 2: c, 1: d | 1: e, 2: f, 3: g, 4: h]
arrange 1, 2, 3, 4, 5, 6, 7, 8 = [1: a, 1: b, 1: c, 1: d | 1: e, 1: f, 1: g, 1: h, 1: i]
""",
    """build 2 1
build 2 1, 1
build 3 1, 1
build 2 1, 1, 1, 1
build 2 1, 1, 2, 4, 8, 16, 32, 64
build 2 1, 1, 1, 1, 1, 1, 1, 1
build 12 1, 2, 3, 4, 5, 6, 7, 8
build 60 1, 2, 3, 4, 5, 6, 7, 8
build 36 8, 7, 6, 5, 4, 3, 2, 1
build 60 1/2, 1/3, 1/4, 1/5
build 60 1/2, 3/2, 5/2, 7/2, 9/2
build 60 7, 11, 13
build 18 7, 11
build 5 3, 2, 5, 5
build 6 3, 2, 1, 6, 12
build 6 12, 6, 3, 2, 1
""",
]

HAND["braille"] = [
    """sign the any 2346
sign th any 1456
sign and word 12346
sign ing end 346
sign con begin 25
sign ea middle 2
signs
cells the 3 Cats and
parts The THEME bathing, and-and McDONALDs 25th 12x sea-eat
page 12 the bathing cat reading
slate 6 a the
read 2346 0 1456 15 0 25 346 0 2 15 2
read 6 0 1 456
check 2346 0 14 1 = the cat
check 2346 14 1 2345 = the cat
add the cat reading and eating
add READING there
usage
suggest 4 2
suggest 2 1
sign at any 0
sign At any 1
forget at any
forget and word
cells caf_e
write a
""",
    "",
    """# nothing

signs
signs x
usage
usage 1
suggest 2 1
suggest 1 1
suggest 7 1
suggest 2 4
suggest 2
sign
sign ab any
sign ab any 1 1 1 1
sign ab Any 1
sign a any 1
sign abcdefghijk any 1
sign abcdefghij any 1
sign ab any 21
sign ab any 11
sign ab any 7
sign ab any 01
sign ab any 00
sign ab any 1 0
sign ab any x
sign a1 every 1
forget ab
forget ab any
forget abcdefghij any
forget a any
forget ab all
cells
cells a_b
cells "a"
cells a/b c
parts
parts a+b
page
page 5
page a b
page 4 a
page 41 a
page 05 a
slate 5
slate 5 a#
read
read 0
read 0 0 0
read a
read 1 12 21
read 123456 0 0 1
check
check 1
check 1 =
check = a
check 1 a
check 1 = =
check 1 = a = b
check 7 = a
check 1 = a_b
check x = a_b
check 1 = a
check 0 = a
check 1 1 1 = a
check 12 12 1 = a b
check 1 0 12 0 = a b
add
add a_b
Signs
""",
    """cells a
cells A
cells AB
cells aB
cells Ab
cells ABc
cells AbC
cells aBCd
cells AbCDe
cells a1
cells 1a
cells 1A
cells 1AB
cells 12ab34CD5e
cells 0987654321
cells a-b,c;d:e.f!g?h'i
cells .
cells 1.5
cells 1.a
cells I'M
parts a A AB aB Ab ABc AbC aBCd AbCDe a1 1a 1A 1AB 12ab34CD5e
parts 1.a I'M --- a-1-b
""",
    """sign ab any 1
sign abc any 1 2
sign bc any 3
sign cd any 4
sign abcd word 1 2 3
sign ab begin 5
sign cd end 6
sign bc middle 2
sign bcd end 2 3
parts abcd abcdabcd xabcd abcdx ABCD Abcd aBCD abCD abcD abcdABCD
parts ab cd bc xbc bcx xbcx abc xabcx
cells abcd abcdabcd xabcd abcdx ABCD Abcd aBCD abCD abcD abcdABCD
signs
sign ab any 5
signs
forget ab any
sign ab any 6 6 6
signs
parts ab abc
sign ab any 6 6
parts ab abab abc
read 1 2 3
read 1 2
read 1 2 0 0 1 2 3 1
read 0 5 3 6 0
read 6 6 6 6
read 2 2
read 2
read 1 1 1 2 3 1 2 3 2
read 3 456
read 456
""",
    """page 5 a b c d e
page 5 ab cd efghijklmno pq
page 5 abcde f
page 5 abcd e f
page 5 A1B2c3
page 40 The quick brown fox jumps over the lazy dog, 25 times!
slate 5 ab cd efghijklmno pq
slate 7 fox, hen
slate 40 hen
page 6 abcdefghijkl a
""",
    """add there they are, the three others
add THE weather is better than the other weather
add Then 25 mothers gathered
usage
suggest 2 1
suggest 3 1
suggest 3 2
suggest 4 3
suggest 5 1
suggest 6 1
suggest 2 2
suggest 2 3
sign the any 2346
usage
suggest 2 1
suggest 3 1
suggest 3 2
sign th word 1
sign er end 12456
sign th begin 1456
usage
suggest 2 1
suggest 4 1
add x
suggest 6 3
forget the any
usage
""",
    """sign st any 34
sign sting word 34 34
sign ting end 1 2
sign in any 35
sign ing any 346
sign stin begin 1
parts sting stings costing STINGing Sting-sting sting5 5sting
check 34 34 = sting
check 34 34 0 1 346 = sting stings
check 34 346 = costing
check 6 34 34 0 3456 1 = Sting 1
check 3456 1 1 = 1a
check 1 12 14 145 15 = bcdea
check 1 = the quick brown fox
read 34 346
read 34 346 0 34 34 0 1 234 0 1 1 2
read 234 2345 35 1245
read 234 456
read 1 456
read 1 2
""",
]


def _join(lines):
    return "\n".join(lines) + "\n"


def _corrupt(line, rng):
    """Damage one word of a line."""
    words = line.split(" ")
    spot = rng.randrange(len(words))
    action = rng.randrange(4)
    if action == 0:
        del words[spot]
    elif action == 1:
        words.insert(spot, rng.choice(["x", "7", "0", ")"]))
    elif action == 2:
        words[spot] = rng.choice(["0", "?", "zz", "9999", "-3"])
    else:
        words[spot] = words[spot][:-1] + rng.choice("aZ3(%")
    return " ".join(words) or "x"


def _damage(lines, rng, chance):
    return [_corrupt(line, rng) if rng.random() < chance else line for line in lines]


# ---------------------------------------------------------------- braids
def _letters(rng, strands, length):
    small = "abcdefg"[:strands - 1]
    return "".join(rng.choice(small + small.upper()) for _ in range(length))


def _spell(rng, strands, known, depth=0):
    parts = []
    for _ in range(rng.randint(1, 3)):
        roll = rng.random()
        if roll < 0.6 or depth > 2:
            text = _letters(rng, strands, rng.randint(1, 5))
        elif roll < 0.75:
            text = "(%s)" % _spell(rng, strands, known, depth + 1)
        elif roll < 0.85:
            text = "[%s, %s]" % (_letters(rng, strands, rng.randint(1, 2)), _spell(rng, strands, known, 3))
        elif known:
            text = rng.choice(known)
        else:
            text = "1"
        if rng.random() < 0.25:
            text += "^%s%d" % (rng.choice(["", "-"]), rng.randint(1, 3))
        parts.append(text)
    return rng.choice(["", " "]).join(parts)


def _equal(rng, strands, word):
    """The same braid in other letters."""
    word = list(word)
    for _ in range(30):
        spot = rng.randrange(len(word) + 1)
        part = word[spot:spot + 3]
        if len(part) == 3 and part[0] == part[2] and part[0].islower() == part[1].islower() \
                and abs(ord(part[0]) - ord(part[1])) == 1:
            word[spot:spot + 3] = [part[1], part[0], part[1]]
        elif len(part) >= 2 and abs(ord(part[0].lower()) - ord(part[1].lower())) > 1:
            word[spot:spot + 2] = [part[1], part[0]]
        elif len(word) < 40 and rng.random() < 0.15:
            letter = _letters(rng, strands, 1)
            word[spot:spot] = [letter, letter.swapcase()]
    return "".join(word)


def _loose(rng, strands, changes):
    word = _letters(rng, strands, rng.randint(1, 7))
    word = list(_equal(rng, strands, word + word[::-1].swapcase())[:30])
    for _ in range(changes):
        spot = rng.randrange(len(word))
        word[spot] = word[spot].swapcase()
    return "".join(word)


def _braids(rng):
    lines, known = [], []
    strands = rng.randint(2, 6)
    for _ in range(rng.choice([12, 20, 30])):
        if rng.random() < 0.15:
            strands = rng.randint(2, 8)
        word = rng.choice(["define", "info", "draw", "reduce", "links", "links", "colours", "colours", "normal", "normal",
                           "same", "same", "poly", "poly", "switch", "switch"])
        one = _spell(rng, strands, known)
        if word == "define":
            name = rng.choice(["@x", "@knot", "@long", "@y"])
            lines.append("define %s = %s" % (name, _spell(rng, 3, known)))
            if name not in known:
                known.append(name)
        elif word == "colours":
            lines.append("colours %d %d %s" % (strands, rng.randint(2, 30), one))
        elif word == "same":
            first = _letters(rng, strands, rng.randint(2, 12))
            second = _equal(rng, strands, first)
            if rng.random() < 0.3:
                second = _equal(rng, strands, second[1:] + second[0])
            lines.append("same %d %s, %s" % (strands, first, second))
        elif word == "switch":
            lines.append("switch %d %d %s" % (strands, rng.randint(1, 2), _loose(rng, strands, rng.randint(0, 2))))
        else:
            lines.append("%s %d %s" % (word, strands, one))
    return _join(_damage(lines, rng, 0.05))


# ---------------------------------------------------------------- blocks
_SHAPES = {"I": 4, "O": 2, "T": 3, "S": 3, "Z": 3, "J": 3, "L": 3}


def _blocks(rng):
    lines = []
    for _ in range(rng.randint(1, 2)):
        wide, high = rng.randint(4, 9), rng.randint(6, 16)
        lines.append("board %d %d %s" % (wide, high, rng.choice(["plain", "sticky", "sticky"])))
        letters = list("IOTSZJL")
        if rng.random() < 0.4:
            letter = rng.choice("UVWIX")
            lines.append("shape %s %s" % (letter, rng.choice(["#.# ###", "#", "##", "## #.", "#.. #.. ###", ".#. ### .#.",
                                                              "#### #..#", "### #.# ###", "#. ## .#", "##. .#. .##"])))
            letters += [letter] * 2
        if rng.random() < 0.6:
            gap = rng.randint(0, wide - 2)
            for row in range(1, rng.randint(3, max(4, high // 2))):
                cells = [rng.choice("ABCDEFG") if rng.random() < 0.93 else "." for _ in range(wide)]
                cells[gap] = "."
                if rng.random() < 0.4:
                    cells[gap + 1] = "."
                lines.append("fill %d %s" % (row, "".join(cells)))
            lines += ["show", "drop I 1 %d" % (gap + 1), "show"]
        for _ in range(rng.choice([12, 20, 30])):
            word = rng.choice(["drop"] * 6 + ["play"] * 5 + ["show", "show", "show", "stats", "stats", "undo", "plan", "plan",
                                                             "places", "route", "route", "turns"])
            letter = rng.choice(letters)
            line = word
            if word == "drop":
                line += " %s %d %d" % (letter, rng.randint(0, 3), rng.randint(1, max(1, wide - 1)))
            elif word == "play":
                keys = rng.choice(["", "t", "tt", "u"]) + rng.choice("lr") * rng.randint(0, wide // 2)
                keys += "d" * rng.randint(0, high) + rng.choice(["", "l", "r", "t", "ul"])
                line += " %s %s" % (letter, keys or "-")
            elif word == "undo":
                line += " %d" % rng.randint(1, 4)
            elif word == "plan":
                line += " " + "".join(rng.choice(letters) for _ in range(rng.choice([1, 2, 2])))
            elif word in ("places", "turns"):
                line += " " + letter
            elif word == "route":
                line += " %s %d %d %d" % (letter, rng.randint(0, 3), rng.randint(1, 4), rng.randint(1, wide - 1))
            lines.append(line)
        lines += ["show", "stats"]
    return _join(_damage(lines, rng, 0.04))


# --------------------------------------------------------------- mobiles
def _value(rng, top=12):
    if rng.random() < 0.12:
        return "%d/%d" % (rng.randint(1, top), rng.randint(2, 6))
    return str(rng.randint(1, top))


def _rod(rng, depth, leaf):
    def arms():
        found = []
        for _ in range(rng.choice([1, 1, 2, 2, 3])):
            inner = _rod(rng, depth - 1, leaf) if depth > 1 and rng.random() < 0.45 else leaf()
            found.append("%s: %s" % (_value(rng, 6), inner))
        return ", ".join(found)

    return "[%s | %s]" % (arms(), arms())


def _balanced(rng, depth):
    """A balanced rod and its weight, with whole numbers only."""
    if not depth:
        weight = rng.randint(1, 9)
        return str(weight), weight
    one, a = _balanced(rng, rng.randrange(depth))
    two, b = _balanced(rng, rng.randrange(depth))
    return "[%d: %s | %d: %s]" % (b, one, a, two), a + b


def _wide(rng, depth, reach):
    """A rod that is likely to be drawn without a clash."""
    if not depth:
        return str(rng.randint(1, 30))
    half = max(1, reach // 2)
    return "[%d: %s | %d: %s]" % (reach + rng.randint(0, 1), _wide(rng, rng.randrange(depth), half),
                                 reach + rng.randint(0, 2), _wide(rng, rng.randrange(depth), half))


def _hide(rng, text, most):
    """Replaces some weights (not distances) by letters."""
    words = text.replace("|", " | ").replace("]", " ]").split()
    spots = [i for i, word in enumerate(words) if word.isdigit()]
    rng.shuffle(spots)
    hidden = []
    for spot, letter in zip(spots[:most], "xyzabcde"):
        hidden.append(words[spot])
        words[spot] = letter
    return " ".join(words), hidden


def _mobiles(rng):
    lines, known = [], []

    def leaf():
        return rng.choice(known) if known and rng.random() < 0.15 else _value(rng)

    def unknown():
        return rng.choice("xyzw") if rng.random() < 0.45 else _value(rng)

    for _ in range(rng.choice([12, 20, 30])):
        word = rng.choice(["define", "write", "check", "check", "level", "level", "solve", "solve", "solve", "alike", "draw",
                           "draw", "arrange", "arrange", "build", "build"])
        if word == "define":
            name = rng.choice(["M", "FISH", "BIRD", "X2"])
            lines.append("define %s = %s" % (name, _rod(rng, 2, leaf)))
            if name not in known:
                known.append(name)
        elif word in ("write", "level"):
            lines.append("%s %s" % (word, _rod(rng, 3, leaf)))
        elif word == "check":
            lines.append("check " + (_rod(rng, 3, leaf) if rng.random() < 0.6 else _balanced(rng, 4)[0]))
        elif word == "solve":
            lines.append("solve " + (_rod(rng, 2, unknown) if rng.random() < 0.5
                                     else _hide(rng, _balanced(rng, 4)[0], rng.randint(1, 4))[0]))
        elif word == "alike":
            sides = [[(_value(rng, 3), _rod(rng, 1, leaf) if rng.random() < 0.5 else leaf()) for _ in range(rng.randint(1, 3))]
                     for _ in range(2)]
            other = [rng.sample(side, len(side)) for side in sides]
            if rng.random() < 0.5:
                other.reverse()
            if rng.random() < 0.3:
                other[0][0] = ("2", "1")
            texts = ["[%s]" % " | ".join(", ".join("%s: %s" % arm for arm in side) for side in rod) for rod in (sides, other)]
            lines.append("alike %s, %s" % tuple(texts))
        elif word == "draw":
            lines.append("draw %d %s" % (rng.randint(1, 4), _wide(rng, rng.randint(1, 3), rng.choice([2, 5, 8]))))
        elif word == "arrange":
            text, hidden = _hide(rng, _balanced(rng, 4)[0], rng.randint(2, 5))
            hidden += [str(rng.randint(1, 9)) for _ in range(rng.randint(0, 3))]
            rng.shuffle(hidden)
            lines.append("arrange %s = %s" % (", ".join(hidden), text))
        else:
            values = [str(rng.randint(1, 6)) for _ in range(rng.randint(2, 6))]
            lines.append("build %d %s" % (rng.choice([4, 6, 8, 12, 12, 24, 30, 60]), ", ".join(values)))
    return _join(_damage(lines, rng, 0.05))


# --------------------------------------------------------------- braille
_WORDS = """the there they other another mother weather then than that this thing things sing singing string strong stand
standing hand handing and band sand candle under understand thunder wonder read reading ready bread spread easy sea season
reason person lesson listen listening station nation action motion question quest best better letter matter winter water
enter entering centre center concern contain container contest connect in into inside winding finding being begin beginning
ear earth hearth heart hear heard shed shell fish fishing washing wash with within without out about shout outside""".split()
_TEXTS = ["the", "th", "he", "and", "ing", "in", "er", "ear", "ea", "st", "sh", "tion", "con", "with", "ou", "out", "en", "ent",
          "re", "on", "ing", "and", "the", "nd", "at"]


def _cell(rng):
    return "".join(d for d in "123456" if rng.random() < 0.5) or "6"


def _word(rng):
    word = rng.choice(_WORDS)
    roll = rng.random()
    if roll < 0.12:
        word = word.capitalize()
    elif roll < 0.18:
        word = word.upper()
    elif roll < 0.24:
        spot = rng.randrange(len(word) + 1)
        word = rng.choice([word[:spot].upper() + word[spot:], word[:spot] + word[spot:].upper(), word[:spot] + word[spot:].title()])
    elif roll < 0.3:
        word = rng.choice([str(rng.randint(1, 2000)), "%d%s" % (rng.randint(1, 99), word), "%s%d" % (word, rng.randint(1, 9))])
    elif roll < 0.34:
        word += "-" + rng.choice(_WORDS)
    if rng.random() < 0.12:
        word += rng.choice(",.;:!?")
    return word


def _text(rng, most):
    return " ".join(_word(rng) for _ in range(rng.randint(1, most)))


def _plain_cells(word):
    table = dict(zip("abcdefghijklmnopqrstuvwxyz", "1 12 14 145 15 124 1245 125 24 245 13 123 134 1345 135 1234 12345 1235 "
                                                   "234 2345 136 1236 2456 1346 13456 1356".split()))
    return [table[letter] for letter in word]


def _braille(rng):
    lines, signs = [], []

    def sign():
        text, kind = rng.choice(_TEXTS), rng.choice(["any", "any", "any", "word", "begin", "end", "middle"])
        cells = " ".join(_cell(rng) for _ in range(rng.choice([1, 1, 1, 2, 3])))
        signs.append((text, kind, cells))
        lines.append("sign %s %s %s" % signs[-1])

    for _ in range(rng.randint(2, 9)):
        sign()
    for _ in range(rng.choice([12, 20, 30])):
        word = rng.choice(["sign", "forget", "signs", "cells", "cells", "parts", "parts", "parts", "page", "slate", "read",
                           "read", "read", "check", "check", "add", "add", "add", "usage", "suggest", "suggest"])
        if word == "sign":
            sign()
        elif word == "forget":
            lines.append("forget %s %s" % rng.choice(signs)[:2])
        elif word in ("cells", "parts", "add"):
            lines.append("%s %s" % (word, _text(rng, 6)))
        elif word in ("page", "slate"):
            lines.append("%s %d %s" % (word, rng.randint(5, 20), _text(rng, 5)))
        elif word in ("read", "check"):
            text = [rng.choice(_WORDS) for _ in range(rng.randint(1, 3))]
            row = []
            for item in text:
                if row:
                    row.append("0")
                text_, _, cells = rng.choice(signs)
                if text_ in item:
                    before, after = item.split(text_, 1)
                    row += _plain_cells(before) + cells.split() + _plain_cells(after)
                else:
                    row += _plain_cells(item)
            if rng.random() < 0.3:
                row[rng.randrange(len(row))] = _cell(rng)
            lines.append("%s %s" % (word, " ".join(row)) + (" = " + " ".join(text) if word == "check" else ""))
        elif word == "suggest":
            lines.append("suggest %d %d" % (rng.randint(2, 5), rng.randint(1, 3)))
        else:
            lines.append(word)
    return _join(_damage(lines, rng, 0.04))


def make(name, rng):
    return {"braids": _braids, "blocks": _blocks, "mobiles": _mobiles, "braille": _braille}[name](rng)


# ------------------------------------------------------------------- big
def _big_braids(rng):
    lines = []
    for _ in range(9):
        lines.append("poly 7 " + _letters(rng, 7, 45))
        lines.append("poly 5 " + _letters(rng, 5, 150))
        for strands in (5, 8):
            long = _letters(rng, strands, 150)
            lines += ["%s %d %s" % (word, strands, long) for word in ("info", "draw", "reduce", "links", "normal")]
            lines.append("colours %d 60 %s" % (strands, long))
            other = long
            for _ in range(10):
                other = _equal(rng, strands, other)
            lines.append("same %d %s, %s" % (strands, long, other))
        lines.append("switch 5 2 " + _loose(rng, 5, 2))
    return _join(lines)


def _big_blocks(rng):
    lines = []
    for number in range(6):
        wide = 9 + number % 2
        lines.append("board %d 20 %s" % (wide, "sticky" if number % 2 else "plain"))
        for row in range(1, 7):
            cells = [rng.choice("ABC") if rng.random() < 0.8 else "." for _ in range(wide)]
            cells[rng.randrange(wide)] = "."
            lines.append("fill %d %s" % (row, "".join(cells)))
        lines += ["plan " + "".join(rng.choice("IOTSZJL") for _ in range(2 if number else 3)), "show"]
        for _ in range(12):
            letter = rng.choice("IOTSZJL")
            lines += ["places " + letter, "drop %s %d %d" % (letter, rng.randint(0, 3), rng.randint(1, wide - 3)), "stats",
                      "route %s %d %d %d" % (letter, rng.randint(0, 3), rng.randint(1, 5), rng.randint(1, wide - 3)), "show"]
    return _join(lines)


def _big_mobiles(rng):
    lines = []
    for _ in range(8):
        numbers = rng.sample(range(1, 15), 8)
        lines.append("arrange %s = [4: a, 3: b, 2: c, 1: d | 1: e, 2: f, 3: g, 4: h]" % ", ".join(map(str, numbers)))
        lines.append("build %d %s" % (rng.choice([12, 24, 36, 60]), ", ".join(str(rng.randint(1, 8)) for _ in range(8))))
    for _ in range(90):
        for word in ("check", "level", "write"):
            lines.append("%s %s" % (word, _rod(rng, 3, lambda: _value(rng))))
        lines.append("solve " + _hide(rng, _balanced(rng, 6)[0], 6)[0])
        lines.append("draw 2 " + _wide(rng, 4, 8))
    return _join([line for line in lines if len(line) <= 500])


def _big_braille(rng):
    lines = []
    for text, kind in (("the", "any"), ("ing", "end"), ("con", "begin"), ("and", "any"), ("in", "word"), ("ea", "middle"),
                       ("st", "any"), ("er", "any"), ("ou", "any"), ("tion", "end")):
        lines.append("sign %s %s %s" % (text, kind, _cell(rng)))
    for _ in range(110):
        text = _text(rng, 40)
        lines += ["add " + text, "cells " + text, "page 30 " + text]
    for length in range(2, 7):
        lines += ["suggest %d %d" % (length, cells) for cells in (1, 2, 3)]
        lines.append("usage")
    return _join(lines)


def big(name, rng):
    return {"braids": _big_braids, "blocks": _big_blocks, "mobiles": _big_mobiles, "braille": _big_braille}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
