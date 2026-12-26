"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("terms", "waterworks", "crates", "workshop")
HAND = {}

HAND["terms"] = ["""operator + 4 left
operator * 5 left
operator - 7 prefix
operator = 2 none
operator ** 5 right
rules peano
  zero: 0 + Y -> Y
  next: s(X) + Y -> s(X + Y)
  none: 0 * Y -> 0
  more: s(X) * Y -> Y + X * Y
end
list peano
use peano
reduce s(s(0)) * s(s(s(0)))
trace 3 s(0) * (a + b)
strategy outermost
trace 3 s(0) * (0 + b)
rules sums
  minus: - -X -> X
  apart: -(X + Y) -> -X + -Y
  same: X = X -> yes
end
rules lists
  put: insert(X, nil) -> cons(X, nil)
  front: insert(X, cons(Y, R)) -> cons(X, cons(Y, R)) when X less Y
  back: insert(X, cons(Y, R)) -> cons(Y, insert(X, R)) when Y less X
  twice: insert(X, cons(X, R)) -> cons(X, R)
  count: size(cons(X, R)) -> $add(1, size(R))
  nothing: size(nil) -> 0
end
use sums lists
overlaps
strategy innermost
reduce size(insert(4, insert(2, insert(7, insert(4, nil)))))
usage
equal -(a + b), -a + - - -b
reduce -(-a * (b + -c)) = - -(d * (a = b))
explore 5 - - -(a + b)
match f(X, g(Y), X), f(1 + 2, g(Z), 1 + 2)
unify f(X, g(X), 3), f(h(Y), Z, Y)
unify f(X), X
tree f(a + 2 * X)
rules wrong
  one: X -> 1
  two: f(X) -> g(Y) when Z less 3
  three: f(a = b = c) -> 2
  four f(x) -> 1
  five: f(x) -> 1 when X is big
  six: f($div(1, 0) -> 1
end
use lists peano sums rest
reduce 3 + 4 ; 5
limit 0
stop
"""]
HAND["waterworks"] = ["""tank hill 6000 1500
tank low 3000 2400
pump big river low 40 10
pump lift low hill 30 0
pipe back hill low 5
pipe creek river low 8
village oak hill 4 30 20 25
village elm low 2 12 9 14
rule fill if hill below 1200 then start lift
rule full if hill above 5000 then stop lift
rule feed if low below 1500 then start big
rule rest if low above 2900 then stop big
at 1:07:00 close back
at 1:20:00 open back
log on
plans
show
run 1:07:30
show
start lift
fail big 1:09:00
fail big 1:10:00
until low below 500 2:00:00
reserve low 1:12:00
start big
forecast 2:06:00
run 1:18:00
plans
drop rest
until hill above 2999 1:20:00
log off
run 2:12:00
chart low 45
report
way oak
show
tank hill 5 5
pipe x low sea 5
rule y if low below 3001 then open back
rule y if low below 300 then open lift
run 2:12:00
village z low 1 2 3
swim
"""]
HAND["crates"] = ["""level cellar
  XXXXX
  X_m_XXX
  X_co__X
  X_c___X
  XX_o_XX
  XXXXX
end
play cellar
show
solve 20
bound
dead
reach
walk 4 2
go 2u2rd5l
go r2d
moves
check
trail
undo 3
redo 1
undo 9
mark here
push 3 3 3 4
push 4 3 5 4
show
back here
solve 9
go 2dRd2r2ulD2luR2l
redo 1
check
levels
scores
try cellar 2l
try cellar rdldrDl
try cellar l2dRd2r2ulD2luR
level attic
  Xmc_o
  _
  Xoc
end
level stairs
  XX
  XcM
  X-c
end
level attic
  mcco
end
play attic
walk 1 5
push 1 2 1 3
push 1 3 1 1
walk 2 1
undo 5
back here
solve 0
climb
scores
"""]
HAND["workshop"] = ["""part cart 2
part wheel 0
part axle 4
part board 10
part nail 100
part iron 0
part rope 5
recipe cart 1
  4 wheel
  2 axle
  6 board
  40 nail
end
recipe wheel 2
  3 board
  1 iron
  15 nail
end
recipe axle 3
  2 iron
end
supplier smith 3
supplier mill 5
supplier fair 9
offer smith iron 1 4.50
offer smith nail 100 0.05
offer smith nail 1000 0.03
offer mill board 1 2.20
offer mill board 20 1.75
offer fair iron 10 3
offer fair nail 50 0.05
tree cart
used iron
needs cart 1
best nail 610
best iron 8
order smith nail 1000
order mill board 18
order mill board 30
order smith iron 5
cancel 2
stock nail 40 0.06
stock iron 1 4
day 5
orders
make wheel 1
plan cart 1
make cart 1
day 6
list
build cart 1
lots wheel
history wheel
lots nail
sell cart 1 95 anna
sell wheel 1 5.50 bert
stock wheel 3 7.35
sell wheel 1 8 bert
sell wheel 3 5 carl
scrap nail 7
scrap rope 1
low
sales
customers
classes
list
recipe iron 1
  2 rope
  1 ropes
  0 nail
  3 rope
end
recipe iron 1
  1 cart
end
order fair iron 5
make rope 2
build cart 3
cancel 1
day 6
paint cart
"""]

HAND["terms"] += [
    "",
    """# nothing

  # more
usage
overlaps
reduce
reduce 5
reduce X
trace
trace 5
trace x a
trace 0 a
trace 101 a
trace 3 a
equal
equal a
equal a b
equal a,
equal a, b, c
equal a, a
equal X, Y
match a
match a, a
match a, X
match X, X
match X, f(X)
match f(X, Y), f(Y, X)
unify X, X
unify X, Y
unify f(X, Y), f(Y, X)
unify f(X, Y, Z), f(Y, Z, a)
unify f(X, g(X)), f(g(Y), X)
unify 3, 4
unify 3, a
unify f(a), f(a, b)
unify f(X, 3), g(3, X)
tree
tree f(a, 3, X, $add(1, 2))
tree 007
explore 21 a
explore 0 $add(1, 2)
explore 1 $add($add(1, 2), $add(3, 4))
explore 2 $add($add(1, 2), $add(3, 4))
explore 9 $add($add(1, 2), $add(3, 4))
use
use 3x
use nothing
list
list Big
list when
list nothing
rules
when a
end
rules X
nonsense
end
rules a b
end
rules empty
end
list empty
use empty empty
usage
strategy
strategy fast
strategy outermost now
limit 100001
limit 1 2
limit
operator
operator -> 3 left
operator a 3 left
operator ++++ 3 left
operator ( 3 left
operator + 0 left
operator + 10 left
operator + 3 middle
operator + 3
end
Reduce a
rules open
one: a -> b
""",
    """operator + 4 left
operator + 4 left
operator + 4 right
operator + 5 left
operator + 8 prefix
operator + 8 prefix
operator ^ 6 right
operator <=> 1 none
operator ~ 3 prefix
operator % 3 prefix
operator ! 9 prefix
operator / 5 left
operator / 5 none
tree a + b + c
tree a ^ b ^ c
tree (a ^ b) ^ c
tree a <=> b <=> c
tree (a <=> b) <=> c
tree ~ ~ + + a
tree ~ % a <=> b
tree ~ a + b
tree a + ~ b
tree a + (~ b)
tree + a ^ b
tree + (a ^ b)
tree a / + b
tree a / !b
tree !!b
tree ! !b
tree !(a / b)
reduce ! ( ! ( b ) )
reduce ((((a))) + ((b + (c + d))))
reduce (a / b) / (c / d) ^ (e ^ f) ^ g + ~ a
reduce (a / b) / (c / d) ^ (e ^ f) ^ g + (~(a + b) + ~ ! + + d)
reduce ~(a <=> b)
reduce + ~ a
reduce f(+ a, (b, c))
reduce f(, a)
reduce f()
reduce f(a
reduce f(a,   
reduce f a
reduce X(a)
reduce 3(a)
reduce a )
reduce a + 
reduce a + + 
reduce a <= b
reduce a -> b
reduce a : b
reduce $add
reduce $add(1)
reduce $add(1, 2, 3)
reduce $foo(1, 2)
reduce $ add(1, 2)
reduce $addx(1, 2)
reduce a . b
reduce 3a
reduce _a
reduce a_b1 + A_1
reduce 999999999999
reduce 1000000000000
reduce 0001000000000000 ; b
reduce b ; 1000000000000
reduce 000000000000000000000007
reduce when
reduce f(when)
equal a + b + c, a + (b + c)
""",
    """reduce $add(999999999998, 1)
reduce $add(999999999999, 1)
reduce $sub(5, 7)
reduce $sub(7, 7)
reduce $mul(1000000, 1000000)
reduce $mul(1000000, 999999)
reduce $div(17, 5)
reduce $div(17, 0)
reduce $mod(17, 5)
reduce $mod(17, 0)
reduce $lt(1, 2)
reduce $lt(2, 2)
reduce $eq(2, 2)
reduce $eq(2, a)
reduce $eq(2, 3)
reduce $eq(X, $mul(3, 4))
rules fac
  if1: if(true, X, Y) -> X
  if2: if(false, X, Y) -> Y
  fac: fac(N) -> if($eq(N, 0), 1, $mul(N, fac($sub(N, 1))))
end
use fac
reduce fac(3)
limit 20
reduce fac(3)
equal fac(1), 1
strategy outermost
limit 1000
reduce fac(10)
reduce fac(30)
trace 12 fac(2)
trace 100 fac(1)
equal fac(3), $add(fac(2), 4)
equal fac(3), fac(4)
usage
use fac fac
reduce fac(2)
usage
overlaps
explore 3 fac(1)
explore 12 fac(1)
rules grow
  double: d(X) -> d(c(X, X))
  long: l(X) -> l(s(X))
  turn: t(X, Y) -> t(Y, X)
  num: 5 -> five
  five: five -> 5
end
use grow
reduce d(a)
trace 100 d(a)
reduce l(a)
reduce t(1, 2)
equal d(a), 1
equal 1, t(a, b)
explore 20 d(a)
explore 20 t(a, b)
explore 20 5
reduce f(5)
strategy innermost
reduce l(l(a))
usage
rules many
  one: a -> f(a, a)
  two: a -> b
  three: a -> c
end
use many
explore 3 a
explore 20 a
overlaps
""",
    """rules tests
  small: f(X) -> small when X less 10
  big: f(X) -> big when 99 less X
  num: f(X) -> number when X is number
  name: f(X) -> name(X) when X is name
  not: g(X, Y) -> two when X not Y, X not 3, 1 less 2
  same: g(X, X) -> one
  never: h(X) -> 1 when 2 less 1
  odd: h(X) -> 2 when 2 is number
  put: p(X, Y, Z) -> q(Z, Y) when X is number, Y less X, Z is name
end
list tests
use tests
reduce k(f(9), f(10), f(100), f(a), f(X), f(s(a)), f($foo))
reduce k(f(9), f(10), f(100), f(a), f(X), f(s(a)), f($add))
reduce k(g(1, 2), g(2, 2), g(3, 2), g(2, 3), g(a, b), g(X, X), h(1))
reduce k(p(3, 2, a), p(3, 3, a), p(a, 2, a), p(3, 2, 1), p(3, X, a), p(3, 2, a(b)))
overlaps
usage
rules bad
  X -> 1
  a -> 1
  Lab: a -> 1
  3: a -> 1
  when: a -> 1
  one: a - 1
  one: a
  one: a ->
  one: a -> 1 when
  one: a -> 1 when a less 1
  one: a -> 1 when 1 less a
  one: a -> 1 when 1 more 2
  one: a -> 1 when 1 is
  one: a -> 1 when 1 is number,
  one: a -> 1 when 1 is number 2
  one: a -> 1 when 1 is number, 1 less 2 3
  one: X -> Y
  one: a(X) -> b(Y, Z) when Q less 1
  one: a(X) -> b(X) when X less 1, 1 less Q
  one: a(X) -> b(X) when X not Q
  one: a(X) -> b(X) when Q is name
  one: a -> 1
  one: a -> 2
  one: a -> 2 ; 3
  two a -> 2
end
list bad
rules bad
  one: X -> Y
  one: a -> 2
end
rules tests
end
list tests
reduce f(5)
use tests
reduce f(5)
""",
    """operator . 3 left
operator * 5 left
operator / 6 prefix
operator = 2 right
rules group
  unit: e * X -> X
  inverse: /X * X -> e
  assoc: X * Y * Z -> X * (Y * Z)
end
list group
use group
overlaps
reduce a * b * c * d * (e * a) * /a
reduce / /a * /a
explore 4 a * b * c * d * e
strategy outermost
overlaps
trace 9 (a * b) * (c * d) * /(c * d)
rules loop
  swap: f(X, Y) -> f(Y, X)
  drop: f(f(X, Y), Z) -> g(Y)
end
use loop
limit 50
overlaps
rules bool
  one: X = true -> X
  two: true = X -> X
  not: / /X -> X
  nota: /true -> false
end
use bool group
limit 1000
overlaps
reduce /(true = / /true) = true
usage
unify X = Y = Z, a * b = Y
unify f(X, Y, X), f(g(Y), g(Z), g(g(3)))
unify f(X, Y, X), f(g(Y), g(Z), g(g(Y)))
match X * Y, a * b * c
match X * X, a * b * (a * b)
match X * X, a * b * a * b
match f(X, 3), f(3, 3)
match f(X, 3), f(3, a)
match f(X, 3), 3
""",
]

HAND["waterworks"] += [
    "",
    """# nothing

show
plans
report
forecast 1:00:01
forecast 1:00:00
run
run 1:00:00
run 0:10:00
run 100:00:00
run 1:24:00
run 1:10:60
run 1:9:00
run 1:09:0
run 10:00
run 001:00:01
run 1:00:01
show
tank
tank Big 5 5
tank big 0 0
tank big 5 6
tank big 5 006
tank big 1000001 5
tank abcdefghijklm 5 5
tank abcdefghijkl 5 5
tank river 5 5
tank drain 5 5
tank 3a 5 5
pipe p river drain 0
pipe p river drain 10001
pipe p river river 5
pipe p drain drain 5
pipe p sea lake 5
pipe p river lake 5
pipe p abcdefghijkl abcdefghijkl 5
pipe p river drain 5
pipe p sea lake 5
pump p sea lake 5 5
pump q sea lake 5 5
pump q river drain 5 61
pump q river drain 5 5
village p sea 1 1 1 1
village v sea 1 1 1 1
village v abcdefghijkl 1 1 1 10001
village v abcdefghijkl 1 1 1 1
village abcdefghijkl abcdefghijkl 1 1 1 1
rule v if abcdefghijkl above 3 then open p
rule r if sea above 6 then open x
rule r if abcdefghijkl above 6 then open x
rule r if abcdefghijkl above 5 then open x
rule r if abcdefghijkl above 5 then open q
rule r if abcdefghijkl above 5 then start p
rule r if abcdefghijkl over 5 then start p
rule r when abcdefghijkl above 5 then start q
rule r if abcdefghijkl above 5 do start q
rule r if abcdefghijkl above 5 then begin q
rule r if abcdefghijkl above 1000001 then start q
rule r if abcdefghijkl above 5 then start q
rule r if abcdefghijkl above 5 then start q
tank r 5 5
drop v
drop r
drop r
at 1:00:01 open p
at 1:00:02 open q
at 1:00:02 start p
at 1:00:02 start q
at 1:00:02 swim q
open q
open p
close p
close p
start p
stop q
start q
start q
fail p 1:01:00
fail q 1:00:01
fail q 1:01:00
fail q 1:00:00
start q
stop q
open x
stop x
log
log maybe
until sea above 6 1:00:01
until abcdefghijkl above 6 1:00:01
until abcdefghijkl above 5 1:00:01
until abcdefghijkl beside 5 1:00:01
chart sea 5
chart abcdefghijkl 0
chart abcdefghijkl 1441
chart abcdefghijkl 5
reserve sea 1:00:00
reserve abcdefghijkl 1:00:00
way p
way v
new
show
way v
Run 1:01:00
end
""",
    """log on
tank a 100 50
tank bb 100 0
pipe p1 a bb 7
pipe p2 a drain 7
pump u1 a bb 9 0
pump u2 a drain 3 2
village v1 a 5 0 0 0
village v2 bb 1 0 0 0
at 1:00:02 start u1
at 1:00:02 start u2
at 1:00:02 start u2
at 1:00:05 stop u2
at 1:00:05 stop u2
at 1:00:03 close p1
at 1:00:05 open p1
at 1:00:05 open p1
plans
run 1:00:01
show
run 1:00:02
show
run 1:00:03
show
run 1:00:04
show
run 1:00:05
show
run 1:00:06
show
start u2
stop u2
start u2
fail u1 1:00:08
show
run 1:00:07
show
run 1:00:08
start u1
run 1:00:12
show
report
chart a 1
chart bb 3
way v1
way v2
run 1:06:03
report
chart bb 10
""",
    """tank one 50 50
pipe in river one 3
village v one 0 2 3 4
log on
run 1:00:03
pump out one drain 5 1
rule low if one below 20 then stop out
rule high if one above 45 then start out
run 1:06:00
plans
drop low
drop high
stop out
until one above 49 1:06:30
until one below 0 1:06:32
rule low if one below 0 then stop out
run 2:00:00
report
chart one 60
chart one 24
chart one 1440
fail out 2:03:00
start out
pump out2 one drain 9 0
start out2
until one below 1 2:01:00
show
run 2:02:00
reserve one 2:02:01
reserve one 2:05:00
close in
reserve one 2:10:00
reserve one 2:06:03
stop out2
reserve one 2:06:03
reserve one 2:06:24
reserve one 2:07:00
forecast 2:07:00
run 2:03:01
show
report
""",
    """tank a 1000 0
tank b 1000 10
tank c 1000 20
tank d 1000 30
tank e 1000 30
pipe ab a b 5
pipe bc b c 5
pipe cd c d 5
pump bd b d 5 5
pump rc river c 5 5
pipe rb river b 5
pipe da d a 1
pipe ed e d 1
village va a 1 1 1 1
village vd d 1 1 1 1
village ve e 1 1 1 1
way va
way vd
way ve
close rb
pipe re river e 2
way ve
way vd
show
start rc
start bd
run 1:00:30
show
report
rule x1 if a below 100 then open rb
rule x2 if a above 5 then close da
rule x3 if a above 5 then open da
rule x4 if d above 100 then start rc
rule x5 if d above 100 then stop rc
log on
run 1:03:00
plans
run 1:12:00
show
chart d 13
forecast 1:18:00
new
plans
tank a 7 3
chart a 1
report
""",
]

HAND["crates"] += [
    "",
    """# nothing

levels
scores
show
undo 1
undo 0
walk 1 1
walk 0 1
walk 1 21
walk 1
go
go x
go 0u
go 1000u
go 3
go u3
go 3uU2d
play here
play
try here u
try here
solve 61
level
Xmco
end
level a b
end
level Abc
end
level a
end
level a
Xmco
X mco
end
level a
mco
XXXXXXXXXXXXXXXXXXXXX
end
level a
Xmco
Xq
X.
end
level a
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
m
end
level a
co
end
level a
mcoM
end
level a
m_
end
level a
mcccc
ccccc
end
level a
mccc
ccccc
end
level a
mcoo
end
level a
MCc
end
level a
Mc
end
level b
Xmcoo
Xc
end
level a
Xmcoo
end
play b
play a
show
check
reach
trail
moves
bound
solve 1
go r
show
go r
go 2r
bound
check
solve 5
play b
solve 60
solve 1
levels
scores
level open
mco
""",
    """level flat
_______
_o___o_
__c_c__
___m___
__c____
_oM____
end
play flat
bound
solve 60
play flat
""",
    """level flat
_______
_o___o_
__c_c__
___m___
_______
end
play flat
bound
solve 6
solve 3
walk 1 1
walk 3 3
walk 9 1
walk 1 9
undo 1
undo 1
undo 2
redo 2
redo 1
mark one
push 3 3 2 2
moves
show
push 3 5 2 6
show
undo 1
redo 1
undo 2
go l
redo 1
trail
back one
show
push 3 3 3 3
push 3 3 3 5
push 3 3 4 4
push 1 1 9 9
push 9 1 1 1
push 1 1 1 1
push 4 4 1 1
check
bound
solve 9
dead
back two
go 3dl
go uuuuuuu
trail
play flat
back one
scores
try flat r
try flat 5r
levels
""",
    """level hall
XXXXXXXXXXX
X____X____X
X_c__o__c_X
X__m_X____X
X____o____X
XXXXXXXXXXX
end
level done
MCXCo_c
end
play hall
solve 20
bound
dead
push 3 3 3 6
reach
push 3 9 3 7
push 3 9 5 6
check
moves
go 2l2r
undo 4
redo 4
solve 12
show
play done
show
solve 5
bound
check
go r
go l
reach
play hall
push 3 9 2 9
check
push 2 9 2 10
check
solve 9
bound
push 3 3 3 6
walk 2 10
walk 3 6
walk 2 9
scores
""",
    """level line
m_co_
end
play line
go 2r
show
go l
go 9l
go 3r
undo 2
go 2r
go l
walk 1 1
go r2l
mark a
undo 3
redo 3
back a
redo 1
redo 999
scores
level pair
m__
_CC
___
end
level spot
mc_
_oo
_c_
end
play pair
show
solve 5
check
push 2 2 2 1
bound
push 2 1 2 2
push 2 2 3 2
push 2 3 1 3
check
solve 3
play spot
solve 9
solve 1
bound
check
go r
check
trail
go 2d3l
trail
go 5r5l
go lllll
play pair
go 2d11r
go rr2l2r2l2r2l2r2l2r2l2r2l2r2l2r2l2r2l
trail
scores
""",
    """level maze
XXXXXXXX
X__o___X
X_XcX__X
X_c_oc_X
X_X_X__X
X__m_o_X
XXXXXXXX
end
play maze
show
dead
bound
solve 30
solve 5
push 4 3 4 5
push 3 4 2 4
push 4 6 6 6
scores
moves
trail
play maze
go u
go l
go 4l
check
solve 12
bound
""",
]

HAND["workshop"] += [
    "",
    """# nothing

list
low
sales
customers
classes
orders
day 1
day 0
day 10000
day x
part
part bolt
part Bolt 5
part 3bolt 5
part bolt 100000
part abcdefghijklmnopq 5
part abcdefghijklmnop 0
part bolt 5
part bolt 3
list
low
lots bolt
history bolt
tree bolt
used bolt
best bolt 5
plan bolt 5
needs bolt 5
build bolt 5
make bolt 1
make bolt 1000
make nut 1
build nut 1
plan nut 1
needs nut 1
best nut 1
lots nut
history nut
tree nut
used nut
stock nut 5 1
sell nut 5 1 x
scrap nut 1
stock bolt 5 .5
stock bolt 5 5.
stock bolt 5 5.5
stock bolt 5 5.555
stock bolt 5 0
stock bolt 5 0.00
stock bolt 5 100000
stock bolt 5 -1
stock bolt 0 5
stock bolt 5 99999.99
stock bolt 5 0.01
supplier s 0
supplier s 100
order s nut 5
offer s nut 5 5
supplier s 5
order s nut 5
offer s nut 5 5
order s bolt 5
offer s bolt 5 005.50
order s bolt 4
order s bolt 5
offer s bolt 5 4
order s bolt 5
supplier s 1
order s bolt 6
orders
cancel 4
cancel 0
cancel 1
cancel 1
day 2
cancel 3
day 2
day 6
lots bolt
history bolt
scrap bolt 100
scrap bolt 7
sell bolt 100 1 x
sell bolt 7 1 X
sell bolt 7 1 anna
sell bolt 2 0.01 bert
lots bolt
scrap bolt 5
lots bolt
history bolt
sales
customers
classes
end
Part x 1
recipe
end
recipe bolt
end
recipe bolt 0
5 nut
end
recipe nut 1
5 bolt
end
recipe bolt 1
end
recipe bolt 1
5
5 bolt x
x bolt
5 Bolt
5 nut
end
recipe bolt 1
1 bolt
end
list
recipe bolt 5
1 nut
""",
    """part a 1
part b 2
part c 3
part d 40
part e 0
recipe a 1
2 b
3 c
end
recipe b 4
3 c
1 d
end
recipe c 5
7 d
end
recipe d 1
1 a
end
recipe d 1
2 e
1 c
end
recipe d 1
1 e
1 d
end
used d
used c
used b
used a
used e
tree a
plan a 3
needs a 3
build a 3
supplier x 4
supplier y 4
supplier z 2
offer x d 10 2
offer y d 10 2
offer y d 100 0.5
offer z d 50 0.80
best d 5
best d 24
best d 26
best d 50
best d 101
low
plan a 3
needs a 3
order z d 50
low
list
day 3
build a 3
history c
history d
lots c
sell c 1 0.10 kim
sell a 2 100 lea
sell b 1 5 kim
sell b 1 5 kim
sell a 1 9.99 kim
sell a 1 9.99 kim
sales
customers
classes
list
make a 1
make b 1
make c 1
plan a 1
plan c 1
plan c 6
build c 6
recipe c 2
1 e
end
needs a 1
plan b 9
low
tree a
used d
used e
""",
    """part p 5
part q 5
part r 0
part s 0
stock p 3 0.10
stock p 3 0.33
stock q 7 1
stock r 100 0.10
stock s 7 1
list
classes
scrap p 1
scrap p 1
scrap p 2
lots p
sell p 1 0.01 zoe
sell p 1 0.40 adam
sales
sell q 3 0.50 adam
sell r 100 0.01 adam
sell r 1 0.01 adam
sell s 1 1.60 zoe
sales
customers
low
recipe r 3
1 p
1 q
end
low
make r 1
lots r
sell r 1 5 abc
sell r 1 5 abc
sell r 1 5 abc
stock q 2 3
make r 1
make r 2
build r 1
history r
history q
sales
customers
supplier one 9
offer one q 1 1.00
offer one q 3 0.60
offer one p 1 1
order one q 1
order one q 2
order one p 1
order one p 5
supplier one 1
order one p 2
orders
low
cancel 2
day 3
orders
day 20
orders
lots p
low
list
classes
plan r 7
plan r 20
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
        words.insert(spot, rng.choice(["x", "7", "0", ","]))
    elif action == 2:
        words[spot] = rng.choice(["0", "?", "zz", "9999", "-3"])
    else:
        words[spot] = words[spot][:-1] + rng.choice("aZ3(%")
    return " ".join(words) or "x"


def _damage(lines, rng, chance):
    """Damages some lines, but none that begin or end a block."""
    kept = ("rules", "level", "play", "recipe", "end")
    return [_corrupt(line, rng) if rng.random() < chance and not line.startswith(kept) else line for line in lines]


# ----------------------------------------------------------------- terms
_LISTS = """put: insert(X, nil) -> cons(X, nil)
front: insert(X, cons(Y, R)) -> cons(X, cons(Y, R)) when X less Y
back: insert(X, cons(Y, R)) -> cons(Y, insert(X, R)) when Y less X
twice: insert(X, cons(X, R)) -> cons(X, cons(X, R))
sort0: sort(nil) -> nil
sort1: sort(cons(X, R)) -> insert(X, sort(R))
size0: size(nil) -> 0
size1: size(cons(X, R)) -> $add(1, size(R))
join0: join(nil, S) -> S
join1: join(cons(X, R), S) -> cons(X, join(R, S))
turn0: turn(nil) -> nil
turn1: turn(cons(X, R)) -> join(turn(R), cons(X, nil))"""
_NUMBERS = """fib0: fib(0) -> 0
fib1: fib(1) -> 1
fib: fib(N) -> $add(fib($sub(N, 1)), fib($sub(N, 2))) when 1 less N
gcd0: gcd(X, 0) -> X
gcd: gcd(X, Y) -> gcd(Y, $mod(X, Y)) when 0 less Y
down0: down(0) -> nil
down: down(N) -> cons(N, down($sub(N, 1))) when 0 less N"""
_SIGNS = [("+", "left"), ("-", "left"), ("*", "left"), ("^", "right"), ("=", "none"), ("&", "right"), ("|", "left"), ("<", "none"),
          ("-", "prefix"), ("!", "prefix")]


def _term(rng, names, signs, depth):
    """The text of a random term; names: (name, number of arguments)."""
    roll = rng.random()
    if depth == 0 or roll < 0.2:
        return rng.choice(["X", "Y", "a", "b", "0", "1", str(rng.randint(2, 9))])
    if signs and roll < 0.65:
        sign, kind = rng.choice(signs)
        if kind == "prefix":
            return "%s %s" % (sign, _tight(rng, names, signs, depth - 1))
        return "%s %s %s" % (_tight(rng, names, signs, depth - 1), sign, _tight(rng, names, signs, depth - 1))
    name, count = rng.choice(names)
    return "%s(%s)" % (name, ", ".join(_term(rng, names, signs, depth - 1) for _ in range(count)))


def _tight(rng, names, signs, depth):
    text = _term(rng, names, signs, depth)
    return "(%s)" % text if " " in text and rng.random() < 0.85 else text


def _list_term(rng):
    text = "nil"
    for _ in range(rng.randint(0, 7)):
        text = "cons(%d, %s)" % (rng.randint(0, 20), text)
    return text


def _random_rules(rng, names, signs):
    lines = []
    for k in range(rng.randint(2, 5)):
        left = _term(rng, names, signs, rng.choice([1, 1, 2]))
        if left in ("X", "Y"):
            left = "f(X, Y)"
        right = _term(rng, names, signs, rng.choice([0, 1, 1]))
        for name in "XY":
            if name not in left and rng.random() < 0.95:
                right = right.replace(name, "a")
        test = ""
        if "X" in left and rng.random() < 0.2:
            test = " when X " + rng.choice(["less 5", "not a", "is number", "is name"] + ["less Y", "not Y"] * ("Y" in left))
        lines.append("r%d: %s -> %s%s" % (k, left, right, test))
    return lines


def _terms(rng):
    signs = [] if rng.random() < 0.2 else rng.sample(_SIGNS, rng.randint(1, 5))
    levels = rng.sample(range(1, 10), len(signs))
    lines = ["operator %s %d %s" % (sign, level, kind) for (sign, kind), level in zip(signs, levels)]
    names = [("f", 2), ("g", 1), ("h", 1)]
    lines += ["rules own"] + _damage(_random_rules(rng, names, signs), rng, 0.02) + ["end", "list own"]
    lines += ["rules lists"] + _LISTS.split("\n") + ["end", "rules numbers"] + _NUMBERS.split("\n") + ["end", "limit 300"]
    lines.append("use " + rng.choice(["own", "lists numbers", "own lists numbers"]))
    for _ in range(rng.choice([12, 18, 25])):
        word = rng.choice(["reduce"] * 4 + ["trace"] * 3 + ["known"] * 3 + ["equal", "equal", "explore", "explore", "match", "match", "unify", "unify",
                          "unify", "tree", "overlaps", "usage", "strategy", "use", "rules", "limit"])
        term = _term(rng, names, signs, rng.choice([2, 3, 4]))
        if word in ("reduce", "tree"):
            lines.append("%s %s" % (word, term))
        elif word == "trace":
            lines.append("trace %d %s" % (rng.randint(1, 9), term))
        elif word == "known":
            some = rng.choice(["fib(%d)" % rng.randint(0, 7), "gcd(%d, %d)" % (rng.randint(1, 99), rng.randint(0, 99)),
                               "sort(%s)" % _list_term(rng), "size(join(%s, down(%d)))" % (_list_term(rng), rng.randint(0, 6)),
                               "turn(%s)" % _list_term(rng), "sort(down(%d))" % rng.randint(1, 6)])
            lines.append(rng.choice(["reduce ", "reduce ", "trace %d " % rng.randint(3, 12)]) + some)
        elif word == "equal":
            lines.append("equal %s, %s" % (term, _term(rng, names, signs, 2)))
        elif word == "explore":
            lines.append("explore %d %s" % (rng.randint(1, 5), term))
        elif word == "match":
            shape = _term(rng, names, signs, 2)
            whole = "".join({"X": "(%s)" % _tight(rng, names, signs, 1), "Y": "3"}.get(c, c) for c in shape)
            lines.append("match %s, %s" % (shape, whole if rng.random() < 0.8 else term))
        elif word == "unify":
            one = _term(rng, names, signs, 2)
            two = _term(rng, names, signs, 2) if rng.random() < 0.4 else one.replace("a", "Z", 1).replace("Y", "g(Z)", 1)
            lines.append("unify %s, %s" % (one, two))
        elif word == "strategy":
            lines.append("strategy " + rng.choice(["innermost", "outermost"]))
        elif word == "use":
            lines.append("use " + " ".join(rng.sample(["own", "lists", "numbers"], rng.randint(1, 3))))
        elif word == "rules":
            lines += ["rules own"] + _random_rules(rng, names, signs) + ["end", "use own"]
        elif word == "limit":
            lines.append("limit %d" % rng.choice([10, 100, 500]))
        else:
            lines.append(word)
    lines += ["overlaps", "usage"]
    return _join([_corrupt(line, rng) if line.startswith(("reduce", "tree", "match", "unify", "trace")) and rng.random() < 0.05 else line
                  for line in lines])


# ------------------------------------------------------------ waterworks
def _clock(minutes):
    return "%d:%02d:%02d" % (minutes // 1440 + 1, minutes % 1440 // 60, minutes % 60)


def _waterworks(rng):
    lines, tanks, pipes, pumps, villages, rules = [], {}, [], [], [], []
    for k in range(rng.randint(2, 4)):
        size = rng.choice([200, 500, 1000, 3000, 777])
        tanks["t%d" % k] = size
        lines.append("tank t%d %d %d" % (k, size, rng.randint(0, size)))
    names = list(tanks)
    for k in range(rng.randint(2, 4)):
        source = rng.choice(["river", "river"] + names)
        target = rng.choice([n for n in names + ["drain"] if n != source])
        pipes.append("p%d" % k)
        lines.append("pipe p%d %s %s %d" % (k, source, target, rng.randint(1, 12)))
    for k in range(rng.randint(1, 3)):
        source = rng.choice(["river"] + names)
        target = rng.choice([n for n in names if n != source])
        pumps.append("u%d" % k)
        lines.append("pump u%d %s %s %d %d" % (k, source, target, rng.randint(5, 30), rng.choice([0, 1, 5, 20])))
    for k in range(rng.randint(1, 3)):
        villages.append("v%d" % k)
        lines.append("village v%d %s %s" % (k, rng.choice(names), " ".join(str(rng.randint(0, 15)) for _ in range(4))))

    def action():
        return rng.choice(["open ", "close "]) + rng.choice(pipes) if rng.random() < 0.4 else rng.choice(["start ", "stop "]) + rng.choice(pumps)

    def condition():
        tank = rng.choice(names)
        return "%s %s %d" % (tank, rng.choice(["above", "below"]), rng.randint(0, tanks[tank]))

    def new_rule():
        rules.append("r%d" % len(rules))
        return "rule %s if %s then %s" % (rules[-1], condition(), action())

    for _ in range(rng.randint(1, 5)):
        lines.append(new_rule())
    if rng.random() < 0.7:
        lines.append("log on")
    now = 0
    for _ in range(rng.choice([15, 22, 30])):
        word = rng.choice(["run"] * 6 + ["at"] * 4 + ["until", "until", "show", "show", "show", "act", "act", "act", "fail", "fail", "plans", "chart", "chart",
                          "report", "forecast", "forecast", "reserve", "way", "rule", "drop", "log"])
        if word == "run":
            now += rng.choice([1, 5, 30, 120, 400, 700])
            lines.append("run " + _clock(now))
        elif word == "until":
            now += rng.choice([20, 100, 400])
            lines.append("until %s %s" % (condition(), _clock(now)))
        elif word == "at":
            lines.append("at %s %s" % (_clock(now + rng.randint(1, 500)), action()))
        elif word == "act":
            lines.append(action())
        elif word == "fail":
            lines.append("fail %s %s" % (rng.choice(pumps), _clock(now + rng.randint(1, 300))))
        elif word == "chart":
            lines.append("chart %s %d" % (rng.choice(names), rng.choice([1, 7, 30, 60])))
        elif word == "forecast":
            lines.append("forecast " + _clock(now + rng.choice([10, 200, 1000])))
        elif word == "reserve":
            lines.append("reserve %s %s" % (rng.choice(names), _clock(now + rng.choice([10, 60, 300]))))
        elif word == "way":
            lines.append("way " + rng.choice(villages))
        elif word == "rule":
            lines.append(new_rule())
        elif word == "drop":
            lines.append("drop " + rng.choice(rules))
        elif word == "log":
            lines.append("log " + rng.choice(["on", "off"]))
        else:
            lines.append(word)
    lines += ["run " + _clock(now + 100), "show", "plans", "report", "chart t0 20"]
    return _join(_damage(lines, rng, 0.04))


# ---------------------------------------------------------------- crates
def _map(rng, height, width, crates, walls):
    """A random map with a wall around it; crates mostly not at the wall."""
    while True:
        rows = [["X" if r in (0, height - 1) or c in (0, width - 1) or rng.random() < walls else "_" for c in range(width)] for r in range(height)]
        free = [(r, c) for r in range(height) for c in range(width) if rows[r][c] == "_"]
        inner = [(r, c) for r, c in free if "X" not in (rows[r - 1][c], rows[r][c - 1]) and "X" not in (rows[r + 1][c], rows[r][c + 1])]
        if len(inner) >= crates and len(free) > 3 * crates + 2:
            break
        width = min(width + 1, 20)
    for r, c in rng.sample(inner, crates):
        rows[r][c] = "c"
    for r, c in rng.sample(free, crates):
        rows[r][c] = "C" if rows[r][c] == "c" else "o"
    r, c = rng.choice([(r, c) for r, c in free if rows[r][c] in "_o"])
    rows[r][c] = "M" if rows[r][c] == "o" else "m"
    return ["".join(row) for row in rows]


def _crates(rng):
    lines, maps = [], {}
    for name in rng.sample(["attic", "cellar", "yard", "dock", "hall"], rng.randint(1, 3)):
        maps[name] = _map(rng, rng.randint(5, 8), rng.randint(5, 9), rng.randint(1, 3), rng.choice([0.05, 0.12, 0.2]))
        lines += ["level " + name] + maps[name] + ["end"]
    names = list(maps)

    def moves():
        return "".join(rng.choice(["", "", "2", "3"]) + rng.choice("udlr") for _ in range(rng.randint(1, 9)))

    for part in range(rng.randint(1, 3)):
        name = rng.choice(names)
        rows = maps[name]
        cells = {sign: [(r, c) for r, row in enumerate(rows, 1) for c, s in enumerate(row, 1) if s in sign] for sign in ("_o", "cC", "oCM")}
        lines += ["play " + name, "show", "solve %d" % rng.choice([6, 12, 25])]
        for _ in range(rng.choice([10, 14, 18])):
            word = rng.choice(["go"] * 6 + ["walk"] * 3 + ["push"] * 5 + ["undo", "undo", "redo", "mark", "back", "show", "show", "moves", "reach", "trail", "dead",
                              "check", "check", "bound", "solve", "solve", "try", "try", "scores", "levels"])
            if word == "go":
                lines.append("go " + moves())
            elif word == "try":
                lines.append("try %s %s" % (rng.choice(names), moves()))
            elif word == "walk":
                lines.append("walk %d %d" % rng.choice(cells["_o"]))
            elif word == "push":
                lines.append("push %d %d %d %d" % (*rng.choice(cells["cC"]), *rng.choice(cells[rng.choice(["_o", "oCM", "oCM"])])))
            elif word in ("undo", "redo"):
                lines.append("%s %d" % (word, rng.randint(1, 5)))
            elif word in ("mark", "back"):
                lines.append("%s %s" % (word, rng.choice(["one", "two"]) if rng.random() < 0.5 else "one"))
            elif word == "solve":
                lines.append("solve %d" % rng.randint(3, 20))
            else:
                lines.append(word)
    lines += ["show", "moves", "check", "bound", "scores"]
    return _join(_damage(lines, rng, 0.03))


# -------------------------------------------------------------- workshop
_PARTS = "bolt nut plate rod wire box frame motor lamp switch drill robot".split()
_BUYERS = "anna bert carla dora".split()


def _cash(rng, most):
    return "%d.%02d" % (rng.randint(0, most), rng.randint(1, 99)) if rng.random() < 0.8 else str(rng.randint(1, most + 1))


def _recipe(rng, parts, k, damage=0.0):
    others = rng.sample(parts[:k], min(k, rng.randint(1, 4)))
    body = _damage(["%d %s" % (rng.choice([1, 1, 2, 3, 4, 10]), other) for other in others], rng, damage)
    return ["recipe %s %d" % (parts[k], rng.choice([1, 1, 1, 2, 5]))] + body + ["end"]


def _workshop(rng):
    parts = [part for part in _PARTS if rng.random() < 0.75]
    parts = parts if len(parts) > 3 else _PARTS[:5]
    lines = ["part %s %d" % (part, rng.choice([0, 0, 5, 20, 50])) for part in rng.sample(parts, len(parts))]
    raw = rng.randint(2, max(2, len(parts) // 2))
    for k in range(raw, len(parts)):
        lines += _recipe(rng, parts, k, 0.02)
    sellers = rng.sample(["smith", "mill", "fair", "depot"], rng.randint(1, 4))
    for seller in sellers:
        lines.append("supplier %s %d" % (seller, rng.randint(1, 9)))
        for part in parts[:raw + 1]:
            if rng.random() < 0.75:
                lines += ["offer %s %s %d %s" % (seller, part, least, _cash(rng, most))
                          for least, most in rng.sample([(1, 6), (10, 4), (25, 3), (100, 2)], rng.randint(1, 3))]
    for part in parts[:raw]:
        if rng.random() < 0.8:
            lines.append("stock %s %d %s" % (part, rng.randint(5, 200), _cash(rng, 3)))
    day = 1
    for _ in range(rng.choice([25, 32, 40])):
        word = rng.choice(["order"] * 5 + ["day"] * 4 + ["make"] * 4 + ["build"] * 5 + ["sell"] * 6 + ["plan", "plan", "needs", "best", "stock", "stock", "scrap",
                          "list", "list", "lots", "lots", "history", "history", "orders", "tree", "used", "low", "low", "sales", "customers", "classes",
                          "cancel", "recipe", "part"])
        made, bought, part = rng.choice(parts[raw:]), rng.choice(parts[:raw]), rng.choice(parts)
        if word == "order":
            lines.append("order %s %s %d" % (rng.choice(sellers), bought, rng.choice([5, 10, 30, 60, 150])))
        elif word == "day":
            day += rng.randint(1, 8)
            lines.append("day %d" % day)
        elif word == "make":
            lines.append("make %s %d" % (made, rng.randint(1, 3)))
        elif word in ("build", "plan", "needs"):
            lines.append("%s %s %d" % (word, made, rng.randint(1, 6)))
        elif word == "sell":
            lines.append("sell %s %d %s %s" % (rng.choice([made, made, part]), rng.randint(1, 3), _cash(rng, 60), rng.choice(_BUYERS)))
        elif word == "best":
            lines.append("best %s %d" % (part, rng.choice([1, 8, 20, 90, 120])))
        elif word == "stock":
            lines.append("stock %s %d %s" % (part, rng.randint(1, 50), _cash(rng, 9)))
        elif word == "scrap":
            lines.append("scrap %s %d" % (part, rng.randint(1, 9)))
        elif word in ("lots", "history", "tree", "used"):
            lines.append("%s %s" % (word, part))
        elif word == "cancel":
            lines.append("cancel %d" % rng.randint(1, 6))
        elif word == "recipe":
            lines += _recipe(rng, parts if rng.random() < 0.6 else rng.sample(parts, len(parts)), rng.randint(raw, len(parts) - 1))
        elif word == "part":
            lines.append("part %s %d" % (part, rng.randint(0, 30)))
        else:
            lines.append(word)
    lines += ["list", "low", "sales", "customers", "classes", "orders"]
    return _join(_damage(lines, rng, 0.03))


def make(name, rng):
    return {"terms": _terms, "waterworks": _waterworks, "crates": _crates, "workshop": _workshop}[name](rng)


# ------------------------------------------------------------------- big
def _big_terms(rng):
    lines = ["operator + 4 left", "operator * 5 left", "rules peano", "zero: 0 + Y -> Y", "next: s(X) + Y -> s(X + Y)", "none: 0 * Y -> 0",
             "more: s(X) * Y -> Y + X * Y", "end", "rules lists"] + _LISTS.split("\n") + ["end", "rules numbers"] + _NUMBERS.split("\n") + ["end"]
    lines += ["limit 100000", "use lists numbers", "reduce fib(19)"]
    for _ in range(24):
        text = "nil"
        for _ in range(22):
            text = "cons(%d, %s)" % (rng.randint(0, 999), text)
        lines.append("reduce %s(%s)" % (rng.choice(["sort", "turn"]), text))
    lines += ["usage", "use peano", "strategy outermost"]
    for _ in range(12):
        a, b = rng.randint(6, 9), rng.randint(6, 9)
        lines.append("reduce %s0%s * %s0%s" % ("s(" * a, ")" * a, "s(" * b, ")" * b))
    lines += ["usage", "explore 20 s(s(0)) * s(s(0)) + s(0) * s(0)", "overlaps"]
    return _join(lines)


def _big_waterworks(rng):
    lines = ["tank t%d %d %d" % (k, 4000 + 500 * k, 2000) for k in range(6)]
    lines += ["pump u%d river t%d %d %d" % (k, k, 30 + k, 5 * k) for k in range(3)]
    lines += ["pump w%d t%d t%d %d %d" % (k, k, k + 3, 20 + k, 3) for k in range(3)]
    lines += ["pipe p%d t%d t%d %d" % (k, 5 - k, k % 3, 2 + k) for k in range(3)]
    lines += ["village v%d t%d %s" % (k, k % 6, " ".join(str(rng.randint(1, 14)) for _ in range(4))) for k in range(8)]
    for k in range(3):
        lines += ["rule a%d if t%d below 1000 then start u%d" % (k, k, k), "rule b%d if t%d above 3800 then stop u%d" % (k, k, k),
                  "rule c%d if t%d below 1500 then start w%d" % (k, k + 3, k), "rule d%d if t%d above 5000 then stop w%d" % (k, k + 3, k)]
    lines.append("log on")
    for day in range(1, 31):
        lines += ["at %d:%02d:30 %s p%d" % (day, hour, rng.choice(["open", "close"]), rng.randrange(3)) for hour in (3, 9, 15)]
        lines += ["run %d:12:00" % day, "show", "fail %s %d:%02d:00" % (rng.choice(["u0", "u1", "w1"]), day, rng.randint(13, 20))]
        lines += ["run %d:23:59" % day, "chart t%d 20" % rng.randrange(6), "report"]
    lines += ["forecast 33:00:00", "reserve t3 32:00:00", "until t4 below 5 32:00:00", "plans", "report"]
    return _join(lines)


def _big_room(rng):
    """An open room with three crates that are nine steps away from their goals, all together."""
    inner = [(r, c) for r in range(2, 7) for c in range(2, 8)]
    while True:
        spots = rng.sample(inner, 7)
        if sum(abs(spots[k][0] - spots[k + 3][0]) + abs(spots[k][1] - spots[k + 3][1]) for k in range(3)) == 9:
            break
    signs = dict(zip(spots, "cccooom"))
    return ["".join("X" if r in (0, 8) or c in (0, 9) else signs.get((r, c), "_") for c in range(10)) for r in range(9)]


def _big_crates(rng):
    lines = []
    for number in range(2):
        lines += ["level big%d" % number] + _big_room(rng) + ["end", "play big%d" % number, "dead", "bound", "solve 10", "go 2u2r2d2l", "solve 8"]
    return _join(lines + ["scores"])


def _big_workshop(rng):
    lines = ["part %s %d" % (part, rng.randint(0, 50)) for part in _PARTS]
    for k in range(4, len(_PARTS)):
        lines += _recipe(rng, _PARTS, k)
    for seller in ("smith", "mill", "fair", "depot"):
        lines.append("supplier %s %d" % (seller, rng.randint(1, 9)))
        lines += ["offer %s %s %d %d.%02d" % (seller, part, least, 9 - k, rng.randint(0, 99)) for part in _PARTS[:4] for k, least in enumerate((1, 50, 500))]
    for day in range(2, 1200):
        lines += ["order %s %s %d" % (rng.choice(["smith", "mill", "fair", "depot"]), part, rng.randint(100, 900)) for part in rng.sample(_PARTS[:4], 2)]
        lines.append("day %d" % day)
        if day % 40 == 2:
            lines += ["stock %s 99999 %s" % (part, _cash(rng, 3)) for part in _PARTS[:4] for _ in range(4)]
        lines += ["needs %s %d" % (rng.choice(_PARTS[4:]), rng.randint(1, 5)) for _ in range(2)]
        for _ in range(7):
            part = rng.choice(_PARTS[4:])
            lines += ["build %s %d" % (part, rng.randint(1, 5)),
                      "sell %s 1 %s %s" % (part, _cash(rng, 900), rng.choice(_BUYERS))]
        if day % 5 == 0:
            lines.append("customers")
        if day % 60 == 0:
            lines += ["list", "low", "classes", "sales", "customers", "orders"]
    lines += ["history robot", "history lamp"] + ["lots " + part for part in _PARTS]
    return _join(lines)


def big(name, rng):
    return {"terms": _big_terms, "waterworks": _big_waterworks, "crates": _big_crates, "workshop": _big_workshop}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
