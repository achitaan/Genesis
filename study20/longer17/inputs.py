"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("rules", "belts", "matrices", "grades")
HAND = {}

HAND["rules"] = ["""# roads and trains of a small country
fact road(aby, bex, 12), road(bex, cole, 7), road(cole, aby, 9), road(dale, ely, 30)
fact train(cole, dale), toll(bex), road(aby,bex,012)
rule link(X, Y) if road(X, Y, _)
rule link(X, Y) if road(Y, X, _)
rule link(X,Y) if train(X,Y), not toll(X)
rule reach(X, Y) if link(X, Y)
rule reach(X, Z) if reach(X, Y), link(Y, Z), X != Z
rule lonely(X) if place(X), not reach(X, _)
rule place(X) if road(X, _, _)
rule place(X) if road(_, X, _)
rule cost(X, Z, C) if road(X, Y, A), road(Y, Z, B), C is (A + B) * 10 - (A - (B - 1))
rule place(X) if place(X), not lonely(X)
never road(X, Y, L), L > 25
never road(X, X, _)
never toll(X), lonely(X)
rules
ask reach(aby, X), not toll(X)
ask cost(X, Y, C), C >= 170
ask reach(ely, aby)
ask reach(X, X)
suppose train(ely, faro), toll(cole) then reach(X, faro)
count reach(X, Y), place(Y) by X
why reach(aby, dale)
why cost(aby, cole, 183)
why cost(aby, cole, 182)
check
facts link
relations
drop rule 3
drop rule 3
forget road(dale, _, _), toll(X)
ask reach(aby, X), X > bex
fact road(aby, bex)
fact river(rhine), river(X)
ask river(X)
rule far(X, Y) if place(X), not reach(X, Y)
rule Far(X) if place(X)
ask road(X, Y, L), L < 5 +
ask road(X; Y)
rule next(X, Y) if X is Y + 1
rule count2(N) if count2(M), N is M + 1
fact count2(0)
ask count2(N), N < 3
drop rule 11
ask count2(N), N < 3
explain reach(aby, bex)
""", "", """# nothing

  # more
rules
check
relations
ask
ask rain
fact
fact rain
fact rain, rain, snow
ask rain
ask rain, not snow
ask not rain
ask snow, not hail
facts rain
facts hail
facts 5
facts if
facts
facts rain snow
rules now
drop
drop rule
drop rule 0
drop rule 10000
drop rule 1
drop never 1
drop fact 1
never rain, snow
never rain, not snow
check
relations
why rain
why hail
why rain(5)
why rain snow
why _
forget rain
forget rain
why rain
fact p(1), p(-1), p(a), p(- 5), p(-0), p(000), p(Z9)
fact p(1), p(-1), p(a), p(- 5), p(-0), p(000), p(z9)
facts p
ask p(X), X < 0
ask p(X), X >= a
ask p(X), 0 <= X, X <= a
ask p(X), a > X
ask p(X), X = -5
ask p(X), X != -5, p(Y), X = Y
ask p(X), 5 = 5, a != b, -3 < -2
ask p(X), 5 = -5
ask p(1), 5 is 5
ask X = 5
ask X is 5
ask X is 5, X is 6
ask X is 5, X is 2 + 3
ask X is 5, 5 = Y
ask p(X), Y is X + 1
ask p(X), Y is 7 / X
ask p(X), Y is 7 mod X, Z is -7 mod X, V is -7 / 2
ask X is 999999, Y is X + 1
ask X is 999999, Y is X * X / X
ask X is 999999, Y is X + 1 - 1
ask X is 999999, Y is X + -1 - X
ask X is 7 mod -2, Y is 7 / -2, Z is -7 mod 2
fact q(X)
fact q(_)
fact q()
fact q(1
fact q(1,)
fact q 1
fact q,
fact not q
fact mod
fact q(1), q(1, 2)
fact q(1, 2), p(1, 2)
ask q
fact q(1000000)
fact q(0999999)
fact q(1x)
fact _q
fact q(1_0)
fact q(1), r(!)
fact q(1), r(! )
fact q(a.b)
fact q(1000000), q(5x)
fact q(5x), q(1000000), ;
  fact   q( a ,b )
ask q(_, _)
ask q(_, _), q(X, X)
why q(_, a)
why q(a, X)
""", """fact e(a, b), e(b, c), e(c, d), e(d, b), e(x, y), n(a), n(b), n(c), n(d), n(x), n(y)
rule t(X, Y) if e(X, Y)
rule t(X, Z) if t(X, Y), t(Y, Z)
rule apart(X, Y) if n(X), n(Y), not t(X, Y), not t(Y, X), X < Y
rule n(X) if n(X), not t(X, X)
rule e(X, Y) if apart(X, Y)
rule t(X, X) if n(X), not apart(X, X)
rule self(X) if self(X)
rule odd(X) if n(X), not odd(X)
rule top(X) if n(X), not under(X)
rule under(X) if t(Y, X), top(Y)
rule under(X) if t(_, X)
ask t(X, X)
ask self(X)
count t(X, Y) by X
count t(X, Y) by Y, Y
count t(X, Y) by X, Y
count t(X, Y) by Z
count t(X, Y), not t(Y, Z) by X
count t(X, Y) by
count t(X, Y)
count t(X, Y) by x
count self(X) by X
count n(X), n(Y), X < Y, not t(X, Y) by X
why t(a, d)
why t(b, b)
why apart(a, x)
why top(a)
why under(b)
why t(a, a)
relations
suppose e(d, x) then t(a, Y)
suppose e(d, X) then t(a, Y)
suppose e(d, x), n(5) then n(X), X < a
suppose e(d) then n(X)
suppose z(d) then n(X)
suppose e(d, x) n(X)
suppose e(d, x) then
suppose then n(X)
ask t(a, Y)
rule s(X, Y) if n(X), n(Y), Z = Y
rule s(X, Z) if n(X), n(Y)
rule s(X, _) if n(X)
rule s(X, X) if not n(X)
rule s(X, X) if not n(_), n(X)
rule s(X, Y) if n(X), Y is Z + 1
rule s(X, 1) if n(X), X is X
rule s(X) if n(X), s(X, X)
rule s(X, Y)
rule s(X, Y) if
rule if n(X)
rule s(X, 1), n(X) if n(X)
rule n(X, Y) if n(X)
never n(X), t(X, X)
never zebra(X), n(X)
never n(X), not n(Y)
check
relations
drop never 2
drop never 1
drop rule 1
rules
ask t(X, Y)
why e(a, b)
forget e(_, b), e(b, X)
forget e(X, X)
forget e(_)
forget nothing(X)
forget n(X), n(_), n(a)
relations
fact n(7)
rule up(N) if n(N)
rule up(N) if up(M), M < 2001, N is M + 1
rule low(N) if up(N), not up(N, 1)
ask up(M), M > 1998, N is (M + 1) * 2 - (3 - (M - 1)) / (2 * 2) mod 7
why up(9)
fact n(1)
ask up(N), N < 3
rule up(N) if up(M), M < 2010, N is M + 1
ask up(M), M < 0
facts up
check
never up(1)
never up(0)
check
relations
count up(M) by M
suppose n(5) then up(5)
why up(3)
rules
""", """fact v(1), v(2), v(3)
rule a(X) if v(X), Y is X * 2 + 1, Y > 3, Z is (X + (1 + 1)) * (2 * 3) / (4 / 2) - (X - 1)
rule a(X) if v(X), Y is ((X)) - (-1 - 2) - -2, not b(X, Y)
rule b(X, Y) if v(X), v(Y), X + 1 = Y
rule b(X, Y) if v(X), v(Y), Y is X + 1
rule c(X) if a(X), b(_, X)
rule c(X) if v(X), v(Y), v(Z), X < Y, Y < Z
rule d if c(1), not a(9)
rule d if v(5)
rule e(X, Y, X, 5, _x) if v(X), v(Y)
rule e(X, Y, X, 5, x_) if b(X, Y), Z is X mod (Y * 2) * 3 / 1
rule twice(X) if a(X), c(X), a(X)
rules
why twice(2)
why d
why c(2)
why c(1)
why c(3)
why a(1)
why a(2)
facts e
ask e(X, Y, X, F, G)
ask d
never d, v(X), not b(X, _)
never not d
never not d, v(X)
never v(X), v(Y), b(X, Y)
check
fact c(1), b(1, 2), v(4)
relations
why d
facts b
ask v(X), v(Y), Z is X - Y, Z > 1
ask v(X), v(Y), X is Y * Y
ask 3 < X
ask X < 3
ask v(X), _ < 3
ask v(X), 3 < _
ask v(X), X is -X
ask v(X), Y is -(X)
ask v(X), Y is - 3 + X
ask v(X), Y is X 3
ask v(X), Y is (X
ask v(X), Y is x
ask v(X), X
ask v(X), X is
ask v(X), 5 is X
ask v(X), v(X) = 3
ask v(X) and v(Y)
ask v(X), not X = 5
ask v(X), mod = 5
ask v(X), Y is X mod 2, count_9 = Y
ask v(X), X<=2,X>=2
ask v(X), X=<2
ask v(X), X!2
ask v(X), v(-X)
"""]

HAND["belts"] = ["""floor 14 5
recipe toy 3 T A A B
source 1 1 east A 2 7
belt 2 1 east 4
source 1 3 east B 4 5
belt 2 3 east 2
store 4 3 east 3
belt 5 3 north 1
belt 5 2 east 1
machine 6 2 east toy
sorter 6 1 A south east
switch 7 2 south east
belt 7 3 south 2
bin 7 5
gate 8 2 east
belt 9 2 east 2
bin 11 2 T A
bin 11 2
belt 13 1 east 4
belt 12 4 east 2
belt 13 5 west 1
belt 12 5 north 1
belt 14 4 south 1
turn 14 4 west
machine 1 5 east car
turn 13 4 south
source 13 3 south C 5 9
look 7 2
show
way 1 1 A
way 1 1 T
way 6 2 T
circles
log on
run 9
show
look 6 2
look 4 3
close 8 2
close 8 2
close 7 2
halt 7 3 6
run 12
log off
show
look 7 3
look 8 2
stuck 4
until T 2 20
open 8 2
until T 9 30
until T 1 5
item 7
item 99
look 11 2
look 13 5
remove 13 5
item 9
report
turn 7 2 east
launch 5
""", """# nothing

  # more
show
report
circles
stuck 1
run 5
until A 1 1
item 1
way 1 1 A
belt 1 1 up 1
belt 1 1 east 1
belt 1 1 east
belt 1 1 west 5
bin 1 1
remove 1 1
recipe r 1 A
recipe r 1 A B
recipe r 2 A B
recipe R 2 A B
recipe s 0 A B
recipe s 1000 A B
recipe s 5 A B C D E F G H
recipe s 5 a B
recipe s
log
log no
log on
floor 61 1
floor 1 31
floor 0 1
floor 5
floor 5 4
show
report
stuck 1
circles
item 1
item 0
belt 6 1 east 1
belt 0 1 east 1
belt 100 1 east 1
belt 1 1 west 2
belt 1 1 north 2
belt 4 1 east 3
belt 5 4 south 2
belt 1 1 east 61
belt 1 1 east 3
belt 3 3 north 4
belt 4 4 north 3
belt 4 1 west 1
source 1 2 east A 0 1
source 1 2 east A 1 0
source 1 2 east A 1000 1
source 1 2 east A 1 10000
source 1 1 east A 1 1
source 1 2 east AB 1 1
source 9 9 east A 1 1
switch 1 2 east east
switch 1 1 east east
sorter 1 2 A east east
sorter 1 2 A east up
store 1 2 east 0
store 1 2 east 100
machine 1 2 east s
machine 1 1 east s
machine 1 2 east 5
bin 1 2 A b
bin 1 2 B A B
bin 2 2
look 1 2
look 2 2
look 3 2
look 9 2
turn 1 2 east
turn 3 2 east
turn 1 1 up
open 1 2
open 3 2
close 1 1
gate 5 1 west
open 5 1
close 5 1
close 5 1
show
open 5 1
halt 5 1 0
halt 5 1 10000
halt 3 2 1
halt 5 1 9999
look 5 1
remove 5 1
remove 5 1
way 1 2 A
way 1 1 A
way 3 2 A
way 1 1 a
run 0
run 10001
run 3
until A 0 5
until A 1 0
until A 1 5
show
floor 2 1
show
way 1 1 A
""", """recipe box 2 B A
recipe crate 4 C B B
recipe undo 1 A C
floor 20 8
source 2 2 east A 1 40
machine 3 2 east box
belt 4 2 east 2
machine 6 2 east crate
store 7 2 east 2
switch 8 2 north south
bin 8 1
belt 8 3 south 2
sorter 8 5 C west east
bin 7 5 C
bin 9 5
source 1 8 east A 3 20
source 3 8 west B 2 20
belt 2 8 north 3
bin 2 5 A
belt 12 2 east 3
belt 15 2 south 3
belt 15 5 west 3
belt 12 5 north 3
source 11 3 east X 1 30
source 11 4 east Y 4 3
gate 12 7 east
belt 13 7 west 1
source 12 6 south Z 1 1
machine 17 2 south undo
belt 17 3 south 1
machine 17 4 south box
belt 17 5 east 1
machine 18 5 north crate
belt 18 4 north 2
belt 18 2 west 1
source 18 1 south C 50 2
circles
way 2 2 A
way 3 2 B
way 12 2 X
way 17 2 A
way 18 1 C
way 18 1 B
way 1 8 A
way 1 8 B
way 7 5 C
show
run 10
show
look 12 7
stuck 5
run 30
show
stuck 10
report
item 30
until C 8 200
item 60
look 8 1
look 6 2
look 7 2
look 18 5
look 17 2
look 2 2
look 11 4
remove 6 2
remove 7 2
halt 8 2 3
halt 12 2 10
halt 12 2 2
remove 13 2
report
run 5
show
machine 6 2 south crate
turn 6 2 east
belt 7 2 east 1
source 13 2 north Q 5 5
run 40
show
stuck 30
report
circles
remove 7 5
until C 9999 7
item 1
item 3
item 5
item 100
""", """floor 9 7
recipe mix 5 M A B
recipe pair 1 P M A
log on
source 1 1 south A 1 20
belt 1 2 south 1
switch 1 3 east south
sorter 2 3 B north east
machine 1 4 east mix
store 2 4 east 2
source 1 5 north B 6 3
belt 3 3 east 1
belt 3 4 east 1
switch 4 3 west north
machine 4 4 east pair
sorter 5 4 P east west
bin 6 4 P
bin 4 2 A
halt 1 3 4
run 6
look 1 3
look 1 1
look 1 4
show
halt 1 4 7
run 4
look 1 4
look 4 3
show
close 2 4
halt 6 4 20
run 25
look 6 4
look 5 4
look 4 4
item 5
until P 1 100
until P 1 100
until A 99 3
log off
report
show
stuck 1
remove 4 4
item 21
item 10
item 12
run 5
report
circles
way 1 1 A
way 1 5 B
gate 3 2 south
source 3 1 south K 1 99
close 3 2
run 3
look 3 2
look 3 1
turn 3 1 north
turn 2 4 west
turn 3 2 north
show
remove 3 2
run 2
report
end
"""]

HAND["matrices"] = ["""matrix a
  2 1 -1
  -3 -1 2
  -2 1 2
end
matrix b
  8
  -11
  -3
end
matrix wide
  0 2 4 1/2
  1 1 0 3
  1 3 4 7/2
end
matrix turn
  0 -1
  1 0
end
matrix wrong
  1 2 3
  1 2/0 3 4
end
let c = a * a' - 2 * id(3)
print c
print det(a) ^ -2 + trace(a) / 3
print [1, 1/2; det(turn), -3 ^ 2]
let half = 1/2 * [1, 1; 1, 1]
print beside(half, inv(turn))
print a * turn
print inv(half)
print row(a, 4)
print a + ; 5
print det(a, b)
print 2 (3
solve a b
reduce wide
kernel wide
solve wide b
factor a
eigen half
eigen a
let first = col(a, 1)
let second = col(a, 2)
express b first second
let third = 2 * first - second / 3
express third first second
let point = [1; 2]
orbit turn point
orbit half point
traits turn
traits half
let r = id(3)
let flat = [1, 2, 3]
let long = wide'
let high = flat'
chain a wide long high flat
chain a wide'
chain b a
drop c
list
kernel half
solve a c
factor half
invert a
""", "", """# nothing

list
matrix
end
matrix det
end
matrix A b
end
matrix a
end
matrix a
 1 2 3 4 5 6 7 8 9 10 11 12 13
end
matrix a
 1 x 3 4 5 6 7 8 9 10 11 12 13
end
matrix a
 1 2
 1
end
matrix a
 1
 1
 1
 1
 1
 1
 1
 1
 1
 1
 1
 1
 1
end
matrix a
 1.5
end
matrix a
 +5
end
matrix a
 1234567890123
end
matrix a
 1/1234567890123
end
matrix a
 5/00
end
matrix a
 -0/7 004/0008
 # yes
 --1 2
end
matrix a
 -0/7 004/0008
 # yes

 123456789012 -3/999999999999
end
print a
let
let a
let a =
let a = 
let a 5 6
let A = 5
let inv = 5
let a= 5 6
let n = 5
let   n   =   n * n
print n
print
print m
print 5 5
print 5 +
print (5
print 5)
print )
print [1, 2
print [1, 2; 3]
print [1; 2, m]
print [1, a]
print []
print [1,;2]
print [[1]]
print 5'
print a''
print a^2'
print a^-1
print (a^-1)^-1
print a^m
print a^(2)
print a^2^2
print 2^100
print 2^101
print 2^-101
print 2^-100 * 2^100
print 10^39
print 10^40
print 10^-40
print (10^39 - 1) * 10
print 0^0
print 0^-1
print 0^5
print 5/0
print 5/a
print a/5
print a/0
print a/a
print 0*a
print a*0
print a+1
print 1-a
print -a
print --5
print 5--5
print 5- -5
print 2*-3
print -2^2
print 2/3/4
print 2/(3/4)
print 2-3-4
print 2-(3-4)
print 2+3*4
print id(13)
print id(0)
print id(5/2)
print id(a)
print id(6/2)
print id()
print id
print id(2, 3)
print zero(2)
print zero(2, 13)
print zero(2, 3)
print id(zero(1,2,3), det(1, 2))
print minor(a, 1, 1)
print minor(a, 1, 2)
print minor(a, 1, 3)
print minor(a, 3, 1)
print minor(minor(a, 1, 1), 1, 1)
print minor(minor(a, 1, 1), 1, 2)
print minor(5, 1, 1)
print row(a, 2)
print col(a, 2)
print col(a, a)
print row(a, 0)
print beside(a, 5)
print beside(a, id(3))
print beside(id(7), id(7))
print beside(id(6), id(6))
print below(a, id(3))
print below(a, id(2))
print below(5, m)
print det(5)
print det(row(a, 1))
print trace(row(a, 1))
print inv(row(a, 1))
print rank(row(a, 1))
print rank(5)
print sum(a)
print sum(id(4))
print sum
print 1234567890123
print 12x
print Abc
print 5 $ 3
print a_1
print _a
print 5 % 12x
print 12x % 5
print 1 -
print  * 5
print [1/2, -3; 100, 22/7]
print row(a, 1)^2
print a * id(3)
print a / m
print m / a
let m = [7]
print m * 7
print m ^ 100
drop n
drop n
drop x y
list
let a = det(a)
let z = 5
list
end
""", """let n = 5
let one = [5]
let null = zero(2, 3)
let s = [1, 2; 2, 1]
let k = [0, 3; -3, 0]
let up = [0, 1, 2; 0, 0, 3; 0, 0, 0]
let low = up'
let diag = [1, 0; 0, 0]
let st = [1/2, 1/2; 1/3, 2/3]
let stw = [1/2, 1/4, 1/4]
let sw = [0, 0, 1; 1, 0, 0; 0, 1, 0]
let v = [1; 0; -1]
let w = [1; 1]
let zv = [0; 0]
let i = id(3)
traits n
traits nobody
traits one
traits null
traits s
traits k
traits up
traits low
traits diag
traits st
traits stw
traits sw
traits i
traits v
reduce n
reduce null
reduce s
reduce up
reduce k
reduce sw
reduce st
reduce v
reduce i
solve s w
solve s v
solve s zv
solve diag w
solve diag zv
solve null zv
solve null w
solve up v
solve s s
solve n s
solve s n
solve n x
solve x n
solve stw one
kernel null
kernel s
kernel up
kernel stw
kernel n
kernel x
factor s
factor k
factor sw
factor diag
factor null
factor one
factor n
eigen s
eigen k
eigen up
eigen low
eigen diag
eigen st
eigen sw
eigen i
eigen one
eigen null
eigen x
orbit sw v
orbit s w
orbit k w
orbit s v
orbit s s
orbit null v
orbit up v
orbit diag w
orbit one one
orbit n v
orbit s n
orbit s x
let j = -1/2 * id(2)
orbit j zv
orbit j w
express s k diag
express s diag k
let s1 = [1, 0; 0, 0]
let s2 = [0, 1; 1, 0]
let s3 = [0, 0; 0, 2]
let s4 = s1 + s2
express s s1 s2 s3
express s s1 s4 s2 s3
express s k s1 null
express s x
express n s
express s n
express s s
express s
let nothing = zero(2, 2)
express nothing s k
express s nothing
let big = [997, 5; 0, 1000]
eigen big
let lots = [3, 1, 0, 0; 0, 3, 0, 0; 0, 0, 1/2, 0; 0, 0, 0, -3]
eigen lots
eigen lots 5
chain s
chain s w
chain s s s s
chain null v
chain v null
chain null i v stw null' w
chain null i i n
chain x s
chain n s
chain s null up v
list
"""]

HAND["grades"] = ["""student anna Anna Berg
student bert Bert van Dyk
student carl Carl Ito
student dora Dora Lund
course maths 10 2 Numbers and Shapes
course physics 8 9 Things that Move
course rockets 12 5 Up and Away
part maths tests 60 3 20 1
part maths essay 40 1 10 0
part physics lab 50 2 5 0
part physics exam 50 1 100 0
need physics maths C
need rockets physics B
need maths rockets C
enrol anna rockets
part rockets launch 100 1 7 0
enrol anna rockets
plan anna rockets
enrol anna maths
enrol bert maths
enrol carl maths
enrol dora maths
enrol dora maths
marks maths tests 1
  anna 18
  bert 9.5
  carl 12
  dora 21
  anna high
end
mark maths tests 2 anna 13
mark maths tests 2 bert 25
mark maths tests 2 bert 15
mark maths tests 2 bert 16
mark maths tests 4 bert 15
excuse maths tests 3 anna
missing maths
standing anna maths
sheet maths
target anna maths B
target anna maths A
target bert maths A
target bert maths D
mark maths essay 1 anna 8
mark maths essay 1 bert 6.5
target anna maths B
bonus maths 2
term spring
close maths
close maths
term spring
enrol anna physics
enrol bert physics
mark physics lab 1 anna 4.5
mark physics lab 2 anna 5
mark physics exam 1 anna 77
leave carl physics
leave carl maths
enrol bert maths
mark maths tests 1 dora 20
mark maths tests 2 dora 20
close physics
close maths
transcript anna
transcript bert
transcript dora
rank
spread maths
courses
compare maths physics
plan bert rockets
enrol anna chemistry
expel bert
""", "", """# nothing

rank
courses
student a
student A x
student a  Ann   Lee
student a Ann
student verylongname1 x
student verylongname x
course c 0 1 x
course c 31 1 x
course c 1 0 x
course c 1 501 x
course c 1 1
course c 5 1 The  Course
course c 5 1 The Course
course d 30 2 D
course e 11 2 E
transcript x
transcript a
rank 5
spread x
spread c
plan x c
plan a x
plan a c
compare c x
compare x c
compare c d
compare c c
scale
end
scale
 A 90 4
 A 80 3
 B 95 3
end
scale
 A 90 4
 B 95 3
end
scale
 A 90 4
 B 90 3
end
scale
 A 101 4
end
scale
 AA 90 4
end
scale
 A 90 4.25
end
scale
 A 90 10
end
scale
 A 90
end
scale
 A 90 9.9
end
scale x
end
scale
 A+ 95 5
 A 85.5 4
end
scale
 A+ 95 5
 A 85 4.5
 A- 75 4.0
 Z 0 0.0
end
need c d B
need c c A
need c d A-
need d e A+
need e c A
need c d A
need x c A
need c x A
need c d
need c d b
scale
 A 0 1
end
part x p 1 1 1 0
part c p 0 1 1 0
part c p 101 1 1 0
part c p 1 21 1 0
part c p 1 1 1001 0
part c p 1 1 0 0
part c p 1 1 1 20
part c p 1 1 1 1
part c p 60 2 10 1
part c q 41 1 10 0
part c q 40 1 10 0
part c p 70 2 10 1
part c p 50 2 10 1
enrol a c
enrol a d
enrol x d
enrol a x
part c p 60 2 10 1
enrol a c
part d all 100 1 1000 0
part e all 100 1 1000 0
enrol a d
enrol a e
part e all 100 3 7 2
enrol verylongname e
mark c p 1 a 5
mark c p 3 a 5
mark c z 1 a 5
mark x p 1 a 5
mark e all 1 x 5
mark e all 1 a 5
mark e all 1 verylongname 7.5
mark e all 1 verylongname 7.55
mark e all 1 verylongname 07.0
mark e all 1 verylongname 1001
mark e all 1 verylongname 7
mark e all 1 verylongname 6.5
mark e all 0 verylongname 6.5
excuse e all 1 verylongname
mark e all 1 verylongname 6
excuse e all 4 verylongname
excuse e all 2 verylongname
excuse e all 3 verylongname
missing e
missing d
missing x
target verylongname e A
target verylongname e B
target a e A
target x e A
sheet c
sheet x
sheet e
close c
close x
marks x p 1
 a 5
end
marks c z 1
 a 5
end
marks c p 9
end
marks e all 1
 a 5
 x 5
 verylongname 5 5
 verylongname
 verylongname -5
 verylongname 5
end
marks e all
end
bonus e 21
bonus x 5
bonus e 20
standing verylongname e
standing a e
part e all 100 3 7 2
leave a e
leave a x
leave x e
term
term first
term second
close e
term first
term second
term second
transcript verylongname
rank
spread e
plan a c
plan verylongname c
term open
marks e all 1
 a 5
""", """student ann Ann
student bob Bob
student cat Cat
student dan Dan
student eve Eve
course art 10 2 Art
course bio 20 3 Biology
course che 15 5 Chemistry
course dig 10 5 Digging
part art work 100 4 10 2
part bio one 33 1 3 0
part bio two 33 2 7 1
part bio three 34 1 9 0
part che lab 100 1 10 0
part dig hole 100 1 10 0
need che art B
need che bio D
need dig che D
need dig art D
enrol ann art
enrol bob art
enrol cat art
enrol dan art
enrol eve art
leave dan art
mark art work 1 ann 9
mark art work 2 ann 9
mark art work 3 ann 1
mark art work 1 bob 8.5
target bob art A
target ann art A
target ann art B
sheet art
standing cat art
leave bob art
standing cat art
enrol ann bio
enrol bob bio
enrol eve bio
enrol ann che
marks bio one 1
 ann 1
 bob 2
 eve 3
end
sheet bio
marks bio two 2
 ann 1
 bob 2
 eve 3
end
excuse bio three 1 bob
excuse bio two 1 bob
excuse bio two 2 bob
standing bob bio
sheet bio
missing bio
excuse bio one 1 bob
sheet bio
target ann bio A
enrol ann bio
enrol ann dig
target bob bio A
close bio
close art
part art work 100 1 20 0
part bio one 1 1 7 0
courses
enrol bob art
enrol bob art
sheet art
rank
transcript ann
term two
part bio one 34 1 7 0
part bio one 33 1 7 0
enrol ann art
mark art work 1 eve 17.5
mark art work 1 bob 20
bonus art 5
standing eve art
sheet art
close art
enrol ann art
term three
enrol ann bio
enrol eve bio
enrol bob bio
enrol eve che
marks bio three 1
 ann 9
 eve 8
 bob 9
end
marks bio one 1
 ann 7
 eve 6
end
marks bio two 1
 ann 5
 eve 7
end
mark art work 1 ann 12
close bio
close art
term four
enrol eve che
enrol ann che
enrol bob che
enrol ann dig
mark che lab 1 eve 6
mark che lab 1 ann 6.9
close che
term five
enrol eve dig
enrol ann dig
enrol ann bio
enrol ann che
enrol ann art
transcript ann
transcript bob
transcript eve
transcript dan
transcript cat
rank
spread art
spread bio
courses
compare art bio
compare che art
compare dig art
plan dan dig
plan ann dig
plan bob dig
plan eve dig
close dig
rank
"""]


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
    kept = ("matrix", "marks", "scale", "end", "floor")
    return [_corrupt(line, rng) if rng.random() < chance and not line.startswith(kept) else line for line in lines]


# ---------------------------------------------------------------- rules
_WHO = "ada ben cy dot eli fay gus hal".split()


def _rules(rng):
    who = _WHO[:rng.randint(4, 8)]
    lines = []
    for _ in range(rng.randint(3, 6)):
        lines.append("fact " + ", ".join("likes(%s, %s)" % (rng.choice(who), rng.choice(who)) for _ in range(rng.randint(1, 5))))
    lines += ["fact " + ", ".join("age(%s, %d)" % (w, rng.randint(1, 60)) for w in who),
              "fact " + ", ".join("node(%s)" % w for w in who)]
    pool = ["rule knows(X, Y) if likes(X, Y)", "rule knows(X, Y) if likes(Y, X), X != Y", "rule knows(X, Z) if knows(X, Y), likes(Y, Z)",
            "rule older(X, Y) if age(X, A), age(Y, B), A > B", "rule gap(X, Y, D) if older(X, Y), age(X, A), age(Y, B), D is A - B",
            "rule shy(X) if node(X), not likes(X, _)", "rule star(X) if node(X), not shy(X), not older(_, X)",
            "rule alone(X, Y) if node(X), node(Y), X < Y, not knows(X, Y), not knows(Y, X)",
            "rule oldest(X) if node(X), not older(_, X)", "rule rank(X, 1) if oldest(X)",
            "rule rank(Y, N) if rank(X, M), older(X, Y), N is M + 1, N <= %d" % rng.randint(2, 5),
            "rule half(X, H) if age(X, A), H is (A + 1) / 2 * (3 - (A mod 2))", "rule even(X) if age(X, A), 0 is A mod 2",
            "rule odd(X) if age(X, _), not even(X)", "rule pair(X, Y) if odd(X), even(Y), knows(X, Y)",
            "rule likes(X, Y) if star(X), node(Y)", "rule shy(X) if alone(X, _), alone(_, X)"]
    chosen = pool[:6] + rng.sample(pool[6:], rng.randint(5, len(pool) - 6))
    if rng.random() < 0.7:
        rng.shuffle(chosen)
    lines += chosen
    lines += rng.sample(["never likes(X, X)", "never shy(X), star(X)", "never age(X, A), A < 5", "never gap(X, Y, D), D > 50", "never not star(ada)"], rng.randint(1, 4))
    rels = [("likes", 2), ("knows", 2), ("older", 2), ("shy", 1), ("node", 1), ("star", 1), ("alone", 2), ("gap", 3), ("rank", 2), ("even", 1), ("half", 2)]

    def ground():
        rel, size = rng.choice(rels)
        args = [rng.choice(who) for _ in range(size)]
        if rel in ("gap", "half") or (rel == "rank" and size == 2):
            args[-1] = str(rng.randint(1, 5))
        return "%s(%s)" % (rel, ", ".join(args))

    def conds():
        first = rng.choice([r for r in rels if r[1] == 2])[0]
        text = "%s(%s, Y)" % (first, rng.choice(["X", "X", rng.choice(who)]))
        for _ in range(rng.randint(0, 3)):
            text += ", " + rng.choice(["node(Y)", "not likes(Y, _)", "Y != %s" % rng.choice(who), "age(Y, A)", "age(Y, B), C is B * %d - 7 mod B" % rng.randint(2, 9),
                                       "knows(Y, Z), Z > Y", "not shy(Y)", "Y >= %s" % rng.choice(who), "likes(_, Y)", "older(Z, Y), node(Z)"])
        return text

    lines += rng.choice([["rules"], ["relations"], ["rules", "relations"]])
    for _ in range(rng.randint(14, 24)):
        roll = rng.random()
        if roll < 0.3:
            lines.append("ask " + conds())
        elif roll < 0.4:
            lines.append("count %s by Y" % conds())
        elif roll < 0.6:
            lines.append("why " + ground())
        elif roll < 0.68:
            lines.append("suppose likes(%s, %s), age(zed, %d) then %s" % (rng.choice(who), rng.choice(who), rng.randint(1, 60), conds()))
        elif roll < 0.75:
            lines.append("facts " + rng.choice(rels)[0])
        elif roll < 0.8:
            lines.append("check")
        elif roll < 0.86:
            lines.append("drop rule %d" % rng.randint(1, len(chosen)))
        elif roll < 0.92:
            lines.append("forget " + rng.choice(["likes(%s, _)" % rng.choice(who), "age(X, X)", "likes(X, X)", "node(%s)" % rng.choice(who)]))
        else:
            lines.append("fact likes(%s, %s)" % (rng.choice(who), rng.choice(who)))
    lines += ["why knows(%s, %s)" % (a, b) for a, b in [rng.sample(who, 2) for _ in range(3)]] + ["check", "relations"]
    return _join(_damage(lines, rng, 0.05))


# ---------------------------------------------------------------- belts
_DIRS = ("north", "east", "south", "west")


def _belts(rng):
    width, height = rng.randint(8, 16), rng.randint(6, 10)
    lines = ["recipe one 2 D A", "recipe two %d E A B" % rng.randint(1, 6), "recipe three 4 F D A A", "floor %d %d" % (width, height)]
    lines += ["log " + rng.choice(["on", "off", "off"])]
    # lines from left to right, with machines and other things in them, and links between the rows
    rows = rng.sample(range(1, height + 1), rng.randint(3, min(5, height)))
    for y in rows:
        lines.append("source 1 %d east %s %d %d" % (y, rng.choice("AAB"), rng.randint(1, 4), rng.randint(5, 40)))
        x = 2
        while x < width:
            word = rng.choice(["belt"] * 4 + ["store", "gate", "machine", "machine", "switch", "sorter"])
            if word == "belt":
                length = min(rng.randint(1, 4), width - x)
                lines.append("belt %d %d east %d" % (x, y, length))
                x += length - 1
            elif word == "store":
                lines.append("store %d %d east %d" % (x, y, rng.randint(1, 5)))
            elif word == "gate":
                lines.append("gate %d %d east" % (x, y))
            elif word == "machine":
                lines.append("machine %d %d east %s" % (x, y, rng.choice(["one", "one", "two", "three"])))
            elif word == "switch":
                lines.append("switch %d %d %s east" % (x, y, rng.choice(["north", "south"])))
            else:
                lines.append("sorter %d %d %s east %s" % (x, y, rng.choice("ABDE"), rng.choice(["north", "south"])))
            x += 1
        lines.append("bin %d %d%s" % (width, y, rng.choice(["", "", "", " A B", " D E F"])))
    for _ in range(rng.randint(4, 10)):
        lines.append("belt %d %d %s %d" % (rng.randint(1, width), rng.randint(1, height), rng.choice(_DIRS), rng.randint(1, 3)))
    x, y = rng.randint(1, width - 1), rng.randint(1, height - 1)
    if rng.random() < 0.5:
        lines += ["remove %d %d" % (x + a, y + b) for a in (0, 1) for b in (0, 1)]
        lines += ["belt %d %d east 1" % (x, y), "belt %d %d south 1" % (x + 1, y), "belt %d %d west 1" % (x + 1, y + 1), "belt %d %d north 1" % (x, y + 1)]
    lines += ["show", "circles"]
    for _ in range(rng.randint(18, 30)):
        word = rng.choice(["run"] * 7 + ["look"] * 5 + ["show", "show", "item", "item", "item", "way", "way", "stuck", "report", "remove", "turn", "open", "close",
                          "close", "halt", "until", "circles", "belt"])
        spot = "%d %d" % (rng.randint(1, width), rng.choice(rows))
        if word == "run":
            lines.append("run %d" % rng.choice([1, 2, 3, 5, 10, 20]))
        elif word in ("look", "remove", "open", "close"):
            lines.append("%s %s" % (word, spot))
        elif word == "turn":
            lines.append("turn %s %s" % (spot, rng.choice(_DIRS)))
        elif word == "halt":
            lines.append("halt %s %d" % (spot, rng.randint(1, 15)))
        elif word == "way":
            lines.append("way %s %s" % (spot, rng.choice("ABDEF")))
        elif word == "item":
            lines.append("item %d" % rng.randint(1, 60))
        elif word == "stuck":
            lines.append("stuck %d" % rng.randint(1, 20))
        elif word == "until":
            lines.append("until %s %d %d" % (rng.choice("ABDEF"), rng.randint(1, 12), rng.randint(1, 40)))
        elif word == "belt":
            lines.append("belt %s %s 1" % (spot, rng.choice(_DIRS)))
        else:
            lines.append(word)
    lines += ["run 40", "show", "stuck 5", "report"]
    return _join(_damage(lines, rng, 0.03))


# ------------------------------------------------------------- matrices
def _entry(rng):
    roll = rng.random()
    if roll < 0.2:
        return "0"
    return str(rng.randint(-6, 6)) if roll < 0.85 else "%d/%d" % (rng.randint(-9, 9), rng.randint(1, 6))


def _matrix(name, rows):
    return ["matrix " + name] + ["  " + " ".join(row) for row in rows] + ["end"]


def _calculation(rng, depth):
    """A random EXPR whose value is a square matrix of the size n (which is a name, too)."""
    def number(level):
        if level == 0 or rng.random() < 0.35:
            return rng.choice(["2", "3", "1/2", "k", "k", "7"])
        roll = rng.random()
        if roll < 0.35:
            return "%s(%s)" % (rng.choice(["det", "trace", "rank", "sum"]), matrix(level - 1))
        if roll < 0.45:
            return "(%s) ^ %d" % (number(level - 1), rng.randint(-2, 4))
        return "(%s %s %s)" % (number(level - 1), rng.choice("+-*/"), number(level - 1))

    def matrix(level):
        if level == 0 or rng.random() < 0.15:
            return rng.choice(["a", "b", "c", "a'", "id(n)", "zero(n, n)"])
        roll = rng.random()
        if roll < 0.4:
            return "(%s %s %s)" % (matrix(level - 1), rng.choice("+-*"), matrix(level - 1))
        if roll < 0.55:
            return "%s * %s" % (number(level - 1), matrix(level - 1))
        if roll < 0.65:
            return "(%s) ^ %d" % (matrix(level - 1), rng.randint(-2, 3))
        if roll < 0.75:
            return "(%s) / %s" % (matrix(level - 1), number(level - 1))
        if roll < 0.85:
            return "-(%s)'" % matrix(level - 1)
        if roll < 0.92:
            return "minor(beside(below(%s, row(u, 1)), u'), n, 1)" % matrix(level - 1)
        return "inv(%s)" % matrix(level - 1)

    return rng.choice([matrix, matrix, number])(depth)


def _matrices(rng):
    n = rng.randint(2, 4)
    lines = ["let n = %d" % n, "let k = %d/%d" % (rng.randint(-5, 9), rng.randint(1, 4))]
    for name in "abc":
        rows = [[_entry(rng) for _ in range(n)] for _ in range(n)]
        if name == "b" and rng.random() < 0.6:
            rows[-1] = rows[0]
        if name == "c" and rng.random() < 0.6:
            rows = [[x if j >= i else "0" for j, x in enumerate(row)] for i, row in enumerate(rows)]
        lines += _matrix(name, rows)
    m = rng.randint(3, 6)
    wide = [[_entry(rng) for _ in range(m)] for _ in range(n)]
    if rng.random() < 0.5:
        wide[-1] = wide[0]
    lines += _matrix("w", wide) + _matrix("u", [["1"] * n]) + _matrix("v", [[_entry(rng)] for _ in range(n)])
    lines += _matrix("x", [[_entry(rng)] for _ in range(m)])
    lines += _matrix("p", [["1" if (i + 1) % n == j else "0" for j in range(n)] for i in range(n)])
    lines += ["let y = w * x"]
    if rng.random() < 0.3:
        lines += _matrix("a", [[_entry(rng)] * (2 + (k == 1)) for k in range(2)])
    lines += ["solve w y", "solve a v", "eigen c"]
    names = ["a", "b", "c", "w", "u", "v", "x", "p", "y"]
    for _ in range(rng.randint(18, 28)):
        roll = rng.random()
        if roll < 0.4:
            lines.append("print " + _calculation(rng, 3))
        elif roll < 0.5:
            lines.append("let %s = %s" % (rng.choice(["d", "e", "c"]), _calculation(rng, 2)))
        elif roll < 0.9:
            word = rng.choice(["reduce", "kernel", "factor", "eigen", "traits", "traits", "orbit", "express", "chain", "solve", "solve"])
            if word == "chain":
                lines.append("chain " + rng.choice(["a w x u b", "u a b w x", "w x u w x", "v u v u", "a b w v", "x u w x u p"]))
            elif word == "express":
                lines.append("express " + rng.choice(["a b c p", "v y", "y v", "a a b", "p a b c", "c b a p", "w w", "v x"]))
            elif word == "solve":
                lines.append("solve " + rng.choice(["a v", "b v", "c y", "w v", "w y", "b y", "p x"]))
            elif word == "orbit":
                lines.append("orbit " + rng.choice(["p v", "p y", "a v", "c v", "w x"]))
            else:
                lines.append("%s %s" % (word, rng.choice(names + ["a", "b", "c"])))
        elif roll < 0.95:
            lines.append("list")
        else:
            lines.append("print beside(w, %s)" % rng.choice(["a", "v", "x"]))
    lines += ["print a", "list"]
    begin = next(k for k, line in enumerate(lines) if line.startswith("solve"))
    return _join(lines[:begin] + _damage(lines[begin:], rng, 0.06))


# --------------------------------------------------------------- grades
_PEOPLE = "anna bert carla dora emil finn gina hugo ines jan".split()
_FAMILY = "Berg Costa Ito Lund Moor Novak Pires Quist".split()


def _points(rng, most):
    return "%d%s" % (rng.randint(most // 2, most - 1), rng.choice(["", "", ".5"]))


def _school(rng, courses):
    """Lines that set up courses, and what is known of their parts."""
    lines, parts = [], {}
    for k in range(courses):
        c = "c%d" % k
        lines.append("course %s %d %d Course number %d" % (c, rng.choice([5, 8, 10, 12]), rng.randint(2, 6), k))
        weights = rng.choice([[100], [40, 60], [20, 30, 50], [33, 33, 34]])
        parts[c] = []
        for title, weight in zip(rng.sample(["home", "tests", "lab", "exam", "talk"], len(weights)), weights):
            count, most = rng.choice([1, 1, 2, 3, 4]), rng.choice([5, 10, 20, 60, 100])
            parts[c].append((title, count, most))
            lines.append("part %s %s %d %d %d %d" % (c, title, weight, count, most, rng.randint(0, count - 1)))
        for other in rng.sample(range(k), min(k, rng.choice([0, 0, 1, 1, 2]))):
            lines.append("need %s c%d %s" % (c, other, rng.choice("CDD")))
    return lines, parts


def _teach(rng, c, parts, people, chance):
    """Marks of one course for one term."""
    lines = []
    for title, count, most in parts[c]:
        for k in range(1, count + 1):
            if rng.random() < 0.5:
                lines += ["marks %s %s %d" % (c, title, k)] + ["  %s %s" % (s, _points(rng, most)) for s in people if rng.random() < chance] + ["end"]
            else:
                lines += ["mark %s %s %d %s %s" % (c, title, k, s, _points(rng, most)) for s in people if rng.random() < chance]
            if rng.random() < 0.3:
                lines.append("excuse %s %s %d %s" % (c, title, k, rng.choice(people)))
    return lines


def _grades(rng):
    people, courses = rng.sample(_PEOPLE, rng.randint(3, 7)), rng.randint(2, 5)
    lines = ["student %s %s %s" % (s, s.capitalize(), rng.choice(_FAMILY)) for s in people]
    if rng.random() < 0.4:
        lines += ["scale", " A 85 4", " B+ 78 3.5", " B 70 3", " C 60 2", " D 45 1.5", " F 0 0", "end"]
    more, parts = _school(rng, courses)
    seats = {words[1]: int(words[3]) for words in map(str.split, more) if words[0] == "course"}
    lines += more
    needs = [words[1:3] for words in map(str.split, more) if words[0] == "need"]
    lines, setting_up, taken = [], _damage(lines, rng, 0.01), set()
    for t in range(rng.randint(2, 4)):
        lines += ["term t%d" % t] if t else []
        inside = {c: [] for c in parts}         # who is probably in the course
        for s in people:
            for c in sorted(parts):
                ready = all((s, b) in taken for a, b in needs if a == c)
                if rng.random() < (0.65 if ready else 0.1):
                    lines.append("enrol %s %s" % (s, c))
                    if ready and len(inside[c]) < seats[c]:
                        inside[c].append(s)
        taken.update((s, c) for c in sorted(parts) for s in inside[c])
        for c in sorted(parts):
            if inside[c]:
                lines += _teach(rng, c, parts, inside[c], 0.8)
            for _ in range(rng.randint(1, 4)):
                s = rng.choice(inside[c] if inside[c] and rng.random() < 0.9 else people)
                lines.append(rng.choice(["standing %s %s" % (s, c), "target %s %s %s" % (s, c, rng.choice("AABC")), "sheet " + c, "missing " + c, "bonus %s %d" % (c, rng.randint(0, 6)),
                                         "leave %s %s" % (s, c), "plan %s %s" % (s, c), "transcript " + s]))
        lines += ["close " + c for c in sorted(parts) if inside[c] and rng.random() < 0.95]
        lines += ["rank", "transcript " + rng.choice(people)]
    lines += ["plan %s c%d" % (rng.choice(people), courses - 1), "courses", "compare c0 c1", "spread c0", "spread c1", "transcript " + people[0]]
    return _join(setting_up + _damage(lines, rng, 0.03))


def make(name, rng):
    return {"rules": _rules, "belts": _belts, "matrices": _matrices, "grades": _grades}[name](rng)


# ------------------------------------------------------------------- big
def _big_rules(rng):
    spots = ["s%d" % k for k in range(44)]
    lines = ["fact " + ", ".join("road(%s, %s, %d)" % (spots[a], spots[a + rng.randint(1, 3)], rng.randint(1, 30)) for a in range(k, k + 5)) for k in range(0, 40, 5)]
    lines += ["fact " + ", ".join("spot(%s)" % s for s in spots)]
    lines += ["rule path(X, Y) if road(X, Y, _)", "rule path(X, Z) if path(X, Y), road(Y, Z, _)", "rule end(X) if spot(X), not road(X, _, _)",
              "rule apart(X, Y) if spot(X), spot(Y), X < Y, not path(X, Y), not path(Y, X)",
              "rule step(s0, 0)", "rule step(s0, 0) if spot(s0)", "rule step(Y, N) if step(X, M), road(X, Y, _), N is M + 1",
              "never road(X, Y, L), L > 28", "never path(X, X)", "never step(X, N), step(Y, N), X < Y, N > 20"]
    for _ in range(18):
        a, b = rng.sample(spots[:40], 2)
        lines += ["fact road(%s, %s, %d)" % (min(a, b, key=lambda s: int(s[1:])), max(a, b, key=lambda s: int(s[1:])), rng.randint(1, 30)),
                  "ask path(%s, X), end(X)" % a, "count path(X, Y) by X", "why path(%s, s4%d)" % (a, rng.randint(0, 3)), "why path(s0, s%d)" % rng.randint(20, 40),
                  "check", "count apart(X, Y) by Y", "ask step(X, N), N >= 12, not end(X)",
                  "suppose road(s3, s%d, 5) then path(%s, X), path(X, Y), end(Y)" % (rng.randint(20, 39), b)]
    lines += ["facts path", "relations", "rules", "forget road(X, _, _)", "relations"]
    return _join([line for line in lines if line != "rule step(s0, 0)"])


def _big_belts(rng):
    lines = ["recipe box 3 X A B", "recipe crate 7 Y X X C", "floor 60 30"]
    for band in range(5):
        y = band * 6 + 1
        lines += ["source 1 %d east A 2 9999" % y, "belt 2 %d east 18" % y, "source 1 %d east B 2 9999" % (y + 1), "belt 2 %d east 18" % (y + 1),
                  "machine 20 %d east box" % y, "belt 20 %d north 1" % (y + 1), "store 21 %d east 5" % y, "switch 22 %d east south" % y,
                  "belt 23 %d east 9" % y, "belt 22 %d east 10" % (y + 1), "belt 32 %d north 1" % (y + 1), "machine 32 %d east crate" % y,
                  "source 32 %d north C 5 9999" % (y + 2), "sorter 33 %d Y east south" % y, "belt 34 %d east 25" % y, "bin 59 %d" % y,
                  "source 1 %d east D %d 9999" % (y + 4, rng.randint(1, 3)), "belt 2 %d east 40" % (y + 4), "gate 42 %d east" % (y + 4),
                  "belt 43 %d east 10" % (y + 4), "bin 53 %d" % (y + 4)]
    lines += ["circles"]
    for _ in range(3):
        gate = rng.randrange(5) * 6 + 5
        lines += ["run 25", "show", "close 42 %d" % gate, "run 35", "stuck 20", "report", "open 42 %d" % gate, "way 1 %d A" % (gate - 4),
                  "halt 20 %d 25" % (gate - 4), "item %d" % rng.randint(100, 250)]
    lines += ["until Y 90 30", "show", "report"]
    return _join(lines)


def _big_matrices(rng):
    lines = []
    for turn in range(7):
        for name, rows, cols in (("a", 9, 9), ("b", 9, 9), ("w", 7, 12), ("v", 9, 1), ("x", 12, 1)):
            lines += _matrix(name, [[_entry(rng) for _ in range(cols)] for _ in range(rows)])
        lines += ["let c = a * b - b * a", "print c", "print det(a) + trace(a * b)", "print inv(a) * a", "let y = w * x", "solve w y", "kernel w", "solve a v", "reduce a",
                  "factor b", "eigen a", "let d = [%s]" % "; ".join(", ".join(str(k + 1 if k == j else rng.randint(0, 3) if j > k else 0) for j in range(9)) for k in range(9)),
                  "eigen d", "traits d", "express c a b", "let t = d / 100", "print t ^ 9", "traits a", "let z = v'", "chain a b v z a b v z d a b v"]
    lines += _matrix("p", [["1" if j == (i + 1 if i < 4 else i + 1 if 4 < i < 11 else 0 if i == 4 else 5) else "0" for j in range(12)] for i in range(12)])
    return _join(lines + ["orbit p x", "eigen p", "list"])


def _big_grades(rng):
    """Without errors, apart from those of students who lack a course."""
    people = ["%s%d" % (s, k) for s in _PEOPLE for k in range(9)]
    lines = ["student %s %s %s" % (s, s.capitalize(), rng.choice(_FAMILY)) for s in people]
    lines += ["scale", "A 80 4", "B 60 3", "C 40 2", "D 1 1", "F 0 0", "end"]
    parts = {}
    for k in range(8):
        c = "c%d" % k
        lines += ["course %s 5 %d Course number %d" % (c, 90 + k, k)]
        parts[c] = [("home", 8, 10), ("tests", 3, 60), ("exam", 1, 100)]
        lines += ["part %s home 30 8 10 2" % c, "part %s tests 30 3 60 1" % c, "part %s exam 40 1 100 0" % c]
    lines += ["need c5 c0 D", "need c6 c1 D", "need c7 c6 D", "need c7 c2 D"]
    for t in range(4):
        lines += ["term t%d" % t] if t else []
        lines += ["enrol %s c%d" % (s, k) for s in people for k in (t * 2 % 8, t * 2 % 8 + 1)] if t < 3 else ["enrol %s c%d" % (s, k) for s in people for k in (0, 5, 6)]
        for k in range(8):
            c = "c%d" % k
            if k in ((t * 2, t * 2 + 1) if t < 3 else (0, 5, 6)):
                for title, count, most in parts[c]:
                    if title == "exam":
                        lines += ["target %s %s B" % (s, c) for s in people[::3]] + ["standing %s %s" % (s, c) for s in people[::4]]
                    for n in range(1, count + 1):
                        lines += ["marks %s %s %d" % (c, title, n)] + ["  %s %s" % (s, _points(rng, most)) for s in people if rng.random() < 0.8] + ["end"]
                    lines += ["sheet " + c, "missing " + c]
                lines += ["close " + c]
        lines += ["rank", "courses"] + ["transcript " + s for s in people[::2]] + ["plan %s c7" % s for s in people]
    lines += ["compare c%d c%d" % (a, b) for a in range(7) for b in range(a + 1, 7)] + ["spread c%d" % k for k in range(7)]
    return _join(lines)


def big(name, rng):
    return {"rules": _big_rules, "belts": _big_belts, "matrices": _big_matrices, "grades": _big_grades}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
