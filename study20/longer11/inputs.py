"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

HAND = {}

_MOTIFS = "motif rib = k 2, p 2\nmotif moss = k, p\n"

HAND["knit"] = [
    """motif rib = k 2, p 2
pattern scarf flat
  cast 10
  row rib to last 2, k 2
  row p 2, ( k 2, p 2 ) to end
  again 2 1
  row k2tog, k to last 2, ssk
end
pattern bad round
  cast 8
  row k 4, ( yo, k2tog ) 2
  row k 3, p 4 to
end
pattern tube round
  cast 8
  row ( k2tog, yo ) to end
  row rib 2, k
end
knit scarf
chart scarf
write scarf 1
count scarf
fits scarf
knit tube
fits tube
compare scarf scarf
""",
    "",
    """# nothing yet

   # indented
list
list all
knit
knit a b
knit a
write a
write a 0
write a 501
write a x
write a 5
compare a
compare a b
fits a
count a
chart A
cast 5
row k
again 1 1
end
purl a
motif
motif x
motif x k
motif x= k
motif x =
motif X = k
motif 1x = k
motif k = p
motif last = p
motif end = p
motif c4f = k k
motif a = b
motif a = a
motif a = k 0
motif a = k 1000, zz
motif a = zz, k 1000
motif a = k 5 5
motif a = k; p
motif a = (k, p
motif a = (k, p))
motif a = ()
motif a = k,
motif a = k to
motif a = k to last
motif a = k to last 0
motif a = k to last x
motif a = k to 3
motif a = to end
motif a = 3 k
motif a = k3
motif a = 3k
motif a = k A
motif a =( k,p )3,(yo)
motif a = k
motif b = a 2, (a, p) 2, a to last 3
knit a
""",
    """pattern
end
pattern a
cast 3
end
pattern a flat x
end
pattern A flat
end
pattern a Flat
end
pattern a flat
end
pattern a flat
# only this

cast 5
end
pattern a flat
row k
end
pattern a flat
cast
end
pattern a flat
cast 5 5
end
pattern a flat
cast 0
row k 5
end
pattern a flat
cast 201
end
pattern a flat
cast x
end
pattern a flat
cast 3
cast 3
end
pattern a flat
cast 3
cast x
end
pattern a flat
cast 3
row
end
pattern a flat
cast 3
row k 3
again 1
end
pattern a flat
cast 3
row k 3
again 0 x
end
pattern a flat
cast 3
row k 3
again 1 1000
end
pattern a flat
cast 3
row k 3
again 3 1
end
pattern a flat
cast 3
again 1 1
end
pattern a flat
cast 3
row k 3
again 1 1
end
pattern a round
cast 3
row k 3
again 1 500
end
pattern a round
cast 3
row k 3
again 1 499
end
pattern a round
cast 3
end
pattern b round
cast 3
row k 3
again 1 499
row foo ! 3
end
pattern b round
cast 3
row k 3
again 1 499
row k 3
end
pattern b round
  cast 03
  purl 3
end
pattern b round
  cast 03
  end x
end
pattern to round
  cast 0003
  row(k)
end
pattern to round
  cast 0003
  row (k)to end
end
list
knit to
knit a
pattern a round
cast 3
row k 3
list
""",
    _MOTIFS + """pattern short flat
cast 10
row k 9
end
pattern long flat
cast 10
row k 10
row k 8, ( k2tog ) 2
end
pattern third flat
cast 10
row sk2p 4
end
pattern over flat
cast 150
row k 100, yo 101
end
pattern kf flat
cast 101
row kfb to end
end
pattern kf2 flat
cast 100
row kfb to end
row bo to end
row k
end
pattern yarn flat
cast 5
row k 5, yo to end
row k 5, yo to last 1
end
pattern stuck flat
cast 5
row k 2, yo to end
end
pattern few flat
cast 5
row k 2, k to last 4
end
pattern skip flat
cast 5
row k 5 , ( rib to last 9 ) to end
end
pattern step flat
cast 7
row k2tog to last 2, k 2
end
pattern cable round
cast 10
row c4f, c6b
row c6f, c4f 2
end
pattern done flat
cast 4
row bo 4
end
knit short
chart long
count third
write over 1
knit kf
knit kf2
knit yarn
knit stuck
knit few
knit skip
knit step
knit cable
knit done
write kf2 1
compare short long
compare done short
fits short
fits kf
fits kf2
fits few
fits step
fits done
chart done
write done 2
""",
    """pattern flat1 flat
cast 13
row k, yo, k2tog, ssk, m1, sl, kfb, bo, c4f
row k, yo, k2tog, ssk, m1, sl, kfb, bo, k 4, p
row sk2p, p to end
end
pattern round1 round
cast 13
row k, yo, k2tog, ssk, m1, sl, kfb, bo, c4f
row k, yo, k2tog, ssk, m1, sl, kfb, bo, k 4, p
row sk2p, p to end
end
pattern front6 round
cast 12
row c6f, c6b
row c4b, k 4, c4f
row p 12
again 3 3
end
chart flat1
chart round1
compare flat1 round1
compare round1 flat1
count flat1
count front6
chart front6
knit front6
knit flat1
compare front6 flat1
fits flat1
fits front6
list
""",
    """pattern w round
cast 60
row k 60
row ( k, p ) 30
row ( k 2, p 2 ) 15
row k, p, k, k, p, k, k, p, k to last 51, ( k, p, k ) 17
row ( ( k, p ) 3, k 4 ) 6
row k 5, p 5, k 5, p 5, ( k2tog, yo, ssk, m1 ) 10
row ( k 10, p 2, sl ) 4, k 8
row k, p, k, p, k, p to last 48, ( k 3, p, k 3, p ) 6
row p, k, k, p, k, k, k, k to last 50, k 2, p, k 2, p, c4f 3, c6b 3, k, p, k to end
row yo, k 60
row k 61
row k2tog, k to end
row ( k, yo, k2tog, yo, ssk, sl ) 10
end
write w 1
write w 2
write w 3
write w 4
write w 5
write w 6
write w 7
write w 8
write w 9
write w 10
write w 11
write w 12
write w 13
write w 14
write w 013
""",
    """pattern a flat
cast 6
row k 6
row p 6
row k 3, p, k 2
end
pattern b flat
cast 6
row k 6
row p 6
row k 3, k, p 2
end
pattern c round
cast 6
row k 6
row k 6
end
pattern d flat
cast 6
row k 6
row p 2, k2tog, p 2
end
compare a b
compare b a
compare a c
compare c a
compare a d
compare d c
compare c c
compare a x
compare x y
""",
    _MOTIFS + """motif double = rib, rib
motif edge = moss 2, double to last 4, moss 2
motif all = ( edge )
motif rib = p
pattern lace flat
  cast 28
  row edge
  row all
  row moss 2, ( k2tog, yo, yo, ssk ) to last 4, moss 2
  again 2 0
  again 2 2
  row moss to end
  row ( moss to last 2 ) to last 2, k 2
end
pattern lace flat
  cast 28
  row edge
  row all
  row moss 2, ( k2tog, yo, yo, ssk ) to last 4, moss 2
  row all
  again 02 2
  row moss to end
  row ( moss to last 2 ) to last 2, k 2
end
list
chart lace
write lace 1
write lace 3
write lace 9
fits lace
count lace
""",
    """pattern hat round
cast 40
row ( k 2, p 2 ) to end
again 1 2
row ( k 8, k2tog ) to end
row ( k 7, k2tog ) to end
row ( k 6, k2tog ) to end
row ( k 5, k2tog ) to end
row k2tog to end
row k2tog to end
row k2tog 5
end
pattern hat2 round
cast 10
row kfb to end
row kfb to end
row kfb to end
row kfb to end
row kfb to end
end
knit hat
chart hat
fits hat
write hat 4
write hat 11
fits hat2
knit hat2
pattern hat flat
""",
]

HAND["dice"] = [
    """show 2d4
define attack = d20 + 3
chance attack >= 15
stats 4d6 keep high 3
chance x = 6 given x + y >= 9 with x = d6, y = d6
versus d8 explode, 2d6 reroll 1
target 50 3d{0, 1, 1, 5} - 2
show count (3d6 > 4) * 10
chance [ d6 > 6 or not d6 < 2 ] and d2 = 1
stats x - x + 1 with x = d20
show 13d6 + foo
show d6 +
show 2d6 keep high 3
show d6 given 1 > 2
chance attack > 3d & 2
""",
    "",
    """# nothing

roll d6
show
show(3)
stats
chance
versus
target
define
define x
define x =
define if = 3
define 3 = x
define x 3
define x = 3 4
define x = d6 d6
show X
show 3 $ 4
show 3 # 4
chance 3
chance 3 < 4 < 5
chance (3 < 4)
chance [3 < 4
chance [3] < 4
chance not 3
chance not not 3 < 4
chance if 1 < 2 then 3 else 4 > 2
chance (if 1 < 2 then 3 else 4) > 2
show if 1 then 3 else 4
show if 1 < 2 then 3
show 1 + if 1 < 2 then 3 else 4
show max(1)
show max 1
show min(1, 2
show {1, 2}
show d
show d{}
show d{1 2}
show d6 explode reroll 1
show d6 reroll
show d6 keep 3
show 3d6 keep high x
show count(3d6)
show count(3 > 2)
show count(3d6 keep high 2 > 2)
show count(3d6 > -2)
versus 3
versus 3, 4, 5
target d6
target -1 d6
show 3 with
show 3 with x
show 3 with x = 3,
show 3 with x = 3 given 1 < 2
show 3 given 3
""",
    """show 0d6
show 12d6 keep low 13
show 00d6 keep low 13 + foo
show d1
show d21
show 13d21
show d{1}
show d{1,2,3,4,5,6,7,8,9,10,11}
show d{100}
show d{1, 100}
show d{0, 99}
show d6 keep high 0
show 10000
show 9999
show d6 reroll 10000
show count(2d6 < 10000)
target 0 d6
target 101 d6
target 0100 d6
target 000 foo
show foo + 10000
show 10000 + foo
show x with x = y, y = 3
show x with x = x
show x with x = 3, x = 4
show x with x = 3, x = z
show x + z with x = 3, x = 4
show z with x = 10000
show x with x = 3, y = x, z = y
define y = d3
show x with x = y, y = 3
show y with y = y + 1
show y + x with x = 2
define y = y + y
show y
define y = z
show y
""",
    """show d6 reroll 1
show d6 reroll 9
show d6 reroll 0
show d4 explode
show d2 reroll 1 explode
show d{3, 3} explode
show d{0, 0, 1} explode
show 2d{0, 5, 5} explode
show 3d4 reroll 1 explode keep high 1
show 3d{1, 1, 2, 9} keep low 2
show 3d3 keep high 3
show 12d20 keep high 1
show count(4d6 explode >= 6)
show count(4d6 reroll 2 < 3)
show count(2d6 <> 3)
show count(2d{0, 0} = 0)
stats 12d20
stats 12d20 explode
show 2d4 keep high 1 - 2 d 4 keep low 1
""",
    """show -7 / 2
show 7 / -2
show 7 / 0
show 6 / (d3 - 1)
show - - 3
show -2 * 3 - 4 - 5
show 100 / 7 * 7
show 2 * 100 / 7
show d3 - d3
show max(d4, d4, 2)
show min(d4, 3, d6)
show max(1, 2, 3) - min(4, 5, 6)
show if d6 = 6 then d6 + 6 else d6
show if d6 = 7 then 100 else if d2 = 1 then -1 else -2
show if d2 = 1 then if d2 = 1 then 1 else 2 else 3
show (d2 - 1) * (d3 - 2)
show 1
show -d2
stats -d6
stats d{0, 0, 9, 9}
stats 5
stats -3
stats d2 - 3
""",
    """chance d6 = d6
chance d6 <> d6
chance d6 <= d6
chance x = x with x = d6
chance d6 > 3 or d6 > 3 and d6 > 5
chance [d6 > 3 or d6 > 3] and d6 > 5
chance not d6 > 3 and d6 > 5
chance not [d6 > 3 and d6 > 5]
chance x > 3 and x > 5 with x = d6
chance x > 3 and not x > 5 given x <> 4 with x = d6
chance 1 < 2
chance 2 < 1
chance 2 < 1 given 2 < 1
chance d8 > 7 given d6 > 5
chance 6d6 = 36
chance 5d20 keep high 1 = 20
versus 1, 2
versus d6, d6
versus x, x + d2 - 1 with x = d6
versus d6, d8 given d6 = 6
versus d20, 3d6
""",
    """target 1 3d6
target 100 3d6
target 50 3d6
target 51 3d6
target 50 d2
target 51 d2
target 100 x given x > 3 with x = 2d4
target 100 -5
target 25 d{1, 2, 3, 4}
target 26 d{1, 2, 3, 4}
show x given x > y with x = d4, y = d4
show x + y given x = y or x = 1 with x = d4, y = d4
stats x * y with x = d6, y = d6
stats x * x with x = d6
stats a + b with a = d6, b = a + d6
show b with a = d2, b = if a = 1 then 5 else a
define crit = if x = 20 then 2 * d8 + 4 else if x >= 11 then d8 + 4 else 0 with x = d20
stats crit
show crit + crit
define low = x given x < 3 with x = d6
show low
show low - low
define low = low + 1
show low
define never = d6 given d6 > 6
show never
""",
    """show d{0, 99} * 12d20 * 12d20
show 12d20 * d{1, 97}
stats 12d20 * 12d20
stats (12d20 * 12d20) * 0
stats if 1 < 2 then 3 else 12d20 * 12d20
stats 12d20 * 12d20 given 1 > 2
stats 3 with a = d20, b = d20, c = d20
stats 3 with a = d20, b = d20, c = d12
stats a with a = d20, b = d20, c = d13
stats a with a = d20, b = d20, c = d10 + 2
stats 12d{0, 1, 7, 31, 97, 53, 11, 19, 88, 99}
stats count(12d{0, 1, 7, 31, 97, 53, 11, 19, 88, 99} > 50)
stats a * 100 + b with a = d20, b = 3d20
stats a * 100 + b with a = d20, b = 12d10
define big = 9999 * d20 * d20
stats big
stats big * big
define big = big * big
stats big
stats big + 12d20
chance 12d20 * 12d20 > 5
""",
    """  show   2d6keep high1
show3
show 3d6*2
stats(3)
show 2d 6
show 2 d6reroll1explode
show d6given 1<2with x=3
define abc=3
define abc = 3
show abc
show d6 with d = 3
define given = 3
show if d6>=4then 1else 0
show 007
show 08d{01,1}
target 5 5
target 5 5d5
show 1<2
show x with x = if d2 = 1 then d4 else 9
show max(x, y) with x = d3, y = d3
show 3)
show (3
show 3 + * 4
show 3 -- 4
show foo(3)
""",
]

HAND["beams"] = [
    """bench
>..%..P.o
...1.....
...1..\\.r
o..\\..X^.
end
show
light
targets
cells
follow 1 1 B
want 1 9 G
solve 1
solve 2
want 4 1 -
turn 1 4
light
targets
undo
put X 1 5
put o 2 4
follow 4 8 G
turn 1 5
follow 3 7 R
want 3 9 G
want 9 9 Q
solve 4
""",
    "",
    """# nothing

show
show 1
light
undo
put
put X 1
put X 1 1
put 1 1 1
put XX 1 1
put # 1 1
put x 61 0
put X 0 1
put X 1 61
turn a 1
turn 1 1
want 1 1 w
want 1 1 RG
want 1 1 W
follow 1 1 Y
follow 1 1 R
solve 4
solve -1
solve 3
shine 1
end
bench
""",
    """bench x
..
end
bench
end
bench
..
...
end
bench
.. .
end
bench
.a
end
bench
.0
end
bench
1.1
2.3
.33
end
bench
11
1.
end
bench
# comment

  >.o  
end
show
light
targets
bench
.............................................................
end
show
bench
..
show
""",
    """bench
>o
v.
o.
end
targets
want 1 2 G
want 3 1 Y
targets
want 3 1 W
targets
want 1 1 W
want 4 1 W
put o 1 2
targets
undo
targets
undo
undo
targets
undo
undo
put . 1 2
targets
light
put . 3 1
targets
solve 2
solve 0
cells
turn 1 1
turn 1 1
light
turn 1 1
turn 1 1
light
turn 1 2
show
""",
    """bench
......
.>.P.o
...o..
...^..
end
light
targets
follow 2 2 R
follow 2 2 G
follow 2 2 B
follow 4 4 R
turn 4 4
light
turn 4 4
light
turn 4 4
light
follow 4 4 R
put P 3 4
put ^ 4 4
light
follow 4 4 R
follow 4 4 B
put r 2 5
targets
put g 2 5
targets
want 2 6 C
targets
want 2 6 G
targets
cells
""",
    """bench
/..\\
.>%.
\\../
end
light
cells
follow 2 2 G
turn 2 3
follow 2 2 G
light
cells
put & 1 1
light
follow 2 2 B
put b 1 2
follow 2 2 B
follow 2 2 R
light
put . 2 3
follow 2 2 R
""",
    """bench
>.1.1..o
2..^...2
o../..<.
end
light
follow 1 1 R
follow 2 4 G
follow 3 7 B
targets
solve 1
solve 3
put X 1 3
put X 2 1
turn 2 8
put . 1 8
targets
undo
put r 2 2
light
bench
.1.2.
>1.2o
end
targets
follow 2 1 R
light
bench
>.12.3
<.321o
end
follow 1 1 G
targets
""",
    """bench
>./.o
...../
>.\\.\\
..o..
end
bench
>./.o
.....
>.\\.\\
..o..
o.../
end
targets
solve 0
solve 1
solve 2
solve 3
want 1 5 -
solve 3
want 4 3 -
solve 3
want 5 1 -
solve 3
turn 1 3
turn 5 5
solve 3
solve 03
want 5 1 W
want 4 3 W
solve 3
""",
    """bench
v.v.v
r.g.b
%.%.%
.....
o.o.o
end
targets
light
want 5 1 R
want 5 3 G
want 5 5 C
targets
follow 1 1 R
follow 1 1 G
put b 2 3
put / 5 3
light
cells
targets
follow 1 5 B
turn 3 1
turn 3 3
turn 3 5
light
cells
solve 3
""",
    """bench
^
end
light
follow 1 1 R
cells
targets
solve 0
turn 1 1
put . 1 1
light
cells
turn 1 1
put 9 1 1
turn 2 1
follow 1 1 R
undo
undo
undo
show
bench
11
end
put . 1 1
turn 1 2
cells
light
""",
]

_OGRE = """fighter ogre
  health 40
  speed 3
  guard 2
  skill smash front wait 1: hit 14, stun for 1
  skill club front wait 0: hit 8
  trait hurt self: might 2 for 2
end
"""
_ELF = """fighter elf
  health 22
  speed 9
  skill mend hurt wait 2: heal 6
  skill arrow weakest wait 0: hit 7, poison 2 for 2
  trait fall cause: hit 5
  trait start team: shield 3 for 1
end
"""
_IMP = """fighter imp
  health 9
  speed 12
  skill bite back wait 0: leech 4
  trait kill self: heal 5, haste 5 for 3
end
"""

HAND["arena"] = [
    _OGRE + _ELF + """fighter imp
  health 9
  speed 12
  skill bite back wait 0: leech 4
  skill none all wait 21: cure
end
show elf
battle ogre vs elf
watch ogre vs elf elf
totals ogre elf vs ogre ogre
change ogre speed 100
change ogre guard 0
best 2 vs ogre ogre
battle ogre vs imp
battle ogre vs
""",
    "",
    """# nothing

fight a vs b
battle
battle a vs b
battle a b
battle vs b
battle a vs
battle a vs b vs c
battle a a a a a a vs b
battle a vs b b b b b b
battle A vs b
best 0 vs a
best 4 vs a
best 1 vs a
best x vs a
best vs a
best 1 2 vs a
best 0 vs A
change a health 0
change a health 1000
change a speed 0
change a power 3
change a speed -3
change a guard
change a guard 100
show
show a b
show vs
show a
end
health 3
fighter last
health 3
""",
    """fighter
end
fighter a b
end
fighter A
end
fighter vs
end
fighter a1
end
fighter a
end
fighter a
health 3
end
fighter a
speed 3
end
fighter a
speed 3
health 3
end
fighter a
health
end
fighter a
health 1000
end
fighter a
health 0
end
fighter a
health 3
health 1000
end
fighter a
health 3
speed 100
end
fighter a
guard 100
end
fighter a
power 3
end
fighter a
end x
end
fighter a
health 3
speed 0
skill x front wait 0 : hit 1
trait start self : might 99 for 20
skill x front wait 0 : hit 100
end
fighter a
health 003
speed 00
skill x front wait 020:hit 01,cure  ,  stun for 2
trait start self:might 99 for 20
end
show a
best 2 vs a
best 1 vs a
fighter a
health 3
end
fighter b
skill x front wait 21 : hit 100
end
fighter b
skill x front wait 20 : hit 100, hit 0
end
fighter b
skill x front wait 20 : hit 10, stun for 21
end
fighter b
skill x front wait 20 : poison 0 for 21
end
fighter b
skill x front wait 20 : poison 1 for 0
end
fighter b
health 5
""",
    "".join("fighter b\n  %s\nend\n" % line for line in [
        "skill x front wait 1", "skill x front wait 1 :", "skill x front wait 1 : hit", "skill x front wait 1 : hit 1,",
        "skill x front wait 1 : , hit 1", "skill x front wait 1 : hit 1 for 2", "skill x front wait 1 : cure 1",
        "skill x front wait 1 : stun 1 for 1", "skill x front wait 1 : stun 1", "skill x front wait 1 : might 1",
        "skill x front wait 1 : kick 1", "skill x cause wait 1 : hit 1", "skill x enemy wait 1 : hit 1",
        "skill x front : hit 1", "skill X front wait 1 : hit 1", "skill vs front wait 1 : hit 1",
        "skill front wait 1 : hit 1", "skill x front wait x : hit 1", "skill x front wait 1 hit 1",
        "trait start : hit 1", "trait front start : hit 1", "trait win front : hit 1", "trait start front hit 1",
        "trait start front wait 1 : hit 1", "trait start front : hit 0", "trait start cause : hit 1", "health 5 5",
        "health -5", "health 5 :", "health : 5", "speed x", "skill : x front wait 1 : hit 1"]) + "show b\n",
    _OGRE + _ELF + _IMP + """show imp
show ogre
watch imp vs elf
watch imp imp vs ogre elf
watch elf vs elf
totals imp imp imp vs ogre
best 1 vs ogre
best 2 vs elf imp
best 3 vs ogre elf imp
change imp health 1
best 1 vs ogre
battle imp vs imp
battle ogre ogre ogre ogre ogre vs imp imp elf elf elf
totals ogre vs ogre
""",
    """fighter wall
  health 50
  speed 1
  guard 99
  skill wait hurt wait 0: heal 9
end
fighter bomb
  health 1
  speed 5
  skill boom self wait 0: hit 1
  trait fall all: hit 50, hit 50
  trait fall team: heal 9
  trait kill team: heal 1
end
fighter spike
  health 5
  speed 4
  skill poke front wait 0: hit 1
  trait hurt cause: hit 3
  trait hurt cause: hit 3
  trait fall cause: hit 99
  trait fall self: heal 9
end
fighter mine
  health 60
  speed 0
  skill none self wait 20: cure
  trait start all: hit 60
end
battle wall vs wall
watch bomb vs bomb
watch bomb vs wall
watch bomb bomb vs spike spike
watch spike vs spike
watch spike spike vs wall
watch mine vs mine
watch mine vs bomb spike wall
watch mine mine vs mine wall
battle mine mine vs wall spike
totals bomb wall vs bomb wall
best 2 vs wall
best 1 vs mine
best 3 vs spike spike
best 1 vs bomb
""",
    """fighter witch
  health 30
  speed 7
  skill curse all wait 3: poison 4 for 3, weak 3 for 2, slow 9 for 2
  skill drain weakest wait 1: leech 6
  skill zap back wait 0: hit 3
end
fighter monk
  health 35
  speed 6
  guard 1
  skill clean team wait 4: cure, armour 2 for 2
  skill bless hurt wait 2: heal 8, haste 5 for 2, might 4 for 2
  skill slap front wait 0: hit 5
  trait hurt team: shield 2 for 2
end
fighter sleeper
  health 28
  speed 6
  skill lull all wait 2: stun for 2
  skill nap self wait 1: shield 9 for 3
end
watch witch vs monk
watch witch witch vs sleeper monk
watch sleeper vs sleeper
totals witch monk sleeper vs monk witch sleeper
totals sleeper monk vs witch witch
best 2 vs witch monk
best 3 vs witch witch witch
change witch speed 0
change monk guard 9
watch monk vs witch
show monk
""",
    """fighter a
  health 10
  speed 5
  skill hit front wait 0: hit 3, hit 3
  trait start self: poison 3 for 9
  trait hurt self: heal 2
end
fighter b
  health 12
  speed 5
  skill all all wait 0: leech 2, shield 1 for 3
  trait kill all: hit 1
  trait start front: slow 9 for 3
end
fighter c
  health 7
  speed 5
  skill team team wait 0: poison 7 for 1, heal 1
  trait fall team: heal 5
  trait fall all: hit 4
end
fighter d
  health 7
  speed 5
  skill own team wait 5: hit 4
  skill back back wait 2: hit 9, stun for 1
  trait hurt cause: weak 5 for 1
end
watch a vs b
watch a a vs b b
watch c vs a
watch c c vs b
watch d c vs b a
watch d vs c
watch d d vs d
totals a b c d a vs d c b a b
best 3 vs a b c d
best 2 vs b b
""",
    _OGRE + _OGRE + """fighter tank
  guard 5
  trait start back: armour 1 for 1
  health 80
  skill hug self wait 0: shield 8 for 2
  speed 2
end
fighter rush
  health 15
  speed 30
  skill stab weakest wait 0: hit 6
  skill never front wait 0: hit 99
  trait kill cause: hit 9
  trait start cause: hit 9
end
watch tank vs rush
battle tank vs ogre
change tank guard 0
change rush health 0999
show rush
watch rush vs ogre tank
best 2 vs tank
best 4 vs tank tank
best 3 vs tank tank tank
best 3 vs tank foo bar
battle foo vs bar
change foo health 5
change foo health 0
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
    return " ".join(words)


# ------------------------------------------------------------------ knit
_SIZE = {"k": (1, 1), "p": (1, 1), "sl": (1, 1), "yo": (0, 1), "m1": (0, 1), "k2tog": (2, 1), "ssk": (2, 1),
         "sk2p": (3, 1), "kfb": (1, 2), "bo": (1, 0), "c4f": (4, 4), "c4b": (4, 4), "c6f": (6, 6), "c6b": (6, 6)}


def _group(rng, depth):
    """A random list of items as (text, takes, makes)."""
    texts, takes, makes = [], 0, 0
    for _ in range(rng.randint(1, 4)):
        if depth and rng.random() < 0.25:
            text, t, m = _group(rng, depth - 1)
            text = "( %s )" % text
        else:
            text = rng.choices(list(_SIZE), [9, 9, 2, 2, 1, 2, 2, 1, 1, 0.3, 1, 1, 0.5, 0.5])[0]
            t, m = _SIZE[text]
        times = rng.choice([1, 1, 2, 3])
        if times > 1:
            text += " %d" % times
        texts.append(text)
        takes += t * times
        makes += m * times
    return ", ".join(texts), takes, makes


def _row(rng, needle):
    """A row that usually works off the needle, and the new number of stitches."""
    for _ in range(50):
        text, takes, makes = _group(rng, 1)
        if not takes or takes > needle or makes * needle > takes * 60:
            continue
        times, rest = divmod(needle, takes)
        edge = rng.choice(["k", "p"])
        if not rest:
            return "( %s ) %s" % (text, rng.choice(["to end", str(times)])), times * makes
        if rng.random() < 0.5:
            return "%s %d, ( %s ) to end" % (edge, rest, text), rest + times * makes
        return "( %s ) to last %d, %s %s" % (text, rest, edge, rng.choice(["to end", str(rest)])), rest + times * makes
    return "k to end", needle


def _pattern(name, rng, rows, cast):
    kind = rng.choice(["flat", "round"])
    lines, needle, made = ["pattern %s %s" % (name, kind), "  cast %d" % cast], cast, 0
    level = 0
    for _ in range(rows):
        text, new = _row(rng, needle)
        if new < 1:
            text, new = "k to end", needle
        lines.append("  row " + text)
        made += 1
        level = level + 1 if new == needle else 0
        needle = new
        if level and rng.random() < 0.3:
            back = rng.randint(1, level)
            if kind == "round" or back % 2 == 0:
                lines.append("  again %d %d" % (back, rng.randint(1, 3)))
    return lines + ["end"]


def _knit(rng):
    lines = ["motif rib = k 2, p 2", "motif wave = k2tog, yo"]
    names = rng.sample(["hat", "sock", "scarf", "mitt", "shawl", "cowl"], rng.randint(2, 5))
    for number, name in enumerate(names, 1):
        block = _pattern(name, rng, rng.randint(1, 9), rng.randint(4, 40))
        if rng.random() < 0.4:
            block.insert(-1, "  row rib to last 2, wave" if rng.random() < 0.5 else "  row k to last 3, p 3")
        if rng.random() < 0.3:
            spot = rng.randrange(1, len(block) - 1)
            block[spot] = "  " + (_corrupt(block[spot].strip(), rng) or "x")
        lines += block
        for _ in range(rng.randint(2, 7)):
            one = rng.choice(names[:number])
            line = rng.choice(["knit " + one, "chart " + one, "count " + one, "write %s %d" % (one, rng.randint(1, 8)),
                               "write %s %d" % (one, rng.randint(1, 3)), "compare %s %s" % (one, rng.choice(names[:number])),
                               "fits " + one, "list"])
            lines.append(_corrupt(line, rng) if rng.random() < 0.05 else line)
    return _join(lines)


# ------------------------------------------------------------------ dice
def _pool(rng):
    count = rng.choice(["", "", "2", "3", "4", "5"])
    if rng.random() < 0.8:
        text = "%sd%d" % (count, rng.choice([2, 3, 4, 6, 6, 8, 10, 12]))
    else:
        text = "%sd{%s}" % (count, ", ".join(str(rng.randint(0, 9)) for _ in range(rng.randint(2, 5))))
    if rng.random() < 0.2:
        text += " reroll %d" % rng.randint(1, 3)
    if rng.random() < 0.15:
        text += " explode"
    return text, int(count or 1)


def _factor(rng, depth, names):
    roll = rng.random()
    if names and roll < 0.3:
        return rng.choice(names)
    if roll < 0.55 or depth == 0:
        return _pool(rng)[0]
    if roll < 0.65:
        text, count = _pool(rng)
        return "%s keep %s %d" % (text, rng.choice(["high", "low"]), rng.randint(1, count))
    if roll < 0.72:
        return "count(%s %s %d)" % (_pool(rng)[0], rng.choice(["<", "<=", "=", "<>", ">=", ">"]), rng.randint(1, 6))
    if roll < 0.8:
        return "%s(%s, %s)" % (rng.choice(["max", "min"]), _sum(rng, depth - 1, names), _sum(rng, depth - 1, names))
    if roll < 0.87:
        return "(if %s then %s else %s)" % (_cond(rng, depth - 1, names), _sum(rng, depth - 1, names),
                                            _sum(rng, depth - 1, names))
    if roll < 0.92:
        return "-" + _factor(rng, depth - 1, names)
    return str(rng.randint(0, 12))


def _sum(rng, depth, names):
    text = _factor(rng, depth, names)
    if rng.random() < 0.45:
        text += " %s %s" % (rng.choice(["+", "+", "-"]), _factor(rng, depth, names))
    if rng.random() < 0.15:
        text = "(%s) %s %d" % (text, rng.choice("*/"), rng.randint(2, 4))
    return text


def _cond(rng, depth, names):
    roll = rng.random()
    if depth and roll < 0.2:
        return "%s %s %s" % (_cond(rng, depth - 1, names), rng.choice(["and", "or"]), _cond(rng, depth - 1, names))
    if depth and roll < 0.3:
        return "not [%s]" % _cond(rng, depth - 1, names)
    right = str(rng.randint(1, 9)) if rng.random() < 0.7 else _sum(rng, 0, names)
    return "%s %s %s" % (_sum(rng, 0, names), rng.choice(["<", "<=", "=", "<>", ">=", ">"]), right)


def _dice(rng):
    lines, known = [], []
    for _ in range(rng.choice([8, 15, 25, 35])):
        local, tail = [], ""
        if rng.random() < 0.35:
            parts = []
            for name in ["x", "y"][:rng.randint(1, 2)]:
                parts.append("%s = %s" % (name, rng.choice(["d6", "d8", "2d4", "d10", "d4 + 1"] + local)))
                local.append(name)
            tail = " with " + ", ".join(parts)
        names = local * 3 + known
        if rng.random() < (0.5 if local else 0.08):
            tail = " given %s%s" % (_cond(rng, 1, local), tail)
        word = rng.choice(["define", "show", "show", "stats", "stats", "chance", "chance", "versus", "target"])
        body = _sum(rng, 2, names)
        if word == "define":
            name = rng.choice(["hit", "luck", "blow", "gain"])
            line = "define %s = %s" % (name, body)
        elif word == "chance":
            line = "chance " + _cond(rng, 2, names)
        elif word == "versus":
            line = "versus %s, %s" % (body, _sum(rng, 1, names))
        else:
            line = word + (" %d " % rng.randint(1, 100) if word == "target" else " ") + body
        line += tail
        if rng.random() < 0.08:
            line = _corrupt(line, rng)
        elif word == "define" and name not in known:
            known.append(name)
        lines.append(line)
    return _join(lines)


# ----------------------------------------------------------------- beams
def _bench(rng, rows, cols, density):
    grid = [["." if rng.random() > density else rng.choices("/\\%&PrgbXo", [6, 6, 4, 4, 2, 1, 1, 1, 1, 3])[0]
             for _ in range(cols)] for _ in range(rows)]
    cells = [(r, c) for r in range(rows) for c in range(cols)]
    rng.shuffle(cells)
    for _ in range(rng.randint(1, 3)):
        r, c = cells.pop()
        grid[r][c] = rng.choice("^>v<")
    for digit in range(1, rng.randint(1, 4)):
        for _ in range(2):
            r, c = cells.pop()
            grid[r][c] = str(digit)
    return grid


def _find(grid, chars, rng):
    found = [(r, c) for r, row in enumerate(grid, 1) for c, x in enumerate(row, 1) if x in chars]
    if not found or rng.random() < 0.05:
        return "%d %d" % (rng.randint(1, len(grid) + 1), rng.randint(1, len(grid[0])))
    return "%d %d" % rng.choice(found)


def _beams(rng):
    lines = []
    for _ in range(rng.randint(1, 2)):
        rows, cols = rng.randint(3, 9), rng.randint(3, 12)
        grid = _bench(rng, rows, cols, rng.choice([0.15, 0.25, 0.35]))
        lines += ["bench"] + ["".join(row) for row in grid] + ["end", "light", "targets"]
        for _ in range(rng.choice([5, 12, 25])):
            word = rng.choice(["put", "turn", "turn", "want", "want", "undo", "show", "light", "light", "cells", "targets",
                               "follow", "follow", "solve"])
            line = word
            if word == "put":
                line += " %s %s" % (rng.choice("./\\%&PrgbXo>v"), _find(grid, "./\\%&PrgbXo", rng))
            elif word == "turn":
                line += " " + _find(grid, "/\\%&^>v<", rng)
            elif word == "want":
                line += " %s %s" % (_find(grid, "o", rng), rng.choice("RGBYMCW---"))
            elif word == "follow":
                line += " %s %s" % (_find(grid, "^>v<", rng), rng.choice("RGB"))
            elif word == "solve":
                line += " %d" % rng.choice([0, 1, 1, 2, 2, 3])
            lines.append(_corrupt(line, rng) or "x" if rng.random() < 0.04 else line)
    return _join(lines)


# ----------------------------------------------------------------- arena
def _effects(rng, kinds):
    parts = []
    for _ in range(rng.choice([1, 1, 2, 3])):
        kind = rng.choice(kinds)
        if kind in ("hit", "leech", "heal"):
            kind += " %d" % rng.randint(2, 12)
        elif kind == "stun":
            kind += " for %d" % rng.randint(1, 2)
        elif kind != "cure":
            kind += " %d for %d" % (rng.randint(1, 5), rng.randint(1, 4))
        parts.append(kind)
    return ", ".join(parts)


_HARM = ["hit", "hit", "hit", "hit", "leech", "poison", "weak", "slow", "stun"]
_HELP = ["heal", "heal", "cure", "shield", "might", "haste", "armour"]


def _fighter(name, rng):
    lines = ["  health %d" % rng.randint(10, 70), "  speed %d" % rng.randint(0, 12)]
    if rng.random() < 0.5:
        lines.append("  guard %d" % rng.randint(0, 4))

    def aimed(extra=()):
        harm = rng.random() < 0.65
        target = rng.choice(["front", "back", "weakest", "all"] + list(extra) if harm else ["self", "hurt", "team"])
        return target, _effects(rng, _HARM if harm else _HELP)

    for skill in rng.sample(["bash", "bite", "sing", "glare"], rng.randint(0, 2)):
        target, effects = aimed()
        lines.append("  skill %s %s wait %d: %s" % (skill, target, rng.randint(0, 4), effects))
    lines.append("  skill punch front wait 0: hit %d" % rng.randint(3, 12))
    for _ in range(rng.choice([0, 1, 1, 2])):
        event = rng.choice(["start", "hurt", "hurt", "fall", "kill"])
        target, effects = aimed(["cause"] * 3 if event in ("hurt", "fall") else [])
        lines.append("  trait %s %s: %s" % (event, target, effects))
    if rng.random() < 0.1:
        spot = rng.randrange(len(lines))
        lines[spot] = "  " + (_corrupt(lines[spot].strip(), rng) or "x")
    return ["fighter " + name] + lines + ["end"]


def _arena(rng):
    names = rng.sample(["ogre", "elf", "imp", "witch", "monk", "golem", "bard"], rng.randint(3, 6))
    lines = []
    for name in names:
        lines += _fighter(name, rng)

    def team(most):
        return " ".join(rng.choice(names) for _ in range(rng.randint(1, most)))

    for _ in range(rng.randint(5, 14)):
        line = rng.choice(["battle %s vs %s" % (team(5), team(5)), "watch %s vs %s" % (team(3), team(3)),
                           "totals %s vs %s" % (team(4), team(4)), "best %d vs %s" % (rng.randint(1, 3), team(3)),
                           "change %s %s %d" % (rng.choice(names), rng.choice(["health", "speed", "guard"]),
                                                rng.randint(1, 20)),
                           "show " + rng.choice(names)])
        lines.append(_corrupt(line, rng) or "x" if rng.random() < 0.05 else line)
    return _join(lines)


def make(name, rng):
    return {"knit": _knit, "dice": _dice, "beams": _beams, "arena": _arena}[name](rng)


# ------------------------------------------------------------------- big
def _big_knit(rng):
    lines = ["motif rib = k 2, p 2"]
    for number in range(45):
        name = "p%d" % number
        lines += _pattern(name, rng, 22, rng.randint(40, 56))
        lines += ["knit " + name, "count " + name, "fits " + name]
        lines += ["write %s %d" % (name, row) for row in range(1, 23)]
        if number:
            lines.append("compare %s p%d" % (name, number - 1))
    return _join(lines)


def _big_dice(rng):
    lines = ["define blow = if x = 20 then 4d6 else if x >= 11 then 2d6 else 0 with x = d20"]
    for _ in range(12):
        side = rng.randint(8, 12)
        lines += ["stats %dd%d explode keep high %d" % (rng.randint(8, 11), side, rng.randint(4, 6)),
                  "versus %dd20, %dd%d explode" % (rng.randint(5, 8), rng.randint(6, 9), side),
                  "chance x + y > z + d6 and x <> y given x * y > %d with x = d12, y = d12, z = 2d6" % rng.randint(5, 40),
                  "stats 5d%d * 3d%d" % (rng.randint(6, 9), side),
                  "target %d blow + blow + blow + %dd6" % (rng.randint(5, 95), rng.randint(1, 5)),
                  "stats max(a, b) - min(a, b, c) + d%d with a = d20, b = d12, c = d%d" % (side, rng.randint(4, 8))]
    return _join(lines)


def _big_beams(rng):
    lines = []
    for _ in range(3):
        grid = _bench(rng, 45, 60, 0.08)
        lines += ["bench"] + ["".join(row) for row in grid] + ["end"]
        for _ in range(30):
            lines += ["turn " + _find(grid, "/\\%&^>v<", rng), "light", "cells", "targets",
                      "follow %s %s" % (_find(grid, "^>v<", rng), rng.choice("RGB"))]
    for _ in range(14):
        grid = _bench(rng, 14, 18, 0.13)
        grid[0][0] = ">"
        lines += ["bench"] + ["".join(row) for row in grid] + ["end", "targets", "solve 2"]
    return _join(lines)


def _big_arena(rng):
    names = ["ogre", "elf", "imp", "witch", "monk", "golem", "bard", "troll"]
    lines = []
    for name in names:
        block = _fighter(name, random.Random(name))
        lines += block
    for _ in range(9):
        teams = [" ".join(rng.choice(names) for _ in range(4)) for _ in range(3)]
        lines += ["best 3 vs " + teams[0], "best 2 vs " + teams[1], "watch %s vs %s" % (teams[0], teams[2]),
                  "totals %s vs %s" % (teams[1], teams[2]),
                  "change %s speed %d" % (rng.choice(names), rng.randint(0, 15))]
    return _join(lines)


def big(name, rng):
    return {"knit": _big_knit, "dice": _big_dice, "beams": _big_beams, "arena": _big_arena}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in ("knit", "dice", "beams", "arena"):
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
