"""Test inputs for the changed programs: CHANGE, ORDINARY, mixed(name, rng), make(name, rng) and cases()."""

import random

NAMES = ("templates", "jobs", "ciphers", "library", "rules", "belts", "matrices", "grades")
# written by hand for the changes; the first one is the example of the request
CHANGE = {}

CHANGE["templates"] = ["""data shop
  sums: [
    - 123456789
    - -5
    - 0
    - 250000
    - 7
  ]
end
template line sum mark=* note=
  {mark} {sum | money | right 14}{note}
end
template bill sums most=3
  % for s, n in sums
    % if n > most
      % call line with "0", "="
      % leave
    % end
    % join " / "
      no. {n}
      % if s = 0
        % skip
      % end
      % call line with s, "+", " euro-cents" | replace "-" " "
    % end
  % else
    none
  % end
  % call total with sums
end
template total sums
  % call line with sums | sum
end
render bill with shop.sums
render bill with shop.sums, 9
render bill
show line
show bill
calls line
calls total
calls bill
render line with 5, "a", "b", "c"
render total with 5, 6
render line with 700
template wrong a=1 b
  % leave
end
template wrong a a=1 b
end
template wrong 1=a
end
template wrong x=1
  % for a in x
    % leave now
  % else
    % leave
  % end
  % skip x
end
calls wrong
print "a-b--c" | replace "--" 7
print "abc" | replace "" "x"
print "abc" | replace 1
""",
"""template a x= y=007 z=-3 w=a=b v=[
{x}|{y + 1}
end
template b x= y=7 z=-3 w=a=b v={
{x}|{y + z}|{w}|{v | size}
end
render b
render b with "q", 1, 2, "k", 5
render b with "q", 1, 2, "k", 5, 6
render b with "q", ( 1
render b with nope.x
show b
render a
template c x=1 x
end
template c x=1 y=2 x=3
end
template c x=1 y z=2 q
end
template c In=1
end
template c not=1
end
template c =1
end
template 9=c x
end
template c x x=
  { bad
end
template c x= y= z=5 z
template c x=1 y
""",
"""data d
  l: [
    - 1
    - 2
    - 3
    - 4
  ]
  r: {
    a: 1
    b: 0
    c: 5
  }
  e: [
  ]
end
template t
  % for x in d.l
    % for y, k in d.r
      % if y > 4
        % leave
      % else
        % if y = 0
          % skip
        % end
      % end
      {x}{k}
    % end
    % if x = 3
      last {x}
      % leave
      never
    % end
    after {x}
  % else
    not here
  % end
  x is {x}, y is {y}, k is {k}
  % for x in d.l
    % for y in d.e
      no
    % else
      % if x = 2
        % skip
      % end
      % if x = 4
        % leave
      % end
      else {x}
    % end
    end of {x}
  % end
  % prefix "> "
    % for x in d.l
      % join "+"
        {x}
        % prefix "p"
          {x}
          % if x % 2
            % skip
          % end
          {x * x}
        % end
        % if x = 4
          % leave
        % end
        z
      % end
      even {x}
    % end
  % end
end
render t
show t
calls t
template u
  % skip
  % if 1
    % leave
  % end
  % for x in
    % skip
    % skip 5
  % else
    % skip
    % leave (
  % end
  % for x in d.l
  % else
    % for y in d.l
    % leave
    % else
    % leave
    % end
  % end
  %skip
  %   leave   now
  % skipper
end
template v
  % for x in d.l
    % leave
""",
"""print 0 | money
print 99999 | money
print 100000 | money
print -100000 | money
print 999999999999 | money
print -999999999999 | money | size
print 12345678 | money | split "," | last
print "5" | money
print "a.b.c" | replace "." ", "
print "aaaaa" | replace "aa" "b"
print 10203 | replace 0 "" & 1
print (10203 | replace 0 "") & 1
print "abc" | replace "b" ""
print "abc" | replace "" ""
print nothing | replace 1 2
print 1 | replace nothing 2
print 1 | replace 2 nothing
print "x" | replace "x" ("a" | pad 6000) | replace " " "  "
print "x" | replace "x"
print "x" | replace "x" "y" "z"
print "x" | replace replace replace
data replace
  replace: a
end
print "banana" | replace replace.replace ("o" | upper)
template r t
  {t | replace (t | cut 1) ("-" & "-") | upper} and {t | money}
end
show r
render r with "abba"
render r with 5000000
""",
"""template loop n=0
  % if n > 5
    % call gone with n
  % end
  % call loop with n + 1
end
render loop
calls loop
calls gone
template one a b=2 c=3
  {a}{b}{c}
end
template two
  % call one
  % if 0
    % call three
  % else
    % for x in "a" | split ""
      % call one with x, x, x
    % else
      % call two
    % end
  % end
end
render two
calls one
calls two
template two
  % call one with 1
  % call one with 1, 5
  % call one with 1, 5, "z"
  % call one with 1, 5, "z", 4
end
render two
show two
show one
template one a
  {a}
end
calls one
calls two
render two
calls
calls one two
calls One
calls none
template plain a b
end
render plain
render plain with 1
render plain with 1, 2
template deep n=1
  % call deep
end
render deep
template deep n=1 m=2
  % call deep with n + 1, m, 3
end
render deep
""",
"""data d
  many: a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a a
end
template busy
  % for a in d.many | split " "
    % for b in d.many | split " "
      % for c in d.many | split " "
        % skip
      % end
    % end
  % end
end
render busy
template quick
  % for a in d.many | split " "
    % for b in d.many | split " "
      % for c in d.many | split " "
        % leave
      % end
    % end
    % if a = "b"
      no
    % end
    {a | replace "a" "."}
    % leave
  % end
end
render quick
template inner
  % skip
  % for x in d
    % call inside
    % leave
  % end
end
template inside
  % leave
end
""",
"""data d
l: [
- 12
- word
- 100000
- 3
]
end
template cells v width=8 mark=
  {v | right width}{mark}
end
template sheet list title=List from=1 to=3
  {title | upper}:
  % for v, n in list
    % if n < from
      % skip
    % end
    % if n > to
      % leave
    % end
    % if v = "word"
      % call cells with v
      % skip
    % end
    % call cells with v | money, 14, "$"
  % else
    empty
  % end
end
render sheet with d.l
render sheet with d.l, "all", 0, 99
render sheet with d.l, "late", 4, 99
render sheet with d.none | default (d.l | cut 1)
drop d.l.2
drop d.l.2
drop d.l.2
drop d.l.1
render sheet with d.l, 5
show sheet
render sheet
"""]

CHANGE["jobs"] = ["""processors 3
policy turns
slice 2
log on
lock file
program look
  share file
  work 4
  unlock file
  work 1
end
program edit
  lock file
  work 2
  unlock file
end
program boss
  start look
  start edit
  share file
  work 3
  share file
end
listing look
start look 3
start boss 5
run 3
things
waits
start look 1
run 1
things
waits
kill 4 all
things
free 1 file
free 1 file
free 1 tape
free 9 file
run 4
start boss 2
run 1
things
kill 6 all
kill 6 all
kill 5 some
run 9
report
""",
"""processors 4
log on
lock a
lock b
program reader
 share a
 work 3
 unlock a
end
program writer
 lock a
 work 2
 unlock a
end
program late
 sleep 1
 share a
 work 2
end
start reader 1
start reader 2
start writer 3
start late 4
run 2
things
waits
kill 3
things
waits
run 1
things
start writer 5
start late 1
start writer 1
run 2
things
free 4 a
things
kill 5
things
run 12
things
start late 2
start late 2
run 3
kill 8 all
things
report
""",
"""processors 3
policy rank
lend on
lock m
lock n
box q 4 0
program low
 share m
 work 6
 unlock m
 work 1
end
program high
 lock m
 work 1
end
program mid
 work 5
end
program shy
 share n
 share m
 work 2
end
start low 1
start low 2
run 1
start high 9
run 1
start mid 5
start mid 5
start mid 4
run 1
show
waits
start shy 8
run 1
waits
things
lend off
run 2
show
lend on
processors 1
run 1
show
processors 2
freeze 1
free 1 m
things
thaw 1
run 30
waits
chart 60
report
""",
"""processors 2
log on
lock a
lock b
program share1
 share a
 share a
end
program share2
 share a
 lock a
end
program share3
 lock a
 share a
end
program share4
 share a
 unlock a
 unlock a
end
program bad
 share
 share a b
 share A
 share c
 shares a
end
program one
 share a
 work 2
 lock b
 work 1
end
program two
 share a
 lock b
 work 2
 lock a
 work 1
end
listing share4
start share1 1
start share2 1
start share3 1
start share4 1
run 1
start one 1
start two 1
run 5
waits
things
show
free 6 a
free 6 b
waits
free 5 a
free 5 a
run 5
waits
things
program cross
 lock b
 work 1
 lock a
end
start one 1
start cross 1
start one 1
run 4
waits
things
free 7 a
waits
free 9 a
waits
report
""",
"""processors 2
lock a
box b 5 2
program leaf
 share a
 get b 2
 work 9
end
program mid
 start leaf
 start leaf
 work 1
end
program top
 start mid
 start mid
 wait
end
program root
 start top
 wait
 work 3
end
start root 5
run 3
waits
things
kill 2 all
waits
things
run 1
show
kill 2 all
kill 2
kill 1 all
kill 1 all
kill 99 all
kill 1 none
kill 1 all all
kill all
kill
kill 0 all
start root 1
run 4
kill 11
kill 12
kill 10
things
kill 9 all
report
free 1 a
free 99 zz
free 1 zz
free 1
free 1 a a
free 0 a
free 1 A
""",
"""policy turns
slice 1
program p
 work 4
end
program q
 work 2
 sleep 1
 work 2
end
start p 1
start p 1
start q 1
run 5
report
processors 3
run 1
processors 1
report
freeze 1
thaw 1
policy first
run 2
policy rank
start p 9
run 20
report
""",
"""processors 5
lock a
program r
 share a
 work 5
end
program w
 lock a
 work 1
end
start r 1
start r 1
start w 1
start r 1
start w 1
start r 1
start r 1
run 1
things
waits
kill 3
things
free 1 a
things
kill 2
kill 4
kill 1
things
run 1
kill 5
things
waits
run 9
until 7 3
things
freeze 6
start r 5
run 1
freeze 8
start w 5
run 1
things
free 8 a
things
thaw 8
run 9
report
"""]

CHANGE["ciphers"] = ["""text plain Meet me at 9 near the 3 old trees, then we meet the men at the tent
wheel left EKMFLGDQVZNTOWYHXUSPAIBRCJ Q
cipher inner
  beaufort TEA
  wheels C left
end
cipher outer
  turn 04
  use inner
  use none
  shift 3
end
cipher outer
  turn 04
  use inner
  shift 3
end
lock one outer plain
print one
cipher inner
  mirror
end
cipher outer
  use outer
  use inner
end
steps outer
lock two outer plain 11 20
print plain
print two
open three outer two 11 20
same three plain
lock two outer plain 11
lock two outer plain 11 10
lock two outer plain 11 99
lock two other plain 11 10
cipher key
  beaufort LEMON
end
lock four key plain
learn plain
break four beaufort back
same back plain
break four vigenere other
text digits 1-2-3!
text digits ?!
steps nothing
list
""",
"""text a 0123456789
print a
text b route 66, no. 7!
print b
text c - ? 5
text c - ? !
count c
cipher z
 beaufort A
end
lock d z a
print d
open e z d
same a e
cipher y
 beaufort
 beaufort AB CD
 beaufort ab
 use
 use z y
 use Z
 use zz
 use y
end
steps y
steps
steps z z
steps Z
steps z
lock d y a
""",
"""text p the quick brown fox jumps over the lazy dog again and again
wheel w EKMFLGDQVZNTOWYHXUSPAIBRCJ Q
cipher all
 shift 03
 affine 05 008
 mirror
 swap HELLO
 vigenere KEY
 auto KEY
 turn 5
 rails 04
 columns ZEBRA
 square LEMON
 wheels AB w w
 beaufort ZED
end
steps all
wheel w AJDKSIRUXBLHWTMCQGZNPYFVOE E
cipher more
 use all
 wheels C w
 use all
end
cipher more
 use more
 mirror
end
steps more
lock q more p
print q
open r more q
print r
lock q more p 5 9
print q
open r more q 5 10
print r
list
""",
"""text p abcdefghijklmnopqrstuvwxyz
cipher k
 beaufort QUEEN
end
cipher s
 square KEY
end
lock a k p 1 26
print a
lock a k p 1 1
print a
lock a k p 26 26
print a
lock a k p 003 0005
print a
lock a k p 5 4
lock a k p 1 27
lock a k p 28 27
lock a k p 0 5
lock a k p 1 10000
lock a k p 1 x
lock a k p 1
lock a k p 1 2 3
lock a k
open a k p 9 8
open a k p 9 80
open a no none 9 8
open a k none 9 8
lock b s p 1 3
print b
open c s b 1 4
print c
open c s b 1 5
print c
lock p k p 2 20
print p
open p k p 2 20
print p
""",
"""text model it was the best of times it was the worst of times it was the age of wisdom it was the age of foolishness it was the epoch of belief
text plain we had everything before us we had nothing before us we were all going direct to heaven
cipher c
 beaufort DICKENS
end
lock secret c plain
break secret beaufort x
keys secret 7
learn model
break secret beaufort x
print x
break secret vigenere y
keys secret 7
text short cab
break short beaufort z
text one q
break one beaufort z
print z
break none beaufort z
break secret beaufort
break secret Beaufort z
forget
break secret beaufort x
""",
"""text t some longer text with 12 numbers and 3 more
cipher a
 shift 1
end
cipher b
 use a
 use a
 turn 3
end
cipher a
 shift 2
 use b
 use a
end
cipher a
 use a
 columns CAB
end
steps a
steps b
lock x a t
print x
open y a x
same t y
cipher a
 use b
 use nothing
end
steps a
lock x a t 10 30
open y a x 10 30
same y t
same x t
index x 5
list
"""]

CHANGE["library"] = ["""kind novel 5 1 0.50 2
kind film 2 0 1
group adult 3 100 20
book emma novel austen 9.99 1 Emma
book north film hitchcock 3 1 North by Northwest
member anna adult
member bert adult
member carl adult
weekday 7 closed
lend anna emma
lend bert north
reserve carl emma
reserve carl north
day 5
return bert north damaged
shelf
look north
day 8
account anna
return anna emma damaged
history anna
remove north 1
day 13
day 18
day 20
account carl
reserve carl emma
lend anna emma
lend bert north
reserve carl emma
reserve carl nothing
day 21
pardon carl
day 22
pardon carl
pardon carl
reserve carl emma
day 29
late
return anna emma broken
return bert north
return anna emma
kind novel 5 1 0.50
kind novel 5 1 0.50 31
shelf
money
""",
"""kind novel 3 2 1.00 3
kind film 3 0 0.55 0
group adult 5 100 50
group child 5 33 50
member anna adult
member bert child
book a novel x 5.00 2 A
book b film x 1.01 1 B
book c novel x 0.01 1 C
lend anna a
lend bert a
lend anna b
lend bert c
day 7
account anna
account bert
late
return anna a
history anna
day 8
account bert
late
return bert a damaged
return anna b damaged
return bert c damaged
history bert
history anna
shelf
money
kind novel 3 2 1.00
kind novel 3 2 1.00 1 1
kind novel 3 2 1.00 x
kind novel 3 2 1.00 31
kind novel 3 2
return anna a b c
return anna
return anna a Damaged
return anna a damaged
""",
"""kind n 4 1 0.10
group g 5 100 9
member anna g
member bert g
member carl g
member dora g
book a n x 10 1 A
book b n y 10 1 B
lend dora a
reserve anna a
reserve bert a
reserve anna b
lend dora b
reserve anna b
reserve carl b
day 2
return dora a
return dora b
day 10
account anna
account bert
account carl
reserve anna a
reserve bert zz
reserve bert b
lend anna a
reserve anna a
pardon bert
pardon dora
pardon zz
pardon
pardon anna 2
weekday 3 closed
pardon anna
pardon zz
day 11
pardon anna
account anna
reserve anna a
return anna a
lend dora a
reserve anna a
account anna
""",
"""kind n 9 1 0.10
group g 5 100 9
member anna g
member bert g
member carl g
book a n x 10 3 A
weekday 1 closed
day 2
lend anna a
lend bert a
holiday 9
return anna a damaged
look a
holiday 10
look a
copies a 1
remove a 1
remove a 9
find a
lend carl a
lend anna a
reserve bert a
return bert a damaged
reserve bert a
reserve anna a
look a
account bert
shelf
cancel bert a
reserve bert a
day 9
look a
day 10
look a
shelf
day 20
shelf
look a
late
remove a 1
copies a 1
""",
"""kind n 9 1 0.10 5
kind m 1 1 2.00 1
group g 2 50 1.00
member anna g
member bert g
book a n x 10 1 A
book b m x 10 1 B
lend anna b
day 3
lend bert a
lend anna a
account anna
kind m 1 1 2.00
account anna
late
kind m 1 1 2.00 9
account anna
late
kind m 1 1 3.33 0
return anna b
lost bert a
money
authors
day 4
lend anna b
pay anna 2
lend anna b
extend anna b
return anna b damaged
lend anna b
extend anna b
lost anna b
trail anna bert
advise anna
popular 3
day 30
look b
""",
"""kind n 2 1 0.10
group g 5 100 9
member anna g
member bert g
member carl g
book a n x 1 1 A
book b n x 1 1 B
lend anna a
lend anna b
reserve bert a
reserve bert b
reserve carl b
return anna a damaged
return anna b damaged
day 8
day 11
lend bert a
day 12
account bert
return bert a damaged
reserve carl a
day 20
account carl
reserve anna b
reserve carl a
shelf
"""]

CHANGE["rules"] = ["""fact road(aby, bex), road(aby, cole), road(bex, cole), town(aby), town(bex), town(cole), town(dale)
rule ways(X, N) if town(X), N is count road(X, _)
rule busy(X) if ways(X, N), N >= 2
rule same(X, Y) if town(X), town(Y), X < Y, ways(X, N), N is count road(Y, _)
rule road(X, Y) if town(X), town(Y), 0 is count busy(_)
rule road(X, Y) if town(X), town(Y), N is count busy(_)
rules
ask ways(X, N)
ask N is count busy(_), M is count road(_, cole)
mark
fact road(dale, aby), road(dale, bex), river(rhine)
drop rule 2
rule quiet(X) if town(X), not road(X, _)
mark
forget town(_)
facts ways
back
facts ways derived
facts road given
facts road lost
ask river(X)
why ways(dale, 2)
back
ask river(X)
relations
rule quiet(X) if town(X), N is count road(X, _), N = 0
why quiet(dale)
back
mark
keep
keep
ask town(X), town(Y), town(Z), X != Y, Y != Z
ask N is count road(X, _)
ask N is count town
ask N is many town(_)
ask N is count + 1
""",
"""fact p(1), p(2), p(3), q(1, a), q(1, b), q(2, a), count(5), r(count)
ask p(X), N is count q(X, _)
ask p(X), N is count q(X, _), N > 0
ask p(X), X is count q(X, _)
ask p(X), 2 is count q(X, _)
ask N is count count(_)
ask N is count count(5)
ask count(N)
ask r(count), count(X), count = count
ask N is count p(N)
ask N is count p(_), M is count p(N)
ask N is count zz(_)
ask N is count p
ask N is count p(_, _)
ask N is count
ask N is counts p(_)
ask N is count(p)
ask N is count (3)
ask N is count p(_) + 1
ask N is not p(_)
ask N is count q(1, a), M is N * 2
ask N is 3, N is count p(_)
ask N is 4, N is count p(_)
ask X = count, X is count p(_)
count p(X), N is count q(X, _) by N
count N is count p(_) by N
suppose p(4), q(4, a) then N is count p(_), M is count q(4, _)
fact N is count p(_)
never N is count p(_), N > 3
never p(X), N is count q(X, _), N = 0
never N is count snow
check
fact p(4), snow
check
rules
""",
"""fact edge(a, b), edge(b, c), edge(a, c), node(a), node(b), node(c)
rule path(X, Y) if edge(X, Y)
rule path(X, Z) if path(X, Y), edge(Y, Z)
rule score(X, N) if node(X), N is count path(X, _)
rule best(X) if score(X, N), M is count better(X, _), M = 0
rule better(X, Y) if score(X, N), score(Y, K), K > N
rule top(X, N, _) if score(X, N)
rule top(X, N) if score(X, N), N is count path(X, _), not better(X, _)
rule path(X, X) if top(X, _)
rule path(X, X) if node(X), 1 is count top(X, _)
rule path(X, X) if node(X), N is count top(X, _), N = 1
rule score(X, Y) if node(X), Y is count score(X, _)
relations
ask best(X)
why best(a)
why top(a, 2)
why score(c, 0)
drop rule 5
why best(a)
rule even(X) if node(X), N is count path(X, _), K is N mod 2, K = 0
facts even
facts even given
facts even derived
facts node derived
facts node given
facts node all
facts node given given
facts
facts none given
facts node Given
""",
"""back
keep
mark
mark
mark now
back 1
keep it
fact a(1)
rule b(X) if a(X)
never b(7)
mark
drop never 1
drop rule 1
forget a(_)
fact a(1, 2)
relations
back
relations
rules
check
rule c(X) if b(X)
back
relations
rules
fact a(1, 2)
rule b(X) if a(X, _)
never b(7)
rules
mark
fact a(3, 4)
rule b(X) if a(_, X)
keep
facts b
rules
back
rules
relations
back
""",
"""fact n(0)
rule n(Y) if n(X), Y is X + 1, Y < 25
ask n(X)
ask n(X), X < 20
ask n(X), X < 21
ask n(X), X < 22
suppose n(30) then n(X), X > 4
suppose n(30) then n(X), X > 10
count n(X), K is X mod 3 by K
count n(X) by X
rule big(X, Y) if n(X), n(Y)
ask big(X, Y)
mark
rule more(X, Y, Z) if big(X, Y), n(Z)
ask N is count more(_, _, _)
facts more derived
facts more given
facts nothing given
back
ask N is count big(_, _), M is count big(3, _), K is count big(_, 25)
never big(X, Y)
mark
drop never 1
never n(X), X > 2
rules
back
never n(X), X > 22
rules
check
""",
"""fact item(pen, 3), item(ink, 5), item(cap, 3)
rule same(P, N) if item(X, P), N is count item(_, P)
rule rare(X) if item(X, P), same(P, N), N < 2
mark
fact item(box, 5)
ask rare(X)
why rare(ink)
mark
forget item(ink, _)
why rare(box)
why same(3, 2)
facts same derived
back
why rare(box)
ask same(X, Y)
back
why rare(ink)
ask rare(X)
suppose item(nib, 9), item(tip, 9) then rare(X)
suppose item(nib, 9) then same(9, N), M is count rare(_)
rule all(N) if N is count item(_, _)
why all(3)
ask all(N)
forget item(_, _)
ask all(N)
why all(0)
"""]

CHANGE["belts"] = ["""recipe toy 2 T A
tunnel 1 1 east 3
floor 12 4
source 1 1 east A 1 12
belt 2 1 east 1
tunnel 3 1 east 4
machine 5 1 north toy
turn 5 1 south
belt 5 2 south 1
store 5 3 east 3 last
gate 6 3 east
store 7 3 east 1 first
bin 7 3
machine 8 1 east toy
bin 9 1
tunnel 3 4 west 3
tunnel 7 4 west 3
tunnel 4 4 north 3
belt 3 4 east 1
tunnel 2 4 north 2
belt 2 2 south 1
belt 2 3 south 1
service 8 1 2 5
service 9 1 2 5
close 6 3
way 1 1 A
circles
show
log on
run 12
log off
show
look 3 1
look 7 1
look 8 1
stuck 3
turn 7 1 east
run 20
look 8 1
remove 7 1
look 3 1
item 12
remove 5 1
belt 5 1 south 1
source 5 4 north C 1 4
turn 5 2 south
remove 5 2
belt 4 3 east 1
source 3 3 east D 1 4
run 5
look 5 3
open 6 3
run 1
look 5 3
look 6 3
stuck 2
report
""",
"""tunnel 1 1 east 2
floor 8 6
tunnel 9 1 east 2
tunnel 1 1 west 4
tunnel 2 2 north 5
tunnel 7 1 east 3
tunnel 2 5 south 2
tunnel 1 1 east 1
tunnel 1 1 east 21
tunnel 1 1 up 3
tunnel 1 1 east
tunnel 1 1 east 3
tunnel 1 1 east 3
tunnel 4 3 north 2
tunnel 4 4 north 3
tunnel 2 4 east 3
belt 2 1 east 2
show
look 1 1
look 4 1
turn 1 1 north
turn 4 1 north
open 1 1
service 1 1 2 2
service 3 6 2 2
remove 1 1
look 4 1
show
remove 5 4
show
circles
""",
"""floor 9 6
log on
source 1 1 east A 1 9
tunnel 2 1 east 5
bin 8 1
belt 4 1 south 2
run 4
show
halt 7 1 5
run 3
show
look 2 1
look 7 1
item 4
way 2 1 A
halt 2 1 3
run 4
stuck 1
remove 2 1
item 6
item 7
run 2
tunnel 2 1 south 3
tunnel 2 5 east 3
tunnel 5 6 north 4
tunnel 6 2 west 4
tunnel 6 5 north 3
way 1 1 A
circles
show
""",
"""floor 8 5
source 1 1 east A 1 6
store 2 1 east 4 last
gate 3 1 east
bin 4 1
source 1 3 east B 2 6
store 2 3 east 2
gate 3 3 east
bin 4 3
close 3 1
close 3 3
run 6
look 2 1
look 2 3
open 3 1
open 3 3
run 1
look 2 1
look 2 3
look 3 1
run 1
look 2 1
look 3 1
run 6
look 2 1
look 4 1
item 1
item 6
stuck 1
store 5 5 east 0 last
store 5 5 east 3 first
store 5 5 east 3 last last
store 5 5 east 3 last
look 5 5
turn 5 5 west
look 5 5
report
""",
"""recipe quick 1 B A
recipe slow 3 C A A
floor 10 4
log on
service 2 1 1 1
source 1 1 east A 1 30
machine 2 1 east quick
belt 3 1 east 1
bin 4 1
source 1 3 east A 1 30
machine 2 3 east slow
bin 3 3
service 2 1 1 3
service 2 3 1 4
service 3 1 1 3
service 9 1 1 3
service 11 1 1 3
service 2 1 0 3
service 2 1 3 1000
service 2 1 3
look 2 1
report
run 8
look 2 1
look 2 3
run 1
service 2 1 2 2
look 2 1
run 6
halt 2 1 1
run 3
look 2 1
look 2 3
stuck 1
report
remove 2 1
machine 2 1 east quick
look 2 1
report
""",
"""floor 7 5
source 7 1 west A 3 9
belt 6 1 west 3
source 7 3 west B 2 9
belt 6 3 west 4
run 20
stuck 1
stuck 12
stuck 25
remove 5 3
run 4
stuck 2
belt 5 3 south 1
tunnel 5 4 west 3
bin 1 4 B
run 9
stuck 2
until B 4 30
show
report
"""]

CHANGE["matrices"] = ["""undo
matrix a
  1 2 3
  4 5/3 6
  7 8 -10/7
end
let n = 2
print a[n, n]
print a'[3, 1] ^ 2 - part(a, 2, 1, 2, 2)[1, 2]
print a[n + 2, 1]
print n[1, 1]
print a[1, 2, 3]
print a ^ 2[1, 1]
print part(a, 2, 2, 2, 3)
digits 2
print part(a, 2, 1, 2, 3)
print [-1/8, 1/8; -1/999, 5]
reduce a
list
digits 0
print -5/2
digits 10
let b = a'
let b = a[1, 1]
drop a b a
drop a c
drop n a b
list
undo
digits off
print a
undo
undo
let part = 5
let p = [0, 0, 1; 1, 0, 0; 0, 1, 0]
traits p
let i = id(1)
traits i
undo
undo
undo
undo
undo
""",
"""matrix a
 1 2 3
 4 5 6
end
print a[1, 1]
print a[2, 3]
print a[2,3]'
print a'[3, 2]
print a[3, 1]
print a[1, 4]
print a[0, 1]
print a[1, -1]
print a[1/2, 1]
print a[1, a]
print a[a, 9]
print a[1, 9 / 0]
print b[1, 9]
print 5[1, 1]
print (a * a')[2, 2] ^ 2
print -a[1, 2] ^ 2
print 2 * a[1, 2] ^ -1
print [1, 2; 3, 4][2, 1]
print [a[1, 1], a[2, 2]; 7, a[a[1, 1], a[1, 2]]]
print a[1, 1][1, 1]
print a[1]
print a[1; 2]
print a[1, 2
print a[
print a[1, 2]]
print a[1, det(a, a)]
print a[part(a, 1), rank()]
print a[part(a, 1), 1]
print id(3)[3, 3] + a[1, 3]
print a ^ 2'
let a = a[2, 2]
print a
""",
"""matrix a
 1 2 3 4
 5 6 7 8
 9 10 11 12
end
print part(a, 1, 1, 3, 4)
print part(a, 2, 3, 2, 2)
print part(a, 3, 4, 1, 1)
print part(a, 4, 1, 1, 1)
print part(a, 1, 5, 1, 1)
print part(a, 2, 1, 3, 1)
print part(a, 1, 2, 1, 4)
print part(a, 1, 2, 0, 1)
print part(a, 1, 2, 1, 1/2)
print part(5, 1, 2, 1, 1)
print part(a, a, 2, 1, 1)
print part(a, 1, 2, 1, a)
print part(a, 1, 2, 1)
print part
print part(a, 1, 2, 1, 1
print part[1, 1]
let part = 5
matrix part
 1
end
drop part
digits 1
print part(a, 1, 1, 2, 2) / 3
print part(a, 1, 1, 2, 2)[2, 1] / 16
""",
"""matrix m
 1/3 -1/3
 2/7 1000
end
digits 3
print m
print 1/2000
print -1/2000
print -1/2001
print 0
factor m
reduce m
solve m m
kernel m
eigen m
let v = col(m, 1)
solve m v
let k = 22/7
list
express m m
digits 0
print m
print 1/2
print -1/2
print -49/100
digits 9
print k
digits off
print k
reduce m
digits
digits 1 2
digits x
digits -1
digits 10
digits 007
print k
det m
""",
"""undo
let a = 1
let b = 2
let a = a + b
let a = c
let a = 1 / 0
matrix a
 1 2
 3
end
matrix a
 1 2
end
undo
undo
undo
undo
undo
let a = id(2)
let b = 7/2
let c = a
let c = a
drop c b a
undo
drop a a
drop a z a
drop z
drop
drop A
drop a b c d e f g h i j k l m n o p q r s t u
undo
undo
undo
list
undo 1
drop a b
list
let a = 5
undo
undo
undo
undo
list
""",
"""let p = [0, 1; 1, 0]
traits p
let q = [1, 0; 1, 0]
traits q
let r = [1, 1; 0, 0]
traits r
let s = [0, 1, 0]
traits s
let t = [0, -1; 1, 0]
traits t
let u = [1/2, 1/2; 1/2, 1/2]
traits u
let w = [2, -1; 1, 0]
traits w
let z = below(row(id(4), 3), below(row(id(4), 1), below(row(id(4), 4), row(id(4), 2))))
traits z
let o = id(1)
traits o
undo
traits o
undo
undo
traits w
traits z
"""]

CHANGE["grades"] = ["""student anna Anna Berg
student bert Bert van Dyk
student carl Carl Ito
student dora Dora Lund
course maths 10 2 Numbers and Shapes
course art 8 2 Colours
course music 25 1 Sounds
course sport 15 9 Running
part maths tests 60 3 20 1
part maths essay 40 1 10 0
part art works 100 2 10 0
part music songs 100 1 10 0
part sport runs 100 1 10 0
late maths 20
enrol anna maths
enrol bert maths
enrol carl maths
enrol dora maths
enrol anna art
enrol bert art
marks maths tests 1
  anna 15 late
  bert 16
  carl 12 late
  bert 16 late
  anna 15 soon
end
mark maths tests 2 anna 11
mark maths tests 2 bert 18
mark maths essay 1 bert 9 late
mark maths essay 1 bert 9
standing anna maths
sheet maths total
sheet maths name
enrol carl music
enrol carl sport
change carl maths art
change anna maths maths
change anna maths music
change anna maths sport
need maths art B
leave bert maths
late maths 101
late chess 5
close music
close art
term second
enrol anna art
close art
term third
enrol anna art
close sport
close art
term fourth
enrol anna art
enrol bert maths
""",
"""student anna Anna Berg
student bert Bert van Dyk
course maths 10 5 Numbers
part maths tests 60 3 20 1
part maths essay 40 2 10 0
enrol anna maths
enrol bert maths
mark maths tests 1 anna 20 late
mark maths tests 2 anna 15
mark maths tests 3 anna 15.5 late
standing anna maths
late maths 25
standing anna maths
late maths 50
standing anna maths
late maths 100
standing anna maths
target anna maths B
late maths 10
target anna maths B
target anna maths A
mark maths tests 1 anna 20 late
mark maths tests 1 anna 20
mark maths tests 1 anna 20
mark maths tests 1 anna 19 late
mark maths tests 1 anna 18.0 late
excuse maths tests 1 anna
standing anna maths
mark maths tests 1 anna 3 late
mark maths tests 1 anna 21 late
mark maths tests 1 anna 3 Late
mark maths tests 1 anna 3 late late
mark maths tests 1 anna late
marks maths essay 1
 anna 5 late
 bert 5
 bert 5 late
 bert 6 late
 bert 5 5
 bert 5 late late
 carl 5 late
 bert 11 late
end
missing maths
sheet maths
sheet maths total
bonus maths 3
close maths
enrol anna maths
mark maths essay 1 anna 10 late
standing anna maths
late maths 0
standing anna maths
late maths 101
late maths x
late maths
late art 5
""",
"""student a A
student b B
student c C
student d D
student e E
course x 20 1 X
course y 15 1 Y
course z 10 2 Z
part x p 100 1 10 0
part y p 100 1 10 0
part z p 100 1 10 0
enrol a x
enrol b x
enrol c x
enrol d x
enrol b y
enrol b z
enrol c z
sheet x
leave a x
need x z C
leave b x
enrol e y
mark z p 1 c 8
close z
leave c x
close x
close y
term two
sheet x
enrol a z
enrol b z
enrol c z
enrol d z
mark z p 1 b 9
close z
need z y A
term three
term four
sheet z
enrol e x
course w 30 2 W
part w p 100 1 10 0
enrol b w
enrol b x
""",
"""student a A
student b B
student c C
course x 20 1 X
course y 25 1 Y
course z 30 2 Z
course v 5 2 V
part x p 100 1 10 0
part y p 100 1 10 0
part z p 100 1 10 0
enrol a x
enrol b x
enrol c x
change a x y
sheet x
sheet y
change a x y
change b x y
change c x y
change d x y
change a q y
change a y q
change a y y
change b y y
change a y
change a y v
change a y v v
change b x z
change b z x
change c x z
enrol b v
part v p 100 1 10 0
enrol b v
change b z y
enrol b x
change b v x
change b v z
enrol a v
change a v y
mark y p 1 a 3
change a y v
sheet v
sheet y
change a v y
standing a y
need z y A
change a y z
close y
close z
close x
""",
"""student a A
student b B
student c C
course x 5 1 X
course y 5 3 Y
part x p 100 1 10 0
part y p 100 1 10 0
enrol a x
mark x p 1 a 5
close x
enrol a x
close x
enrol a x
excuse x p 1 a
close x
enrol a x
mark x p 1 a 9
enrol a x
close x
enrol a x
enrol a y
change a y x
need x y A
enrol a x
transcript a
enrol b y
mark y p 1 b 10
enrol c y
sheet y total
close y
enrol b x
enrol c x
spread x
courses
""",
"""student anna A
student bert B
student carl C
student dora D
student emil E
course x 5 9 X
part x home 50 2 10 0
part x exam 50 1 100 0
sheet x total
enrol carl x
enrol anna x
enrol emil x
enrol dora x
enrol bert x
sheet x total
mark x home 1 anna 7
mark x home 1 bert 7
mark x home 1 dora 10 late
mark x exam 1 emil 0
sheet x
sheet x total
late x 30
sheet x total
late x 40
sheet x total
sheet x totals
sheet x total x
sheet q total
excuse x home 2 carl
missing x
target dora x A
close x
"""]

# inputs of the time before the changes, and the numbers of the random ones
ORDINARY = {}

ORDINARY["templates"] = ("""# nothing

  # more
print
print 5
print nope
print nope.a
print nope["a"][7]
set
set a
set A b
set a..b c
set a. b
set and 5
set a.0 5
set a.10000 5
set a.b 5
set a 5
set a 007
print a
set a -0
print a
set a -12
print a
set a.b 5
drop b
drop a.b
drop a
drop a
data
data d e
data and
end
data d
 k:text
 k2 :text
end
data d
 k: 1
 k: 2
end
data d
 in: 1
end
data d
 k:text with   spaces and "quotes"
 k2:
 k3:[
  -5
  - 
  -[
  ]
  - {
    x: -3
    y: 1000000000000
    z: 999999999999
  }
  -[
   - a
  ]
  ]
 k4: {
 }
end
print d
print d.k3 | size
drop d.k3.4.y
drop d.k3.3
drop d.k3.9
drop d.k3.x
drop d.k5
drop d.k3.3.x.y
print d
set d.k4.new a  b   c  
set d.k3.6 no
set d.k3.5 yes
set d.k3.05 yes again
set d.k3.07 no
set d.k3.4.7 no
print d
data d
 k: [
   }
 ]
end
data d
 k: [
 - {
end
data d
 - a
end
data e
end
print e
template
template T
end
template t p p
{a
end
template t
end
render t
render t with
render t with 5
render t 5
render t 5 6
render u
render with
render t with 5 +
render t with 5, 6 7
render t with 5, 1/0
show u
show t
show
show t t
end
template open
""", (8, 9, 12, 15, 20))

ORDINARY["jobs"] = ("""""", (7, 8, 10, 12, 15, 9))

ORDINARY["ciphers"] = ("""""", (7, 10, 12, 13, 18, 8))

ORDINARY["library"] = ("""""", (7, 9, 12, 15, 18))

ORDINARY["rules"] = ("""""", (6, 8, 13, 15, 21, 10))

ORDINARY["belts"] = ("""# nothing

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
""", (5, 16, 19, 21, 7))

ORDINARY["matrices"] = ("""# nothing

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
""", (6, 8, 12, 14, 17, 11))

ORDINARY["grades"] = ("""""", (8, 10, 12, 16, 18, 5))


# ------------------------------------------------ random inputs of the time before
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
    kept = ("data", "template", "program", "cipher", "words", "end")
    return [_corrupt(line, rng) if rng.random() < chance and not line.startswith(kept) else line for line in lines]


# ------------------------------------------------------------- templates
_WHAT = "apple bread candle door engine flag glass hammer".split()


def _data(rng):
    """Lines for a record with the keys that _expression uses."""
    lines = ["data d", "n: %d" % rng.randint(-9, 99), "t: " + " ".join(rng.sample(_WHAT, 2)), "l: ["]
    lines += ["- %s" % rng.choice([rng.randint(0, 99), rng.choice(_WHAT)]) for _ in range(rng.randint(0, 5))] + ["]", "s: ["]
    for _ in range(rng.randint(1, 6)):
        lines += ["- {", "what: " + rng.choice(_WHAT), "price: %d" % rng.randint(1, 900)]
        lines += ["kind: " + rng.choice(["old", "new", "odd"])] if rng.random() < 0.9 else []
        lines.append("}")
    return lines + ["]", "r: {", "a: %d" % rng.randint(0, 9), "b: x y", "}", "end"]


def _expression(rng, depth, names):
    """A random expression; most of them have values of fitting kinds."""
    def number(level):
        roll = rng.random()
        if level == 0 or roll < 0.3:
            return rng.choice(["d.n", "d.r.a", str(rng.randint(0, 20)), "(d.l | size)", "(d.s | pick \"price\" | sum)", "d.s[1].price", "d.n"])
        if roll < 0.7:
            return "%s %s %s" % (tight(number, level), rng.choice("++-**/%"), tight(number, level))
        if roll < 0.8:
            return "-" + tight(number, level)
        return "%s %s %s" % (tight(number, level), rng.choice(["=", "!=", "<", "<=", ">", ">="]), tight(number, level))

    def text(level):
        roll = rng.random()
        if level == 0 or roll < 0.3:
            return rng.choice(["d.t", "d.r.b", '"a b"', '"x"', "d.s[2].what", "(d.l | first)"] + names)
        if roll < 0.55:
            return "%s & %s" % (tight(text, level), tight(rng.choice([text, number]), level))
        return "%s | %s" % (text(level - 1), rng.choice(["upper", "lower", "cut %d" % rng.randint(0, 9), "pad 9", "right 12", "split \" \" | last"]))

    def tight(maker, level):
        inner = maker(level - 1)
        return "(%s)" % inner if " " in inner and rng.random() < 0.75 else inner

    roll = rng.random()
    if roll < 0.45:
        return number(depth)
    if roll < 0.8:
        return text(depth)
    if roll < 0.9:
        return "%s %s %s" % (tight(number, depth), rng.choice(["and", "or", "and not"]), tight(text, depth))
    return rng.choice(["d.l", "d.r", "d.s", "d"] + names) + rng.choice(["", "[1]", ".a", " | size", " | keys", " | sort", " | max", ' | join "+"', ' | by "price"'])


def _body(rng, depth, names):
    """Lines of a template."""
    lines = []
    for _ in range(rng.randint(1, 4)):
        roll = rng.random()
        if depth == 0 or roll < 0.45:
            lines.append(rng.choice(["{%s}", "so {%s} it is", "{{{%s}}}", "{%s}{p}"]) % _expression(rng, 2, names))
        elif roll < 0.55:
            lines.append("% let v = " + _expression(rng, 2, names))
        elif roll < 0.75:
            head = rng.choice(["x in d.l", "x, i in d.l", "x, i in d.r", 'g in d.s | group "kind"', 'x in d.s | by "price" | pick "what"',
                               'x in d.s | where "kind" "old" | pick "what"'])
            inner = _body(rng, depth - 1, names + ["g.items | size" if head[0] == "g" else "x"])
            lines += ["% for " + head] + inner + (["% else", "nobody"] if rng.random() < 0.3 else []) + ["% end"]
        elif roll < 0.88:
            lines += ["% if " + _expression(rng, 2, names)] + _body(rng, depth - 1, names)
            lines += (["% else"] + _body(rng, depth - 1, names) if rng.random() < 0.5 else []) + ["% end"]
        elif roll < 0.95:
            lines += ["% " + rng.choice(['join ", "', 'prefix "| "', "prefix d.n", "join d.r.b"])] + _body(rng, depth - 1, names) + ["% end"]
        else:
            lines.append("%% call small with %s" % _expression(rng, 1, names))
    return lines


def _templates(rng):
    lines = _damage(_data(rng), rng, 0.01) + ["template small p", "-> {p}", "end"]
    for _ in range(rng.randint(2, 4)):
        for k in range(rng.randint(1, 3)):
            lines += ["template t%d p" % k] + _damage(_body(rng, 3, ["p"]), rng, 0.02) + ["end"]
        for _ in range(rng.randint(3, 6)):
            lines.append("render t%d with %s" % (rng.randint(0, 1), _expression(rng, 1, [])))
        lines.append("show t0")
        for _ in range(rng.randint(3, 8)):
            lines.append("print " + _expression(rng, 3, []))
        if rng.random() < 0.5:
            lines += _data(rng)
        for _ in range(3):
            path = rng.choice(["n", "l.1", "l.3", "r.a", "r.c", "s.1", "s.1.kind", "s.2.what"])
            lines.append(rng.choice(["drop d.%s" % path, "set d.%s %s" % (path, rng.choice(["5", "word", "-12"]))]))
        lines.append("print d")
    return _join([_corrupt(line, rng) if line.startswith(("print", "render")) and rng.random() < 0.06 else line for line in lines])


# ------------------------------------------------------------------ jobs
def _steps(rng, programs, depth=2):
    lines = []
    for _ in range(rng.randint(2, 4)):
        word = rng.choice(["work"] * 5 + ["sleep", "sleep", "lock", "lock", "lock", "get", "put", "put", "start", "wait", "rank", "repeat", "repeat"])
        if word in ("work", "sleep"):
            lines.append("%s %d" % (word, rng.randint(1, 6)))
        elif word == "lock":
            title = rng.choice("abc")
            lines += ["lock " + title, "work %d" % rng.randint(1, 3)] + ([] if rng.random() < 0.15 else ["unlock " + title])
        elif word in ("get", "put"):
            lines.append("%s %s %d" % (word, rng.choice(["x", "y"]), rng.randint(1, 4)))
        elif word == "start":
            if programs:
                lines.append("start " + rng.choice(programs))
        elif word == "rank":
            lines.append("rank %d" % rng.randint(1, 9))
        elif word == "repeat":
            if depth:
                lines += ["repeat %d" % rng.randint(1, 4)] + _steps(rng, [], depth - 1) + ["again"]
        else:
            lines.append(word)
    return lines or ["work 1"]


def _jobs(rng):
    lines = ["processors %d" % rng.randint(1, 4), "policy " + rng.choice(["first", "turns", "rank"]), "slice %d" % rng.randint(1, 5),
             "lend " + rng.choice(["on", "off"]), "log " + rng.choice(["on", "on", "off"])]
    lines += ["lock a", "lock b", "lock c", "box x 5 %d" % rng.randint(0, 5), "box y 9 %d" % rng.randint(0, 9)]
    programs, time, jobs = [], 0, 0
    for k in range(rng.randint(3, 5)):
        lines += ["program p%d" % k] + _damage(_steps(rng, programs), rng, 0.01) + ["end"]
        programs.append("p%d" % k)
    lines += ["listing " + rng.choice(programs)]
    for _ in range(rng.choice([18, 25, 32])):
        word = rng.choice(["start"] * 6 + ["run"] * 7 + ["later", "later", "until", "show", "show", "show", "chart", "chart", "waits", "waits", "things",
                          "things", "kill", "kill", "freeze", "freeze", "thaw", "thaw", "processors", "policy", "slice", "lend", "report"])
        if word == "start":
            jobs += 1
            lines.append("start %s %d" % (rng.choice(programs), rng.randint(1, 9)))
        elif word == "run":
            ticks = rng.choice([1, 2, 3, 5, 10, 20])
            time += ticks
            lines.append("run %d" % ticks)
        elif word == "later":
            jobs += 1
            lines.append("later %d %s %d" % (time + rng.randint(0, 20), rng.choice(programs), rng.randint(1, 9)))
        elif word == "until":
            lines.append("until %d %d" % (rng.randint(1, jobs + 1), rng.randint(1, 20)))
        elif word in ("kill", "freeze", "thaw"):
            lines.append("%s %d" % (word, rng.randint(1, jobs + 1)))
        elif word == "chart":
            lines.append("chart %d" % rng.choice([5, 20, 60]))
        elif word == "processors":
            lines.append("processors %d" % rng.randint(1, 4))
        elif word == "policy":
            lines.append("policy " + rng.choice(["first", "turns", "rank"]))
        elif word == "slice":
            lines.append("slice %d" % rng.randint(1, 5))
        elif word == "lend":
            lines.append("lend " + rng.choice(["on", "off"]))
        else:
            lines.append(word)
    lines += ["run 30", "show", "waits", "things", "chart 60", "report"]
    return _join(_damage(lines, rng, 0.03))


# --------------------------------------------------------------- ciphers
_SPEECH = ("the of and to in a is that it was for on are with as his they be at one have this from or had by hot but some what there we can out other "
           "were all your when up use word how said an each she which do their time if will way about many then them would write like so these her long "
           "make thing see him two has look more day could go come did my sound no most number who over know water than call first people may down side "
           "been now find any new work part take get place made live where after back little only round man year came show every good me give our under").split()


def _speech(rng, count):
    """Words that come in a more or less natural mixture."""
    return " ".join(_SPEECH[int(len(_SPEECH) * rng.random() ** 2)] for _ in range(count))


def _key(rng, least=2, most=8):
    return "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(rng.randint(least, most)))


def _step(rng):
    word = rng.choice(["shift", "affine", "mirror", "swap", "vigenere", "auto", "turn", "rails", "columns", "square", "wheels"])
    if word == "affine":
        return "affine %d %d" % (rng.choice([1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25]), rng.randint(0, 25))
    if word == "wheels":
        count = rng.randint(1, 4)
        return "wheels %s %s" % (_key(rng, count, count), " ".join(rng.choice(["w0", "w1", "w2"]) for _ in range(count)))
    if word in ("shift", "turn", "rails"):
        return "%s %d" % (word, rng.randint(2, 20))
    return word if word == "mirror" else "%s %s" % (word, _key(rng))


def _ciphers(rng):
    lines = []
    for k in range(3):
        order = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        rng.shuffle(order)
        lines.append("wheel w%d %s %s" % (k, "".join(order), rng.choice("ABCXYZ")))
    lines += ["text model " + _speech(rng, 80), "learn model"] * rng.randint(1, 3)
    for k in range(rng.randint(3, 6)):
        lines += ["text p " + _speech(rng, rng.choice([5, 12, 40, 80])), "cipher c%d" % k]
        lines += _damage([_step(rng) for _ in range(rng.randint(1, 4))], rng, 0.03)
        lines += ["end", "lock s c%d p" % k, "print s", "open o c%d s" % k, "same o p"]
        for word in rng.sample(["count s", "index s %d" % rng.randint(1, 20), "repeats s 3", "slide p s", "keys s %d" % rng.randint(1, 9), "same s p"], 3):
            lines.append(word)
    for _ in range(rng.randint(3, 6)):
        kind = rng.choice(["shift", "affine", "rails", "turn", "columns", "vigenere", "swap"])
        step = {"shift": "shift %d" % rng.randint(0, 25), "affine": "affine 11 %d" % rng.randint(0, 25), "rails": "rails %d" % rng.randint(2, 12),
                "turn": "turn %d" % rng.randint(2, 12), "columns": "columns " + _key(rng, 2, 5)}.get(kind, "%s %s" % (kind, _key(rng, 3, 6)))
        lines += ["text p " + _speech(rng, rng.choice([20, 60, 85])), "cipher x", step, "end", "lock s x p"]
        lines += ["break s %s o" % kind, "same o p"] + (["repeats s 3", "index s 12"] if kind == "vigenere" else [])
    known = rng.sample(_SPEECH, 50)
    lines += ["words"] + [" ".join(known[k:k + 10]).upper() for k in range(0, 50, 10)] + ["end"]
    for _ in range(rng.randint(2, 5)):
        secret = dict(zip("abcdefghijklmnopqrstuvwxyz", rng.sample("ABCDEFGHIJKLMNOPQRSTUVWXYZ", 26)))
        chosen = rng.sample(sorted(known, key=len)[20:], rng.randint(2, 4))
        lines.append("fit " + " ".join("".join(secret[c] for c in word) for word in chosen))
    lines.append("list")
    return _join(_damage(lines, rng, 0.02))


# --------------------------------------------------------------- library
_PEOPLE = "anna bert carla dora emil finn gina hugo".split()
_NOUNS = "River Garden Winter House Stone Letter Island Forest Mirror Clock".split()


def _amount(rng, most):
    return "%d.%02d" % (rng.randint(0, most), rng.randint(1, 99)) if rng.random() < 0.7 else str(rng.randint(1, most + 1))


def _stock(rng, books, people):
    lines = ["kind novel %d %d 0.%02d" % (rng.randint(5, 20), rng.randint(0, 2), rng.randint(5, 60)), "kind guide 7 1 0.35", "kind film 2 1 1"]
    lines += ["group adult %d 100 %s" % (rng.randint(2, 6), _amount(rng, 9)), "group pupil %d %d %s" % (rng.randint(1, 4), rng.randint(20, 80), _amount(rng, 5))]
    for k in range(books):
        title = "%s %s %s" % (rng.choice(["The", "A", "My"]), rng.choice(_NOUNS), rng.choice(["of the ", "and the ", "without "]) + rng.choice(_NOUNS))
        lines.append("book b%d %s %s %s %d %s" % (k, rng.choice(["novel", "novel", "guide", "film"]), rng.choice(["mann", "woolf", "lem", "shaw", "eco"]),
                                                  _amount(rng, 30), rng.choice([1, 1, 1, 2, 3]), title))
    return lines + ["member %s %s" % (who, rng.choice(["adult", "adult", "pupil"])) for who in people]


def _desk(rng, books, people, open_loans):
    """One command at the desk; open_loans has the loans that may be there."""
    word = rng.choice(["lend"] * 6 + ["return"] * 5 + ["extend"] * 2 + ["reserve"] * 3 + ["cancel", "pay", "pay"] + ["lost"] * (rng.random() < 0.3))
    who, what = rng.choice(people), "b%d" % rng.randrange(books)
    if word in ("return", "extend", "lost") and open_loans and rng.random() < 0.9:
        spot = rng.randrange(len(open_loans))
        who, what = open_loans[spot] if word == "extend" else open_loans.pop(spot)
    if word == "lend":
        open_loans.append((who, what))
    return "pay %s %s" % (who, _amount(rng, 3)) if word == "pay" else "%s %s %s" % (word, who, what)


def _library(rng):
    books, people = rng.randint(4, 9), rng.sample(_PEOPLE, rng.randint(3, 7))
    lines, open_loans, day = _stock(rng, books, people), [], 1
    lines += ["weekday %d closed" % n for n in rng.sample(range(1, 8), rng.randint(0, 3))]
    lines += ["holiday %d" % rng.randint(2, 40) for _ in range(rng.randint(0, 4))]
    for _ in range(rng.choice([40, 55, 70])):
        roll = rng.random()
        if roll < 0.68:
            lines.append(_desk(rng, books, people, open_loans))
        elif roll < 0.82:
            day += rng.choice([1, 1, 2, 3, 6])
            lines.append("day %d" % day)
        else:
            lines.append(rng.choice(["look b%d" % rng.randrange(books), "account " + rng.choice(people), "history " + rng.choice(people), "late", "shelf",
                                     "popular %d" % rng.randint(1, 4), "find " + rng.choice(["river", "the g*", "lem", "w*", "house"]),
                                     "advise " + rng.choice(people), "trail %s %s" % (rng.choice(people), rng.choice(people)), "money", "authors", "kinds",
                                     "calendar %d" % rng.randint(1, 12), "copies b%d 1" % rng.randrange(books), "remove b%d 1" % rng.randrange(books)]))
    lines += ["day %d" % (day + 9), "late", "shelf", "authors", "kinds", "money", "popular 5"]
    return _join(_damage(lines, rng, 0.03))


def _damage2(lines, rng, chance):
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
    return _join(_damage2(lines, rng, 0.05))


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
    return _join(_damage2(lines, rng, 0.03))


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
    return _join(lines[:begin] + _damage2(lines[begin:], rng, 0.06))


# --------------------------------------------------------------- grades
_PUPILS = "anna bert carla dora emil finn gina hugo ines jan".split()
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
    people, courses = rng.sample(_PUPILS, rng.randint(3, 7)), rng.randint(2, 5)
    lines = ["student %s %s %s" % (s, s.capitalize(), rng.choice(_FAMILY)) for s in people]
    if rng.random() < 0.4:
        lines += ["scale", " A 85 4", " B+ 78 3.5", " B 70 3", " C 60 2", " D 45 1.5", " F 0 0", "end"]
    more, parts = _school(rng, courses)
    seats = {words[1]: int(words[3]) for words in map(str.split, more) if words[0] == "course"}
    lines += more
    needs = [words[1:3] for words in map(str.split, more) if words[0] == "need"]
    lines, setting_up, taken = [], _damage2(lines, rng, 0.01), set()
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
    return _join(setting_up + _damage2(lines, rng, 0.03))


def make(name, rng):
    return {"templates": _templates, "jobs": _jobs, "ciphers": _ciphers, "library": _library, "rules": _rules, "belts": _belts,
            "matrices": _matrices, "grades": _grades}[name](rng)


# ------------------------------------------------ random inputs with the changes
def _new_templates(rng, lines):
    result, inside = [], False
    for line in lines:
        if line.startswith("template t"):
            line, inside = line + rng.choice(["", " q=7", " q= more=a", " q=x more=-5"]), True
        elif line.startswith("render t"):
            line = rng.choice([line, line, line + ", " + rng.choice(["5", '"z"', "d.n, 3", "d.t, d.n, 4"]), line.split(" with")[0]])
        elif line == "end":
            inside = False
        result.append(line)
        if inside and line.startswith("% for") and rng.random() < 0.7:
            test = rng.choice(["x = 1", "p", "not p", "d.n % 2", "v", "x < 40", "d.l[2] = x"])
            result += ["% if " + test, rng.choice(["% skip", "% leave", "so {p}"]), "% else"] + [rng.choice(["% skip", "% leave", "go"]) for _ in range(rng.randint(0, 1))] + ["% end"]
        elif not inside and rng.random() < 0.12:
            result.append(rng.choice(["print d.n * 1234567 | money", "print d.t | replace \"e\" d.n", "print d.s[1].what | replace (d.s[1].what | cut 2) \"*\"",
                                      "print d.s | pick \"price\" | sum | money", "calls small", "calls t0", "calls t1", "show t1", "render t0"])
                          if not result[-1].startswith(("data", "- ", "l:", "s:", "r:", "n:", "t:", "what", "price", "kind", "}", "]", "a:", "b:")) else "")
    return result


def _new_jobs(rng, lines):
    result, inside = [], False
    for line in lines:
        if line.startswith("program"):
            inside = True
        elif line == "end":
            inside = False
        elif inside and line.startswith("lock") and rng.random() < 0.6:
            line = "share" + line[4:]
        elif inside and line.startswith("work") and result[-1].startswith("share"):
            line = "work %d" % rng.randint(3, 9)
        elif line.startswith("kill") and rng.random() < 0.6:
            line += " all"
        elif line.startswith("freeze") and rng.random() < 0.3:
            line = "free %s %s" % (line[7:], rng.choice("abc"))
        result.append(line)
        if line.startswith("run") and rng.random() < 0.6:
            result += ["things", "waits"]
        if line.startswith("start") and not inside and rng.random() < 0.3:
            result += [rng.choice(["things", "waits", "free %d %s" % (rng.randint(1, 6), rng.choice("abc")), "kill %d all" % rng.randint(1, 6)])]
    return result


def _new_ciphers(rng, lines):
    result, title, last = [], None, None
    for line in lines:
        words = line.split(" ")
        if words[0] == "text" and rng.random() < 0.4:
            line += " %d" % rng.randint(0, 9999)
        elif words[0] == "break" and rng.random() < 0.3 and len(words) == 4:
            result += ["cipher x", "beaufort " + _key(rng, 3, 6), "end", "lock s x p"]
            line = "break s beaufort o"
        elif words[0] in ("lock", "open") and rng.random() < 0.3:
            first = rng.randint(1, 20)
            line += " %d %d" % (first, first + rng.randint(-1, 25))
        result.append(line)
        if words[0] == "cipher":
            title = words[-1]
            if rng.random() < 0.5:
                result.append("beaufort " + _key(rng))
            if last and rng.random() < 0.6:
                result.append("use " + last)
        elif line == "end" and title:
            result += ["steps " + title] if rng.random() < 0.6 else []
            last, title = title if title != "x" else last, None
    return result


def _new_library(rng, lines):
    people = [line.split(" ")[1] for line in lines if line.startswith("member") and " " in line]
    books = [line.split(" ")[1] for line in lines if line.startswith("book") and " " in line]
    result = []
    for line in lines:
        if line.startswith("kind") and rng.random() < 0.7:
            line += " %d" % rng.randint(0, 6)
        elif line.startswith("return") and rng.random() < 0.5:
            line += " damaged"
        elif line.startswith("history") and rng.random() < 0.7:
            line = "pardon " + rng.choice(people)
        result.append(line)
        if line.startswith("lend") and rng.random() < 0.6:
            result += ["reserve %s %s" % (who, rng.choice(books)) for who in rng.sample(people, 2)]
        elif line.startswith("day") and rng.random() < 0.3:
            result.append(rng.choice(["shelf", "look " + rng.choice(books), "account " + rng.choice(people), "late", "pardon " + rng.choice(people)]))
    return result


def _new_rules(rng, lines):
    who = ["ada", "ben", "cy", "dot"]
    counts = ["N is count likes(Y, _)", "N is count knows(_, Y)", "N is count older(Y, _), N > 1", "N is count shy(_)", "N is count knows(Y, X)", "2 is count likes(_, Y)"]
    result = []
    for line in lines:
        if line.startswith("ask") and rng.random() < 0.5:
            line += ", " + rng.choice(counts)
        elif line.startswith("facts") and rng.random() < 0.7:
            line += rng.choice([" given", " derived"])
        result.append(line)
        if line.startswith("never") and rng.random() < 0.6:
            result.append(rng.choice(["rule fans(X, N) if node(X), N is count likes(_, X)", "rule idol(X) if fans(X, N), N >= 2, M is count shy(_), M < N",
                                      "never node(X), N is count likes(X, _), N > 2", "rule likes(X, Y) if node(X), node(Y), N is count knows(X, Y), N = 0",
                                      "rule dull(X) if node(X), N is count knows(X, _), N < 3"]))
        elif line.startswith(("ask", "why", "count", "drop", "forget")) and rng.random() < 0.35:
            result += rng.choice([["mark"], ["mark"], ["back"], ["back"], ["keep"], ["mark", "forget likes(_, _)", "check", "back"], ["mark", "drop rule %d" % rng.randint(1, 9), "relations"],
                                  ["why fans(%s, %d)" % (rng.choice(who), rng.randint(0, 3))], ["why dull(%s)" % rng.choice(who)], ["ask fans(X, N)"], ["ask older(X, Y), node(Z)"]])
    return result


def _new_belts(rng, lines):
    width, height = next([int(word) for word in line.split(" ")[1:]] for line in lines if line.startswith("floor"))
    machines = [line.split(" ")[1:3] for line in lines if line.startswith("machine") and len(line.split(" ")) == 5]
    result = []
    for line in lines:
        words = line.split(" ")
        if words[0] == "store" and rng.random() < 0.6:
            line += " last"
        elif words[0] == "belt" and len(words) == 5 and words[3] == "east" and rng.random() < 0.6:
            line = "tunnel %s %s east %d" % (words[1], words[2], rng.randint(2, 4))
        result.append(line)
        if line == "circles":
            result += ["service %s %s %d %d" % (x, y, rng.randint(1, 3), rng.randint(1, 9)) for x, y in machines if rng.random() < 0.8]
        elif words[0] == "run" and rng.random() < 0.4:
            spot = "%d %d" % (rng.randint(1, width), rng.randint(1, height))
            result.append(rng.choice(["stuck %d" % rng.randint(1, 5), "stuck 1", "look " + spot, "tunnel %s %s %d" % (spot, rng.choice(_DIRS), rng.randint(2, 6)), "remove " + spot]
                                     + ["look %s %s" % tuple(spot) for spot in machines] + ["service %s %s 2 4" % tuple(spot) for spot in machines]))
    return result


def _new_matrices(rng, lines):
    begin = next(k for k, line in enumerate(lines) if line.startswith("solve"))
    result = lines[:begin]
    for line in lines[begin:]:
        if line.startswith("print") and rng.random() < 0.3:
            line = "print (%s)[%s, %d]" % (line[6:], rng.choice(["1", "n", "2"]), rng.randint(1, 3))
        result.append(line)
        if rng.random() < 0.45:
            name = rng.choice("abcwuvxpy")
            result.append(rng.choice(["undo", "undo", "digits %d" % rng.randint(0, 4), "digits off", "drop %s %s" % (name, rng.choice("abcde")), "drop " + name,
                                      "print part(%s, %d, %d, %d, %d)" % (name, *(rng.randint(1, 2) for _ in range(4))), "print %s[%d, %d]" % (name, rng.randint(1, 3), rng.randint(1, 3)),
                                      "let %s = %s[n, 1] * %s" % (name, rng.choice("abc"), rng.choice("abc")), "factor a", "reduce w", "print w * 1/7", "traits p",
                                      "print %s'[1, n] + part(a, 1, 1, n, n)[2, 2]" % name, "let e = part(p, 1, 1, n, n)", "traits e", "list"]))
    return result


def _new_grades(rng, lines):
    people = [line.split(" ")[1] for line in lines if line.startswith("student") and " " in line]
    courses = [line.split(" ")[1] for line in lines if line.startswith("course ")]
    result, inside = [], False
    for line in lines:
        words = line.split(" ")
        if line == "end":
            inside = False
        elif (inside or words[0] == "mark") and rng.random() < 0.35:
            line += " late"
        elif words[0] in ("scale", "marks"):
            inside = words[0] == "marks"
        elif words[0] == "sheet" and rng.random() < 0.6:
            line += " total"
        elif words[0] == "course" and rng.random() < 0.6 and len(words) > 3:
            line = " ".join(words[:2] + ["17", "2"] + words[4:])
        elif words[0] == "leave" and rng.random() < 0.5 and len(words) == 3:
            line = "change %s %s" % (line[6:], rng.choice(courses))
        result.append(line)
        if words[0] == "part" and rng.random() < 0.5 and len(words) > 1:
            result.append("late %s %d" % (words[1], rng.choice([10, 25, 50])))
        elif not inside and words[0] == "enrol" and rng.random() < 0.15:
            result.append("change %s %s %s" % (rng.choice(people), rng.choice(courses), rng.choice(courses)))
        elif not inside and words[0] == "mark" and rng.random() < 0.15:
            result.append(rng.choice(["standing %s %s" % (rng.choice(people), words[1]), "sheet %s total" % words[1], "leave %s %s" % (rng.choice(people), words[1])]) if len(words) > 1 else "rank")
    return result


def mixed(name, rng):
    """An input as from make, in which many commands use what is new."""
    lines = make(name, rng).split("\n")[:-1]
    return _join({"templates": _new_templates, "jobs": _new_jobs, "ciphers": _new_ciphers, "library": _new_library, "rules": _new_rules, "belts": _new_belts,
                  "matrices": _new_matrices, "grades": _new_grades}[name](rng, lines))


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        old, numbers = ORDINARY[name]
        texts = CHANGE[name] + [old] + [make(name, random.Random("%s-%d" % (name, k))) for k in numbers]
        while len(texts) < 25:
            texts.append(mixed(name, random.Random("new-%s-%d" % (name, len(texts)))))
        result += [(name, text) for text in texts]
    return result
