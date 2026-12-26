"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("templates", "jobs", "ciphers", "library")
HAND = {}

HAND["templates"] = ["""data shop
  name: Green Corner
  open: 9
  goods: [
    - {
      what: apples
      price: 250
      kind: fruit
    }
    - {
      what: leeks
      price: 90
      kind: vegetable
    }
    - {
      what: pears
      price: 310
      kind: fruit
    }
  ]
  staff: [
    - Mia
    - Tom
  ]
end
template offers shop limit
  {shop.name | upper}, open from {shop.open} to {shop.open + 9}
  % for g, n in shop.goods | by "price"
    % let mark = "cheap" & "!"
    {n}. {g.what|pad 8}{ g.price | money | right 6 } {{{g.kind}}}
    % if g.price < limit and not (g.kind = "fruit")
      % call note with g.what, mark
    % else
      % call note with (g.what), ("-" & "-")
    % end
  % end
  % for g in shop.goods | group "kind"
    % prefix g.key & ": "
      % join ", "
        % for item in g.items
          {item.what}
        % end
      % end
    % end
  % end
  % for name in shop.guests | default (shop.staff | sort)
    {name}{name = shop.staff[2]}
  % end
end
template note what text
  (note) {what}: {text}
end
render offers with shop, 100
show offers
print shop.goods | where "kind" "fruit" | pick "what"
set shop.staff.3 Ann
set shop.staff.5 Bob
set shop.name.short x
set shop.guests.1 Eve
set shop.goods.1.price a lot
drop shop.staff.1
print shop.staff
render offers with shop, 100
render offers with shop
print (7 - 2 - 1) * -shop.open / 5
print 7 + ; 5
print "a" in shop.goods | sizes
print shop.open = 9 = 1
template wrong
  {{x} and {y}
  {a.}
  % else
  % for x of y
  % end
  % if x
end
data more
  a: 1
  - 2
end
sing
"""]

HAND["jobs"] = ["""processors 2
policy turns
lock disk
lock line
box post 5 0
program reader
  repeat 3
    lock disk
    work 2
    unlock disk
    put post 2
  again
end
program writer
  get post 6
  get post 3
  lock tape
  work 2
  jump 3
  repeat 2
end
program writer
  repeat 2
    get post 3
    sleep 2
    work 1
  again
  unlock line
end
program left
  lock disk
  work 2
  lock line
  work 1
end
program right
  rank 5
  lock line
  work 3
  lock disk
  work 1
end
program boss
  start left
  start right
  work 1
  wait
end
listing boss
listing reader
start reader 3
start writer 4
later 12 boss 2
log on
run 8
show
chart 10
things
run 14
waits
things
log off
kill 4
until 3 50
policy rank
start left 1
run 1
start left 7
start boss 9
freeze 6
run 2
show
thaw 6
thaw 6
lend on
run 9
show
chart 24
report
kill 1
start nobody 1
stop
"""]

HAND["ciphers"] = ["""text plain The spy who came in from the cold, went to the market at noon; he met the other man there!
wheel left EKMFLGDQVZNTOWYHXUSPAIBRCJ Q
wheel slow AJDKSIRUXBLHWTMCQGZNPYFVOE E
cipher simple
  shift 3
  turn 4
end
cipher deep
  square LEMON
  wheels QA left slow
  columns ZEBRA
  affine 5 8
  rails 3
end
cipher wrong
  rails 1
  affine 13 2
  wheels AB left
  wheels A middle
  flip
end
lock one simple plain
print one
open two simple one
same two plain
same one plain
lock three deep plain
print three
open four deep three
print four
cipher key
  vigenere KEY
end
lock five key plain
index five 6
repeats five 3
count five
break five vigenere x
learn plain
keys five 3
break five vigenere back
same back plain
break one shift six
slide plain six
cipher other
  swap KEYWORD
  auto BE
  mirror
end
lock seven other plain
print seven
break seven swap eight
words
  THE CAT ATE A RAT AND SAT ON
  the MAT NOT TEN
end
words
  THE CAT ATE A RAT AND SAT ON
  MAT NOT TEN
end
fit XYZ QYX
fit XYZ X
fit XXY
list
lock ten lost plain
crack ten
"""]

HAND["library"] = ["""kind novel 14 1 0.20
kind film 3 0 1.50
group adult 3 100 5
group child 2 50 0
book emma novel austen 12.50 2 Emma
book whale novel melville 20 1 Moby Dick or The Whale
book north film hitchcock 9.99 1 North by Northwest
book sense novel austen 11 1 Sense and Sensibility
member anna adult
member bert child
member carl adult
weekday 7 closed
weekday 6 closed
holiday 8
lend anna emma
lend anna north
lend bert emma
lend carl emma
reserve carl emma
reserve anna emma
reserve bert north
reserve bert whale
calendar 10
day 5
extend anna emma
extend bert emma
return anna north
lend anna whale
day 12
account bert
look north
return bert emma
pay bert 9
lend carl emma
lend bert sense
day 16
late
day 17
late
account anna
return anna emma
pay anna 1.00
extend anna whale
lost anna whale
lend anna sense
pay anna 18
lend carl sense
look emma
shelf
popular 2
authors
kinds
money
find the
find au* s*
advise anna
trail anna carl
trail bert bert
history anna
remove whale 1
remove emma 2
copies whale 1
day 3
book emma film x 1 1 Emma
lend dora emma
lend anna 5emma
return carl emma
return carl emma
borrow anna emma
"""]

HAND["templates"] += [
    "",
    """# nothing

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
""",
    """data d
 n: 7
 t: Hello World
 l: [
 - 3
 - b
 - 1
 - a
 - 10
 - B
 - 3
 ]
 nums: [
 - 4
 - 9
 - -2
 ]
 r: {
  a: 1
  b: two
 }
 rs: [
 - {
   k: b
   v: 1
 }
 - {
   k: a
   v: 2
 }
 - {
   k: b
   v: x
 }
 - {
   v: 2
 }
 ]
 none: [
 ]
end
print 1 + 2 * 3 - 4 / 3
print -7 / 2 & "," & -7 % 2 & "," & 7 % -2
print 7 / 0
print 7 % (3 - 3)
print 999999999999 + 1
print 999999999999 * -999999999999
print 1000000000000
print 1 + 1000000000000 ; "x
print "a" & 5 & "b"
print "a" + 5
print 5 + "a"
print -"a"
print - -5
print --5
print not not 5
print not d.none
print d.x or 0 or "" or d.none
print d.x and 5/0
print 1 or 5/0
print 0 and 5/0
print 5 and 5/0
print 1 = "1"
print 1 = 1 and "a" != "b"
print d.r = d.r
print d.l != d.nums
print nothing1 = nothing2
print 3 < 10 and "3" >= "10" and "a" <= "a" and 4 > 3
print 3 < "a"
print "a" < 3
print d.l < 3
print 3 < d.l
print x < 3
print 3 in d.l
print "3" in d.l
print d.r in d.l
print "a" in d.r
print 5 in d.r
print "lo W" in d.t
print 5 in d.n
print d.l in d.t
print d.l in d.r
print x in y
print d.l[1] & d.l[7]
print d.l[0]
print d.l[8]
print d.l[-1]
print d.l["a"]
print d.r["a"]
print d.r[5]
print d.r[d.l]
print d.n[1]
print d.n.x
print d.l.x
print d.r.a.b
print d["r"]["b"]
print d.t | upper
print d.t | lower | size
print d.l | upper
print d.n | size
print d.l | size
print d.r | size
print x | size
print 1205 | money
print -5 | money
print (-5) | money
print (0-120000) | money
print "5" | money
print d.l | first
print d.l | last
print d.none | first
print d.none | last
print d.r | first
print d.l | sort
print d.none | sort
print d.rs | sort
print d.r | sort
print d.l | min
print d.l | max
print d.none | max
print d.rs | max
print d.t | min
print d.nums | sum
print d.none | sum
print d.l | sum
print d.r | keys
print d.l | keys
print d.t | pad 15
print d.t | pad 3
print d.n | right 4
print d.t | right (0-4)
print d.t | pad 10001
print d.t | pad "x"
print d.l | pad 5
print d.l | right d.l
print d.t | cut 4
print d.t | cut (0-4)
print d.t | cut d.t
print d.t | cut 400
print d.l | join ", "
print d.l | join d.l
print d.rs | join ","
print d.none | join ","
print d.t | split " "
print "1,02,3" | split ","
print d.t | split "" | join "."
print d.t | split d.l
print d.rs | by "k"
print d.rs | by "v"
print d.nums | by "v"
print d.t | by "v"
print d.rs | by d.l
print d.rs | pick "k"
print d.rs | pick "z"
print d.l | pick "z"
print d.rs | where "k" "b"
print d.rs | where "k" d.zzz
print d.rs | where d.l d.zzz
print d.rs | group "v"
print d.rs | group "k"
print d.zzz | default 5
print d.n | default 5
print d.n | default
print d.n | defaults 5
print d.n | default 5 6
print d.n | where 5
print d.n | 
print d.n | pad -5
print d.t | split "o" | size | pad 3 | right 5 & "x"
""",
    """template a x y
  plain   text  with   spaces
  {{ {x} }} {{{y}}}
  {x}{y}{ x + 1 }
  a } b
  a { b
  {}
  {  }
  { x
  {x y} } {
  {"}"}
  {x $ y}
  {x | nofilter}
  {999999999999999}
  % 
  %let z = 5
  %   let   z=5
  % let z 5
  % let and = 5
  % let z = 
  % letz = 5
  % for x
  % end
  % for x, in y
  % else z
  % end z
  % for x, y, z in y
  % end
  % for x,y in y z
  % end
  % if
  % else
  % else
  % end
  % join
  % else
  % end
  % prefix "a" "b"
  % end
  % end
  % else
  % call
  % call b with
  % call b 5
  % call b with 5,
  % call b with 5 6
  % call "b"
  % elif x
  % end
  % for a in b
  % if c
  % prefix 1
end
show a
template a
  {(a + b) + c}{a + (b + c)}{a - (b - c)}{(a * b) + c}{a * (b + c)}
  { ( ( a ) ) }{(-a) * b}{-(a * b)}{- - a}{-(-a)}{(a).b}{(a.b)[c]}{(a + b)[c+1].d}
  {(a = b) = c}{a = (b = c)}{not (a = b)}{(not a) = b}{not (not a)}{(a and b) or c}{a and (b or c)}
  {(a or b) or c}{a or (b or c)}{(a | upper) | lower}{(a | upper) & b}{a & (b | upper)}{a & b | upper}
  {a | pad (5) | pad (5 + 1) | where a.b (c[1]) | default (a | upper) | default (-1)}
  {a in b}{a&b&c}{a&(b&c)}{007}{"x  y"}{a%b/c}{a%(b/c)}{(a<b)&c}{a<(b&c)}{a[b | first]}
end
show a
render a
""",
    """data list
 l: [
  - one
  - two
 ]
 r: {
  k: 5
  m: 6
 }
 empty: [
 ]
end
template all n
  % for x, i in list.l
    {i}:{x}
  % else
    never
  % end
  {x}{i}
  % for x, i in list.r
    {i}:{x}
  % end
  % for x in list.empty
    never
  % else
    empty {x}
  % end
  % for x in list.empty
    never
  % end
  % join "-"
  % end
  % join 0
    a
      % prefix n
         b
         {" "}
      % end
    c
  % end
  {" "}
  {""}
  % let list = 5
  {list}
  % if list = 5
    five
  % end
  % if list = 6
    six
  % end
  % if list = 6
    six
  % else
    not six
  % end
  % call deeper with n, x
end
template deeper n x
  {n}/{x}/{list.l[1]}
  % if n > 0
    % prefix "  >"
      % call deeper with n - 1, n
    % end
  % end
end
render all with 3
render all with "x"
render deeper with 38, 0
render deeper with 39, 0
render deeper with 40, 0
template nothing
  {" "}
end
render nothing
template bad1
  {list}
end
template bad2
  % for x in 5
  % end
end
template bad3
  fine
  % prefix list
    {1/0}
  % end
end
template bad4
  % join nope
  % end
end
template bad5
  % call nobody with 1/0
end
template bad6
  % call nobody with 1
end
template bad7
  % call bad1 with 1
end
template bad8
  % if 1
    % for x in list.l
      % call bad1
    % end
  % end
end
template bad9
  % if 1/0
  % else
  % end
end
render bad1
render bad2
render bad3
render bad4
render bad5
render bad6
render bad7
render bad8
render bad9
template again n
  % if n
    % call again with n - 1
    % call again with n - 1
  % end
end
render again with 5
render again with 14
render again with 15
render again with 16
template long t n
  % if n > 0
    % call long with t & t, n - 1
  % else
    {t}{t}
  % end
end
render long with "0123456789", 3
render long with "0123456789", 9
render long with "0123456789", 10
template wide
  % for a in "123456789 123456789 123456789 123456789 123456789" | split ""
  % join "" | pad 500
    % for b in "abcdefghijklmnopqrstuvwxyz" | split ""
      {b}
    % end
  % end
  % end
end
render wide
show all
""",
    """set t.x 5
set t 5
data t
 k: [
 # end
""",
]

HAND["jobs"] += [
    "",
    """# nothing

show
chart 5
waits
things
report
listing x
processors 0
processors 9
processors
policy best
slice 0
slice 101
lend maybe
log
log of
lock
lock Disk
lock disk
lock disk
box b 0 0
box b 1001 0
box b 5 1001
box b 5 6
box b 5 5
box b 5 0
box disk 5 0
start x 1
start x 0
start x 10
start disk
later 0 x 1
later 1000001 x 1
kill 1
kill 0
freeze 1
thaw 1
until 1 5
run 0
run 100001
program
work 1
end
program a b
end
program A
work 1
end
program a
end
program a
 work 0
 work 10001
 work
 sleep x
 lock nodisk
 unlock nodisk
 lock 5
 get nobox 5
 put nobox 5
 get b 1001
 get b 6
 put b 6
 start a
 start 5
 wait 1
 rank 0
 again
 repeat 0
 again
 repeat 101
 again 1
 repeat 3
 repeat 3
 again
 End
 swim
end
listing a
program a
 repeat 100
 again
end
listing a
start a 1
run 1
show
chart 5
report
program a
 work
end
program b
 work 2
end
later 0 b 1
later 1 b 0
later 1 a 1
later 3 b 2
later 3 a 2
later 2 b 3
run 5
report
chart 4
until 1 5
until 2 5
until 9 5
Run 5
end
program c
 work 1
""",
    """log on
program long
 work 5
end
program short
 work 2
end
program child
 work 1
 fail
end
program naps
 repeat 3
  work 1
  sleep 3
 again
end
program parent
 start short
 rank 7
 start short
 wait
 wait
 work 1
 start naps
end
start long 3
start short 3
start naps 9
start short 5
run 3
show
policy turns
slice 2
run 4
show
policy rank
processors 3
run 2
show
processors 1
show
start parent 1
start long 5
run 6
show
start parent 9
run 12
chart 40
until 7 1
until 7 100
until 8 100
listing parent
report
chart 60
run 100
chart 3
show
""",
    """lock a
lock b
lock c
program holda
 lock a
 work 4
 unlock a
 work 2
end
program holdb
 lock b
 sleep 1
 lock a
 work 2
end
program wantb
 lock b
 work 1
end
program busy
 work 6
end
program twice
 lock a
 lock c
 lock a
 work 5
end
program wrong
 lock c
 unlock b
end
policy rank
start holda 1
run 1
start holdb 2
run 2
start busy 5
start wantb 8
run 2
show
waits
things
report
lend on
log on
run 3
show
things
run 20
chart 40
start twice 4
start wrong 5
run 3
things
start holda 1
start busy 2
run 1
start wantb 3
freeze 7
freeze 7
freeze 9
freeze 1
run 3
show
kill 7
kill 7
kill 8
thaw 8
run 10
start holda 1
run 2
freeze 10
start twice 2
start holda 3
start holda 4
run 5
waits
things
kill 11
kill 10
run 1
things
run 30
report
chart 60
""",
    """box small 3 0
box big 10 8
lock key
program put
 put small 2
 work 1
end
program putall
 put small 3
 work 1
end
program take
 get small 1
 work 1
end
program move
 repeat 2
  get big 4
  work 1
  put big 2
 again
 lock key
 get small 3
end
program needkey
 lock key
 work 1
end
program family
 lock key
 start needkey
 wait
end
processors 8
log on
start put 1
start putall 1
start put 1
start take 1
run 1
things
waits
start take 2
start take 3
start take 4
run 2
things
start move 1
start move 2
run 5
things
waits
start needkey 3
start take 3
run 2
waits
things
kill 9
run 1
things
waits
kill 10
show
start family 1
start family 1
run 4
waits
show
kill 11
kill 12
kill 14
waits
run 3
waits
things
report
start take 1
start putall 1
start put 1
start take 1
run 1
things
kill 17
things
waits
""",
    """program nap
 sleep 5
 unlock l
end
lock l
program nap
 sleep 5
 unlock l
end
start nap 5
start nap 5
start nap 5
run 1
freeze 1
kill 2
kill 2
freeze 2
thaw 1
show
until 3 3
until 3 3
until 3 1
kill 3
freeze 3
thaw 3
until 1 10
report
""",
]

HAND["ciphers"] += [
    "",
    """# nothing

list
text
text a
text A b
text a ,;.123
text a a,b ; Cd!
print a
print b
print A
same a b
same b a
same a a
count b
index a 0
index a 21
index a 5
index b 5
repeats a 2
repeats a 11
repeats a 10
repeats b 3
slide a b
slide a a
learn b
keys a 0
keys a 3
keys b 3
break b shift x
break a shift x
break a rot x
break a shift X
fit
fit abc
fit ABC
fit ABCDEFGHIJKLMNOPQRSTU
words x
end
words
end
words
 A B C
 # D
 A
end
fit A
fit A B C
fit Q A Q
fit AB
fit A B C D
wheel w ABC A
wheel w abcdefghijklmnopqrstuvwxyz A
wheel w ABCDEFGHIJKLMNOPQRSTUVWXYY A
wheel w ABCDEFGHIJKLMNOPQRSTUVWXYZ a
wheel w ABCDEFGHIJKLMNOPQRSTUVWXYZ AB
wheel w ABCDEFGHIJKLMNOPQRSTUVWXYZ A
wheel w
cipher
end
cipher a b
end
cipher 5
end
cipher e
end
cipher bad
 shift
 shift 26
 affine 2 5
 affine 26 5
 affine 3 26
 affine 3
 mirror 1
 swap key
 swap K-Y
 vigenere ABCDEFGHIJKLMNOPQRSTU
 auto 1
 turn 1
 turn 21
 rails 21
 columns
 square A B
 wheels
 wheels A
 wheels ABCDEF w w w w w w
 wheels a w
 wheels A W
 wheels AB w x
 wheels AB w
 wheels AB w w w
 shift 1 2
end
lock a bad a
lock x bad y
cipher w
 wheels ZZ w w
end
lock x w y
lock b w a
open c w b
same a c
same b a
list
learn a
keys a 3
keys a 5
keys a 4
break a shift z
break a vigenere z
forget
keys a 3
fit A
end
words
 A
""",
    """text t JAM JELLY XX QXXQ AABBCC MISSISSIPPI J
text long It is a truth universally acknowledged that a single man in possession of a good fortune must be in want of a wife
wheel one QWERTYUIOPASDFGHJKLZXCVBNM C
wheel two MNBVCXZLKJHGFDSAPOIUYTREWQ D
cipher sq
 square JIGSAW
end
cipher sh
 shift 25
end
cipher af
 affine 25 1
end
cipher mi
 mirror
end
cipher sw
 swap ZEBRAZ
end
cipher vi
 vigenere LONGKEYWORD
end
cipher au
 auto Q
end
cipher tu
 turn 7
end
cipher ra
 rails 4
end
cipher rb
 rails 20
end
cipher co
 columns BANANA
end
cipher wa
 wheels B one
end
cipher wb
 wheels BCAZX one two one two one
end
lock x sq t
print x
open x sq x
print x
lock x sh t
print x
open x sh x
same x t
lock x af t
print x
open x af x
same x t
lock x mi t
print x
open x mi x
same x t
lock x sw t
print x
open x sw x
same x t
lock x vi long
print x
open x vi x
same x long
lock x au long
print x
open x au x
same x long
lock x tu t
print x
open x tu x
same x t
lock x ra long
print x
open x ra x
same x long
lock x rb t
print x
open x rb x
same x t
lock x co long
print x
open x co x
same x long
lock x wa long
print x
open x wa x
same x long
lock x wb long
print x
open x wb x
same x long
count t
count long
index t 20
repeats t 3
repeats long 3
text r ABCABCABCABCABCXYZXYZXYZDEFGHIJKLDEFGHIJKLMNOPMNOPQ
repeats r 3
repeats r 4
slide long t
slide t long
slide t t
""",
    """text model The sun was high over the old town and the people in the streets were looking for some shade under the trees near the river
text more When the ship came into the harbour at night the men on the shore waited there with lamps and ropes to help them land
text secret We will meet at the old mill near the river when the sun goes down and then all of the others will be there with the horses
learn model
learn more
cipher a
 shift 11
end
cipher b
 affine 7 3
end
cipher c
 rails 5
end
cipher d
 turn 9
end
cipher e
 columns CADB
end
cipher f
 vigenere RIVER
end
cipher g
 swap MOUNTAINS
end
cipher h
 mirror
end
lock sa a secret
lock sb b secret
lock sc c secret
lock sd d secret
lock se e secret
lock sf f secret
lock sg g secret
lock sh h secret
break sa shift o
same o secret
break sb affine o
same o secret
break sc rails o
same o secret
break sd turn o
same o secret
break se columns o
same o secret
index sf 12
repeats sf 3
keys sf 5
break sf vigenere o
same o secret
break sg swap o
print o
same o secret
break sh swap o
break sh affine o
same o secret
forget
learn secret
break sg swap o
print o
same o secret
break sf swap o
break secret swap secret
break secret shift secret
text tiny A
break tiny shift tiny
break tiny swap tiny
break tiny vigenere tiny
break tiny columns tiny
print tiny
""",
    """words
 THE THAT THEN THIS HAVE FROM WITH THEY WHAT WERE
 HER HIS SHE AND FOR ARE BUT NOT YOU ALL ANY CAN HAD
 A I IT IS IN OF TO BE AS AT SO WE HE BY OR ON DO IF ME
 LETTER BETTER SUMMER BUTTER LITTLE BOTTLE MIDDLE
end
fit XQZ
fit ABCCBD
fit ABCCDB ABB
fit QWE QWRQ
fit Q WQ
fit Q W QW
fit ABC DEF GHI
fit AB BC CA
fit ABCB BCB
fit ZZZ
fit ABCDEFG
words
 BANANA SHE
 OK no
end
words
 BANANA SHE
end
fit XYZYZY
fit XYZYZY YZ
""",
    """text t aa
learn t
break t swap u
cipher c
 shift 1
# end
""",
]

HAND["library"] += [
    "",
    """# nothing

late
shelf
authors
kinds
money
popular 1
popular 0
find
find x
calendar 3
calendar 100
kind
kind k 0 1 1
kind k 366 1 1
kind k 5 10 1
kind k 5 1 1.5
kind k 5 1 10000
kind K 5 1 1
kind k 5 1 9999.99
group g 0 1 1
group g 1 101 1
group g 1 1 .50
group g 1 100 0
book b x a 1 1
book b x a 1 1 T
book b k a 0 1 T
book b k a 0.00 1 T
book b k a 1 0 T
book b k a 1 100 T
book b k a-very-long-name 1 1 T
book b k -a 1 1 T
book b k a 1 2 The  "Title"   #5
book b x a 1 2 T
member m x
member m g
member m2 g
member M g
money
look x
look b
account x
account m
history x
history m
advise x
advise m
trail x y
trail m y
trail m m
trail m m2
lend x y
lend m y
lend m b
lend m b
lend m2 b
reserve m b
reserve m x
return m x
return x b
extend m x
lost m x
cancel m b
cancel m x
pay m 0
pay m 0.01
pay x 1
copies x 1
copies b 0
remove x 1
remove b 0
remove b 1
remove b 3
copies b 1
remove b 3
remove b 3
copies b 1
look b
weekday 0 open
weekday 1 shut
weekday 1 closed
calendar 9
lend m2 b
return m b
extend m b
lost m b
reserve m b
cancel m b
pay m 1
pay x 1
return x x
weekday 2 closed
weekday 3 closed
weekday 4 closed
weekday 5 closed
weekday 6 closed
weekday 7 closed
weekday 6 closed
weekday 1 open
weekday 7 closed
holiday 0
holiday 8
holiday 1
calendar 5
day 1
day 0
day 8
holiday 7
return m b
day 15
return m b
history m
account m
account m2
late
shelf
popular 5
end
Lend m b
""",
    """kind a 2 2 1
kind b 5 1 0.33
kind c 1 9 0
group big 5 100 1
group half 5 50 100
group free 1 0 0
book x a writer 2.50 1 The x Book
book y b writer 30 1 A Second BOOK of X
book z c poet 1.01 3 bookend
member dora big
member emil half
member finn free
member gina big
lend dora x
reserve emil x
reserve finn x
reserve gina x
reserve gina x
reserve dora x
reserve dora z
look x
account finn
return dora x
reserve emil x
lend finn x
lend gina x
look x
account emil
shelf
day 5
look x
cancel finn x
cancel finn x
cancel emil x
look x
lend emil y
lend gina x
day 6
copies x 2
look x
remove x 2
day 7
extend gina x
day 9
extend gina x
extend gina x
extend gina x
cancel gina x
day 11
extend gina x
extend gina x
day 13
extend emil y
lend emil x
account emil
account gina
late
day 20
late
return emil y
return gina x
lend emil z
lend gina x
lend finn z
lend finn y
day 40
late
lend finn y
return finn z
return emil z
lend finn y
lost finn y
money
pay finn 30
look y
shelf
popular 1
popular 3
popular 99
authors
kinds
kind a 9 0 5
kind b 30 0 0.10
lend dora x
extend dora x
member dora half
copies y 1
lend emil y
find book
find BOOK*
find writer x
find *
find boo
find po*
advise dora
advise emil
advise finn
trail dora gina
trail finn dora
trail gina finn
trail finn finn
history dora
history emil
history finn
history gina
day 60
late
money
""",
    """kind k 7 3 0.50
group g 9 100 9999.99
weekday 6 closed
weekday 7 closed
book a k p 100 1 One
book b k q 100 1 Two Three
book c k q 100 2 Four Two
book d k r 100 1 Five
book e k r 100 1 Six
member m1 g
member m2 g
member m3 g
member m4 g
member m5 g
lend m1 a
reserve m2 a
reserve m3 a
reserve m4 a
lend m1 b
day 5
return m1 a
day 9
day 10
day 17
day 18
weekday 2 closed
holiday 19
holiday 22
look a
lend m2 b
day 24
late
account m1
return m1 b
day 25
return m1 b
lend m1 c
lend m2 b
lend m2 c
lend m3 c
reserve m3 c
reserve m4 c
lend m3 d
day 26
return m3 d
return m2 b
lend m3 b
return m2 c
return m1 c
day 27
lend m4 c
lend m4 d
day 28
day 31
day 33
look c
lend m5 e
lend m4 b
trail m1 m4
trail m4 m1
trail m1 m5
advise m1
advise m2
advise m5
lost m4 d
lost m4 c
return m3 b
shelf
authors
kinds
money
pay m4 100
pay m4 0.50
pay m4 200
pay m4 100
money
find two
find t* q
calendar 20
history m4
history m5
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


def make(name, rng):
    return {"templates": _templates, "jobs": _jobs, "ciphers": _ciphers, "library": _library}[name](rng)


# ------------------------------------------------------------------- big
def _big_templates(rng):
    lines = ["data shop", "goods: ["]
    for k in range(300):
        lines += ["- {", "what: %s%d" % (rng.choice(_WHAT), k), "price: %d" % rng.randint(1, 99999), "kind: k%d" % rng.randint(1, 15), "}"]
    lines += ["]", "end", "template table goods limit", '% for g in goods | group "kind"', "{g.key}: {g.items | size} things",
              '% for item, n in g.items | by "price"', "% let price = item.price * 119 / 100", "% if price > limit and not n % 3 = 0",
              '{n | right 3}. {item.what | pad 12 | upper}{price | money | right 10}{"*" & g.key}', "% else",
              '% prefix "    " & n & ": "', "% call short with item, price", "% end", "% end", "% end",
              '{g.items | pick "price" | sum | money | right 26}', "% end", "end",
              "template short item price", '% join " / "', "{item.what}", "{price + 1}", "{item.kind & (price % 7)}", "% end", "end",
              "template hanoi n a b c", "% if n > 0", "% call hanoi with n - 1, a, c, b", "{a} to {b}", "% call hanoi with n - 1, c, b, a", "% end", "end"]
    lines += ["template primes from to digits", '% join " "', "% for a in digits", "% for b in digits", "% for c in digits",
              "% let n = a * 100 + b * 10 + c", "% let divisors = 0", "% if n > from and n <= to and n > 1", "% for d in digits", "% for e in digits",
              "% let d2 = d * 10 + e", "% if d2 > 1 and d2 < n and n % d2 = 0", "% let divisors = divisors + 1", "% end", "% end", "% end",
              "% if divisors = 0", "{n}", "% end", "% end", "% end", "% end", "% end", "% end", "end"]
    for begin in range(0, 1000, 250):
        lines.append('render primes with %d, %d, "0123456789" | split ""' % (begin, begin + 250))
    for limit in range(0, 45000, 5000):
        lines.append("render table with shop.goods, %d" % limit)
    lines += ['render hanoi with 12, "left", "right", "middle"', 'print shop.goods | by "what" | pick "what" | join " "']
    return _join(lines)


def _big_jobs(rng):
    lines = ["processors 6", "policy rank", "lend on", "lock a", "lock b", "lock c", "box x 20 5", "box y 30 10"]
    lines += ["program maker", "repeat 5", "repeat 100", "work 3", "put x 2", "sleep 5", "again", "again", "end",
              "program user", "repeat 4", "repeat 80", "get x 3", "work 2", "lock a", "work 1", "put y 1", "unlock a", "again", "again", "end",
              "program last", "repeat 100", "get y 1", "lock b", "work 4", "unlock b", "sleep 3", "again", "end",
              "program short", "work 3", "lock c", "work 2", "unlock c", "end",
              "program boss", "repeat 30", "start short", "start short", "work 2", "wait", "sleep 20", "again", "end"]
    for policy in ("rank", "turns", "first", "rank"):
        lines += ["policy " + policy]
        lines += ["start %s %d" % (rng.choice(["maker", "maker", "user", "last", "boss"]), rng.randint(1, 9)) for _ in range(30)]
        for _ in range(6):
            lines += ["run 1200", "chart 60", "show", "waits", "things"]
        lines += ["log on", "run 100", "log off"]
    return _join(lines + ["run 1500", "report"])


def _big_ciphers(rng):
    lines = ["wheel w0 EKMFLGDQVZNTOWYHXUSPAIBRCJ Q", "wheel w1 AJDKSIRUXBLHWTMCQGZNPYFVOE E", "wheel w2 BDFHJLCPRTXVZNYEIWGAKMUSQO V"]
    for _ in range(12):
        lines += ["text model " + _speech(rng, 85), "learn model"]
    lines += ["cipher deep", "square MONARCHY", "wheels ABCDE w0 w1 w2 w1 w0", "columns ZEBRAS", "auto LEMON", "rails 7", "end"]
    for k in range(60):
        key = _key(rng, 6, 6)
        lines += ["text p " + _speech(rng, 85), "lock s deep p", "open o deep s", "print o", "index s 20", "repeats s 3"]
        lines += ["cipher x", ["swap ", "vigenere ", "affine 7 9 "][k % 3].strip() + (" " + key if k % 3 < 2 else ""), "end", "lock s x p"]
        lines += ["break s %s o" % ["swap", "vigenere", "affine"][k % 3], "same o p"]
        if k % 6 == 0:
            lines += ["cipher y", "columns DABEC", "end", "lock s y p", "break s columns o", "print o"]
    lines += ["words"] + [" ".join(_SPEECH[k:k + 12]).upper() for k in range(0, len(_SPEECH), 12)] + ["end"]
    lines += ["fit ABCD CEF GHA", "fit ABC DEFG EB", "fit ABCDE EFB", "list"]
    return _join(lines)


def _big_library(rng):
    """Without errors: every member is only sent to the desk for what is possible."""
    people = ["%s%d" % (who, k) for who in _PEOPLE for k in range(12)]
    lines = ["kind novel 7 9 0.25", "kind film 6 9 1", "group adult 99 100 9999.99", "group pupil 99 40 9999.99"]
    lines += [line for line in _stock(rng, 150, []) if line.startswith("book")]
    lines = [line.replace(" guide ", " novel ") for line in lines]
    copies = {"b%d" % k: 1 for k in range(150)}
    lines = [" ".join(words[:5] + ["1"] + words[6:]) if words[0] == "book" else " ".join(words) for words in (line.split() for line in lines)]
    lines += ["member %s %s" % (who, rng.choice(["adult", "pupil"])) for who in people] + ["weekday 7 closed", "weekday 3 closed"]
    loans, waiting, late = {}, {what: [] for what in copies}, set()      # loans: book -> [member, day of return]

    def lend(who, what, day):
        slow = rng.random() < 0.06
        if slow:
            late.add(who)
        loans[what] = [who, day + (rng.randint(8, 25) if slow else rng.randint(1, 4)), slow]
        lines.append("lend %s %s" % (who, what))

    for day in range(1, 700):
        if day > 1:
            lines.append("day %d" % day)
        if day % 7 not in (0, 3):
            for what in [what for what in loans if loans[what][1] <= day]:
                who, _, slow = loans.pop(what)
                lines.append("return %s %s" % (who, what))
                if slow:
                    late.discard(who)
                    if not any(loan[0] == who and loan[2] for loan in loans.values()):
                        lines.append("pay %s 0.01" % who)
                if waiting[what]:
                    lines.append(("look %s" if rng.random() < 0.1 else "find lem the g* %s*") % what)
                    follower = waiting[what].pop(0)
                    if follower in late:
                        lines.append("cancel %s %s" % (follower, what))
                        waiting[what], rest = [], waiting[what]
                        lines += ["cancel %s %s" % (other, what) for other in rest]
                    else:
                        lend(follower, what, day)
            for _ in range(12):
                who, what = rng.choice(people), rng.choice(sorted(copies))
                if what not in loans and who not in late:
                    lend(who, what, day)
                elif what in loans and loans[what][0] != who and who not in waiting[what] and len(waiting[what]) < 3:
                    waiting[what].append(who)
                    lines.append("reserve %s %s" % (who, what))
        if day % 5 == 0:
            lines += ["late", "advise " + rng.choice(people), "account " + rng.choice(people)]
        if day % 100 == 0:
            lines += ["trail %s %s" % (rng.choice(people), rng.choice(people)), "shelf", "authors", "kinds", "money", "popular 9", "find the g*", "history " + rng.choice(people)]
    return _join(lines)


def big(name, rng):
    return {"templates": _big_templates, "jobs": _big_jobs, "ciphers": _big_ciphers, "library": _big_library}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
