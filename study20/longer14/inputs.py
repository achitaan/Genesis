"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("machine", "lifts", "nonograms", "ledger")
HAND = {}

HAND["machine"] = [
    """program squares
        const COUNT = 3
        load r1, #0
again:  add r1, #1        ; the next number
        load r2, r1
        mul r2, r2
        print r2
        store r2, table
        cmp r1, #COUNT
        jlt again
        halt
table:  data 0, 2 * (COUNT - 1), -1
end
list squares
names squares
load squares
step 3
run 100
regs
profile 2
watch 9
set at 0
run 100
break 1
run 100
run 5
dump 0 11
show 8 10
load cubes
program sum
start:  read r3
        call twice
        push #7
        pop total
        read [r4]
        div r3, [r4]
twice:  add r3, r3
        ret
total:  space 1
end
load sum
input 5 0
step 9
run 9
program wrong
x:      load r1
load:   halt
x:      jump r3
        add r1, 5 $ 3
        move r1, r2
        space 0
x:      halt
end
program late
        load r1, #size
        store r1, there
        jump 990 + 10
end
run 0
break 1000
stop
""",
    "",
    """# nothing

  # more
run 5
run
run 0
run 10000000
run x
step 100
step
break -1
break 1000
watch
clear x
regs 1
set r8 1
set 1000 1
set at x
set r1 10000000
set r1 -10000000
show 5 4
dump 5 4
show 5
dump 1 2 3
profile 0
input
input 1 x
input 5
regs
list
list 3x
list nothing
names nothing
load nothing
load no-thing
end
Run 5
program
halt
end
program 3x
nonsense here
end
program a b
end
program empty
end
list empty
names empty
load empty
program only
# a comment
one: two:
three: const four = one + 4
; nothing here
end ; of it
list only
names only
load only
clear 5
break 5
clear 5
clear 5
watch 0005
clear 5
profile 5
regs
dump 0 999
show 998 999
set at 1000
set at -1
set at 999
run 2
step 2
set 999 100000
set at 999
step 2
run 5
regs
program open
halt
""",
    """program errors
  halt 3
  halt: halt
  r3: halt
  load r1 #3
  load r1, 
  load r1,
  load 5, r1
  load r9, r1
  store r1, #3
  jump r1
  jump #1
  jump [r1]
  jump [x]
  jump [r1
  read #3
  pop #3
  push
  push 3, 4
  a:
  a:
  a: const b = 3
  c: const c = 3
  const load = 3
  const b 3
  const 3 = 3
  const b = 3 = 4
  b: move r1, r2
  b: halt
  data
  data 1,
  data 1, 2 3
  data (1 + 2
  data 1 + + 2
  data - - 2, -(3 * -2)
  data 3 $ 5
  data r1
  data halt
  space
  space 1, 2
  : halt
  3 halt
  x9: 5 halt
  data 3 ! ; nothing ! more
  Halt
  d: e: halt
  const data = r1
  const r1 = 5
end
program two
  const a = b
  halt
  const b = 4
end
program three
  space 0
end
program four
  space 1001
  halt
end
program five
  space 999
  halt
  x:
end
program six
  space 999
  data 1, 2
  data undefined
end
program seven
  const a = 9999999
  const b = a + 1
end
program eight
  a: const b = a * 9999999 * 9999999
  c: space c + 1
  d: space d
  const e = 3163 * 3163
end
program nine
  load r1, #1000
  load r1, #-1
  load r1, 1000
  store r1, x
  data x, 10000000
  data 10000000, x
  data -9999999 - 1
  data 12345678901234567890123
  data 2 * 3 + 4 * (5 - 1), 2 - 3 - 4, -2 * -3
  jump end
  x1: halt
  jump x1 + 989
  jump x1 + 990
end
load five
""",
    """program calc
start: read r0
  read r1
  load r2, r0
  add r2, r1
  print r2
  load r2, r0
  sub r2, r1
  print r2
  load r2, r0
  mul r2, r1
  print r2
  load r2, r0
  div r2, r1
  print r2
  load r2, r0
  rem r2, r1
  print r2
  jump start
end
load calc
input 7 2 -7 2 7 -2 -7 -2 0 5
run 1000
input 3 0
run 1000
run 1000
regs
load calc
input 9999999 1
run 100
load calc
input -9999999 1
run 100
load calc
input 9999 1001
run 100
load calc
input 9
run 100
regs
set at 0
input 2 3
run 5
run 5
step 20
profile 20
""",
    """program jumps
  load r1, #0
again: cmp r1, limit
  jeq equal
  jgt more
  jlt less
back: add r1, #1
  cmp r1, #4
  jle again
  jump out
equal: print #100
  jne out
  jge back
more: print #200
  jge back
  halt
less: print #300
  jle back
  halt
out: load r3, #done
  jump [r3]
  halt
limit: data 2
done: halt
end
list jumps
load jumps
break 1
run 100
run 100
clear 1
run 100
profile 99
load jumps
step 99
set at 0
set r1 -5
step 3
""",
    """program calls
start: load r1, #6
  call fact
  print r2
  push r2
  push here
  pop r3
  pop [r4]
  print 0
  load r7, #1
  push #5
  push #6
  halt
fact: cmp r1, #1
  jgt deeper
  load r2, #1
  ret
deeper: push r1
  sub r1, #1
  call fact
  pop r1
  mul r2, r1
  ret
here: data -77
end
load calls
watch 0
watch 999
run 1000
clear 999
run 1000
step 9
regs
dump 985 999
program odd
  ret
end
load odd
step 1
set r7 -1
step 1
set r7 999
set 999 5000
step 3
regs
set at 0
set r7 0
set 0 1600005
step 1
set 0 1800005
step 1
set 0 1900004
step 2
set 0 1930007
set at 0
set r7 999
set 999 42
step 1
dump 990 999
set 0 1920007
set at 0
set r7 5
step 1
load odd
set r2 1000
set 0 131002
step 1
set 0 212003
step 1
set r2 -5
set 0 930002
step 1
set 0 1130002
step 1
set 0 231002
step 1
set 0 2030002
input 5
step 1
regs
""",
    """program words
  halt
end
load words
set 0 1
set 1 -1
set 2 100000
set 3 140000
set 4 108000
set 5 120008
set 6 200000
set 7 220003
set 8 920000
set 9 901000
set 10 910999
set 11 1700001
set 12 1710000
set 13 2110000
set 14 2199999
set 15 2200000
set 16 9999999
set 17 1910005
set 18 1900005
set 19 1930005
set 20 850000
set 21 2137007
set 22 1000
show 0 23
dump 0 25
dump 3 3
dump 100 200
run 5
set at 1
run 5
set at 15
step 3
set at 2
run 3
regs
program self
loop: add r0, #1
  load r1, loop
  add r1, #1
  store r1, loop
  cmp r0, #30
  jlt loop
  print r0
end
load self
watch 0
run 100
run 100
clear 0
run 100
show 0 7
profile 3
break 0
run 1
step 9
set r3 5
set 5 5
break 5
set at 5
run 10
""",
]

HAND["lifts"] = [
    """building 6
lift A 1 6 2 2
lift B 1 4 8 1
log all
person 1 1 6
person 2 1 4
stream 3 1 3 5 1
person 5 3 3
person 5 4 9
run 9
show
where 2
where 3
predict 5
log A
run 27
besthome B
home B 3
person 60 2 1
close B
person 28 4 3
log none
finish
where 4
report
floors
slowest 2
waits 10
run 40
close A
person 70 4 5
finish
show
fly 3
""",
    "",
    """# nothing
show
run 5
run
run 0
run 100001
lift A 1 2 3
lift A 1 2 3 4
lift a 1 2 3 4
lift A 0 2 3 4
lift A 1 41 3 4
lift A 1 2 21 4
lift A 1 2 0 4
lift A 1 2 3 10
building
building 1
building 41
building 5
show
report
floors
slowest 1
waits 5
finish
where 1
predict 1
predict 0
besthome A
besthome AB
home A 6
home A 5
log A
log everything
log all
log none
open A
close A
person 1 1 2
person 1 1 6
person 1 7 6
person 1 2 2
person 0 1 2
stream 1 1001 1 1 2
stream 1 1 501 1 2
stream 1 1 0 1 2
stream 1 0 1 1
lift A 3 3 1 1
lift A 4 3 1 1
lift A 6 7 1 1
lift A 5 9 1 1
lift A 2 4 1 1
lift A 2 4 1 1
lift B 1 5 1 1
lift C 1 5 1 1
lift D 1 5 1 1
lift E 1 5 1 1
lift F 1 5 1 1
lift G 1 5 1 1
lift H 1 5 1 1
lift H 1 5 1 1
lift I 1 5 1 1
home A 1
home A 5
home A 4
home Z 4
open A
close A
close A
open A
report
run 3
person 3 1 5
person 4 1 5
stream 5 0 1 1 5
stream 5 0 2 1 5
show
where 5
building 5
where 1
show
Show
""",
    """building 4
lift A 1 2 1 1
lift B 3 4 1 1
person 5 1 4
person 5 2 3
person 5 1 2
close A
where 1
predict 1
finish
run 7
where 1
predict 1
besthome B
finish
log all
open A
where 1
predict 1
finish
where 1
predict 1
report
floors
slowest 5
""",
    """building 9
lift A 1 9 1 1
log all
stream 1 0 4 3 7
person 1 5 1
person 2 4 9
run 6
show
home A 5
run 20
show
close A
show
where 4
person 25 9 1
finish
show
report
run 60
show
lift B 1 9 3 2
where 4
show
finish
waits 7
slowest 50
floors
report
open A
person 100 9 1
log B
finish
""",
    """building 12
lift U 1 12 6 1
lift V 1 6 4 2
lift W 6 12 4 2
home U 6
home V 1
home W 9
stream 1 3 20 1 12
stream 10 2 15 6 1
stream 15 5 9 12 6
stream 20 0 7 4 5
run 30
show
besthome U
besthome W
predict 20
predict 51
where 51
run 45
show
report
close U
show
run 80
show
report
open U
finish
report
floors
slowest 6
waits 10
waits 1000
waits 45
""",
    """building 40
lift Q 1 40 20 1
lift R 20 40 2 3
log Q
person 5 40 1
person 50 30 35
person 50 30 25
person 50 1 40
run 49
show
finish
log none
where 1
where 2
where 3
person 200 20 40
person 200 40 20
predict 5
predict 6
run 200
where 5
run 201
where 5
show
person 202 21 22
run 202
close R
where 7
show
finish
report
besthome Q
person 400 20 21
besthome Q
run 402
besthome Q
run 440
besthome Q
""",
    """building 9
lift A 1 9 2 1
lift B 1 9 1 1
log all
person 1 7 8
run 4
person 5 1 2
person 5 1 3
close A
open A
run 6
show
where 2
finish
""",
]

HAND["nonograms"] = [
    """puzzle 5 4
columns 2, 1 1, 2, 1a 1, 1a
show
rows 3, 1 2a, 1 1, 2
line row 2
enter row 1
lines
undo 2
picture
  .X..Xa
  XX.aab
  .X.X..
end
clues
line row 2
set 1 6 .
check
undo 1
solve
show
mirror
turn
show
puzzle 3 3
columns 1, 1, 1
rows 1, 1, 1
probe
count 3
count 6
solution 2
set 1 3 .
common 5
picture
  XX
  X.X
end
columns 1, 2
columns 1, 4, 0
rows 1, 0 2, 1
set 1 1 a
line column 4
sove
""",
    "",
    """# nothing

show
puzzle
puzzle 5
puzzle 0 5
puzzle 5 26
puzzle 5 x
columns
columns 1
columns 1, x
columns 26
columns 0a
columns 1d
columns 1,,2
columns ,
columns 0 1
columns 0 0
columns 1 , 1
rows 1a
puzzle 3 2
columns
columns 1, 1
columns 1, 1, 1, 1
columns 1 1, 2, 3
columns 1a 1, 2, 3
rows 1 1 1, 1
rows 4, 1
rows 1 1 1b, 1
show
clues
undo 1
lines
rows 1 1, 01
turn
columns 1a1, 1, 1
columns 1 1a, 1, 0
rows 1 1, 2
clues
show
set 1 1
set 3 1 X
set 1 4 X
set 3 4 X
set 26 1 X
set 1 1 x
set 1 1 b
set 1 1 a
set 1 1 ?
set 1 1 XX
line row 3
line column 4
line diagonal 1
line row 26
line row
enter row 3
enter column 4
undo 0
undo 100
undo 4
undo 2
undo 1
count 0
count 1001
solution 0
solution 101
common 1
common 2
solution 1
count 1
check
check 1
solve
Solve
""",
    """picture
end
picture now
.X
end
picture
.X
.Y
...
end
picture
.X
X.X
.Y
end
picture
.X
X X
end
picture
XXXXXXXXXXXXXXXXXXXXXXXXXX
end
picture
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
X
end
clues
picture
.
end
clues
show
probe
show
undo 1
solve
probe
count 1
picture
abcX
  ab.c
# not a row

X..X
end
clues
count 10
solution 1
common 10
solve
show
turn
show
turn
turn
turn
show
mirror
show
clear
show
undo 7
show
undo 8
picture
X
""",
    """puzzle 4 4
columns 1, 1, 1, 1
rows 1, 1, 1, 1
count 24
count 23
common 24
common 23
solution 1
solution 24
solution 25
probe
set 1 1 X
set 2 2 X
probe
show
check
count 5
common 5
solve
undo 1
set 2 2 .
set 2 3 .
set 2 4 .
set 2 1 .
check
probe
lines
show
undo 1
set 1 1 .
enter row 2
enter row 1
set 1 1 X
set 1 2 X
enter row 1
enter column 1
count 3
common 3
solution 1
solve
""",
    """picture
..XXX...
.X...X..
X.a.a.X.
X.....X.
X.bbb.X.
.X...X..
..XXX..c
end
clues
line row 1
line column 4
enter column 4
enter row 3
show
lines
show
probe
solve
check
count 10
turn
mirror
clues
show
undo 5
show
undo 2
line row 7
""",
    """puzzle 25 1
columns 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1
rows 1 1 1 1 1 1 1 1 1 1 1 1 1
line row 1
line column 1
show
solve
puzzle 25 1
columns 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0
rows 1 1 1 1 1 1 1 1 1 1 1
line row 1
lines
puzzle 25 2
columns 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
rows 1 2 1a 1a 3 2b, 25
line row 1
line row 2
check
lines
clear
line column 2
count 5
solution 1
common 2
probe
puzzle 5 5
columns 5, 1 1, 1 1 1, 2 1, 1a 3
rows 5, 1 2, 3, 1 1, 5
solve
solve
clear
probe
check
count 100
puzzle 4 4
columns 1 1, 1 1, 2, 1
rows 1, 2, 1 1, 2
check
probe
solve
count 9
solution 1
common 9
""",
]

HAND["ledger"] = [
    """open assets:bank
open assets:cash
open costs:food
open costs:rent
open costs:food:fruit
open income:fees
open equity:start
open income:gifts:big
entry 01-02 Opening of the year
  assets:bank 1500
  assets:cash 80.50
  equity:start
end
move 01-05 assets:bank costs:rent 450 Rent of the hall
repeat 2 3
move 01-17 assets:cash costs:food:fruit 12.35 Apples and pears
share 02-10 assets:bank 100 costs:food 1 costs:food:fruit 1 costs:rent 1 = Big shopping
move 02-28 income:fees assets:bank 900.00 Fees of the members
entry 02-31 Wrong
  assets:bank 12.5
  assets:gold 12
  assets:cash
  costs:food
end
entry 02-31 Off
  assets:bank 12
  assets:cash -11.99
end
show 7
balance 02-28
trial 01-31
register costs:food 02-01 12-31
result 01-01 02-28
months assets:bank
budget costs:food 40
budget income:fees 500
compare 1 2
find account costs:food over 20
settle assets:bank 02-28 1900
show 8
cancel 8
cancel 6
close 2
cancel 5
move 02-28 assets:cash assets:bank 5 Coins
rename costs:food meals
shut costs:meals
shut costs:meals:fruit
repeat 8 11
pay 3
""",
    "",
    """# nothing

open
open bank
open assets
open assets:Bank
open assets:bank:
open assets::x
open assets:1bank
open assets:abcdefghijkl
open assets:abcdefghijklm
open assets:a:b:c:d
open assets:a
open assets:a:b
open assets:a:b:c
open assets:a:b:c:d
open assets:a:b:c:d:e
shut assets
shut assets:x
shut assets:a
shut assets:a:b:c:d
open assets:a:b:c:d
shut assets:a:b:c:d
shut assets:a:b:c:d
shut assets:a:b:c
shut assets:a:b
shut assets:a
open assets:a:b
move 01-01 assets:a costs 5 x
move 01-01 costs assets:q 5 x
move 01-01 assets:a costs:q 5 x
open assets:a
rename assets b
rename assets:x b
rename assets:a B
rename assets:a a
rename assets:a abcdefghijkl
rename assets:a c
rename assets:c:b x1
trial 12-31
balance 12-31
result 01-01 12-31
months costs
register costs 01-01 12-31
register costs 02-01 01-31
register costs 02-01 01-32
register costs 13-01 01-32
register costs 00-01 01-32
register costs 01-00 1-3
register costs:x 01-01 01-01
result 02-01 01-31
result 02-01
compare 1 2
compare 2 1
compare 0 1
compare 13 1
compare 1
budget assets 5
budget costs:q 5
budget costs -5
budget costs 0
budget costs 5
budget income 7.50
compare 01 012
show 1
show 0
cancel 1
repeat 1 1
repeat 1 12
repeat 1
close 0
close 13
close 3
close 2
close 3
move 03-31 costs assets 5 x
share 03-31 costs 5 assets 1 = x
entry 03-31 x
nothing at all
end
move 04-31 costs assets 5 x
Move 04-31 costs assets 5 x
""",
    """move 01-01 costs assets
move 01-01 costs assets 5
move 1-01 costs assets 5 x
move 01-01 costs assets 0 x
move 01-01 costs assets 0.00 x
move 01-01 costs assets 1.5 x
move 01-01 costs assets 1.500 x
move 01-01 costs assets .50 x
move 01-01 costs assets -.50 x
move 01-01 costs assets +5 x
move 01-01 costs assets 10000000 x
move 01-01 costs assets 9999999.99   as   much   as possible
move 01-01 assets assets 1 x
move 01-01 costs assets -00.05 less = than nothing
show 1
show 2
share 01-01 costs 5
share 01-01 costs 5 assets 1
share 01-01 costs 5 assets 1 =
share 01-01 costs 5 = x
share 01-01 costs 5 assets = x
share 01-01 costs 5 assets 1 debts = x
share 01-01 costs -5 assets 1 = x
share 01-01 costs 5 assets 0 = x
share 01-01 costs 5 assets 1001 = x
share 01-01 costs 5 assets:u 1 costs:v 2 = x
share 01-01 costs 0.05 assets 1 debts 1 equity 1 = five = cents
show 3
share 01-01 costs 0.01 assets 1 debts 1 equity 1 = one cent
show 4
share 01-01 costs 0.01 assets 1 debts 1 equity 2 = one cent
show 5
share 01-01 costs 100 costs 3 costs 3 income 1 debts 7 = big
show 6
entry
entry 01-01
entry 01-01 x
end
entry 01-32 x
costs 5
end
entry 01-01 x
costs 5
end
entry 01-01 x
costs
end
entry 01-01 x
costs 5
assets -5
debts
end
entry 01-01 x
costs 5
assets -4
debts -2
end
entry 01-01 x
costs 5 5
assets 5.5
asset 5
assets:u 7
debts
costs
equity
end now
income
end
entry 01-01 no lines at all
debts
equity
end
entry 01-01 good
costs 2.50
assets 2.50
debts
end
show 7
trial 01-01
balance 01-01
result 01-01 01-01
entry 01-01 open
costs 5
""",
    """open assets:bank
open costs:food
open costs:food:meat
open costs:rent
open income:fees
move 01-31 income:fees assets:bank 20 Fee Anna
move 01-15 income:fees assets:bank 20 Fee Bert
move 02-15 income:fees assets:bank 30 Fee Carl
move 01-20 assets:bank costs:food 12.50 Lunch
move 02-20 assets:bank costs:food:meat 7.50 More lunch
move 03-01 assets:bank costs:rent 40 Rent
settle assets:bank 01-31 40
show 1
settle assets:bank 01-31 27.50
show 1
cancel 1
settle assets:bank 03-31 60
settle assets:bank 03-31 57.50
settle assets:bank 03-31 50
settle assets:bank 02-28 100
settle assets:x 02-28 100
settle assets:bank 02-28 0
register assets:bank 01-01 12-31
register costs:food 02-01 02-28
months costs
months assets:bank
months income
find word lunch
find word LUNCH over 7.50
find over -1 from 01-20 to 02-15
find account costs account assets
find account assets:x
find account assets:x to 5
find
find word
find day 5
find word lunch over
find word nothing
repeat 6 9
repeat 6 10
repeat 6 1
cancel 7
cancel 7
repeat 7 1
show 7
budget costs 60
budget costs:food 10
budget costs:food:meat 5
budget income:fees 30
compare 1 3
compare 1 12
rename costs:food meals
compare 2 2
balance 12-31
trial 12-31
result 02-01 12-31
move 04-01 costs:meals:meat assets:bank 17.50 Refund
compare 1 4
move 04-01 costs:meals assets:bank 12.50 Refund
shut costs:meals
shut costs:meals:meat
move 04-02 costs:meals:meat costs 10 Moved
shut costs:meals:meat
shut costs:meals
rename costs:meals food
open costs:food:meat
repeat 5 1
cancel 5
close 2
cancel 2
repeat 2 1
close 4
repeat 6 2
open costs:food
repeat 4 3
result 01-01 12-31
""",
    """open assets:bank
move 02-01 equity assets:bank 1 a
move 02-01 equity assets:bank 2 b
move 02-01 equity assets:bank 3 c
move 02-01 equity assets:bank 4 d
move 02-01 equity assets:bank 5 e
move 02-01 equity assets:bank -5 f
move 02-01 equity assets:bank 6 g
settle assets:bank 02-01 10
show 5
show 6
settle assets:bank 02-01 10
settle assets:bank 01-01 10
settle assets:bank 01-01 11
settle assets:bank 02-01 16
settle assets:bank 02-01 16
move 02-02 assets:bank assets:bank:x 5 x
open assets:bank:x
move 02-02 assets:bank assets:bank:x 5 x
settle assets:bank 02-02 11
settle assets:bank:x 02-02 5
entry 03-01 many
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 2
assets:bank 2
assets:bank 2
assets:bank 2
assets:bank 3
assets:bank 3
assets:bank 3
assets:bank 3
assets:bank 4
assets:bank 4
assets:bank 4
assets:bank 4
equity
end
settle assets:bank 03-01 29
show 9
register assets:bank 03-01 03-01
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
move 03-01 assets:bank equity 1 x
settle assets:bank 03-01 100
entry 03-02 more
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
assets:bank 1
equity
end
settle assets:bank 03-02 100
settle assets:bank 03-01 27
settle assets:bank 02-28 11
move 01-05 assets:bank equity 1 early
months assets
balance 03-01
cancel 9
trial 03-01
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
    kept = ("program", "picture", "entry", "end")
    return [_corrupt(line, rng) if rng.random() < chance and not line.startswith(kept) else line for line in lines]


# --------------------------------------------------------------- machine
_SORT = """start:  load r1, #0
outer:  load r2, #0
inner:  load r3, #items
        add r3, r2
        load r4, r3
        add r4, #1
        load r5, [r3]
        cmp r5, [r4]
        jle fine
        load r6, [r4]
        store r6, [r3]
        store r5, [r4]
fine:   add r2, #1
        cmp r2, #SIZE - 1
        jlt inner
        add r1, #1
        cmp r1, #SIZE
        jlt outer
        load r1, #0
show:   load r2, #items
        add r2, r1
        print [r2]
        add r1, #1
        cmp r1, #SIZE
        jne show
        halt"""
_SIEVE = """        load r1, #2
next:   load r2, #marks
        add r2, r1
        load r3, [r2]
        cmp r3, #0
        jne after
        print r1
        load r4, r1
strike: cmp r4, #MOST
        jgt after
        load r2, #marks
        add r2, r4
        store r1, [r2]
        add r4, r1
        jump strike
after:  add r1, #1
        cmp r1, #MOST
        jle next
        halt
marks:  space MOST + 1"""
_COLLATZ = """start:  read r1
        load r2, #0
turn:   cmp r1, #1
        jeq done
        call one
        add r2, #1
        jump turn
done:   print r2
        jump start
one:    push r1
        rem r1, #2
        cmp r1, #0
        pop r1
        jne odd
        div r1, #2
        ret
odd:    mul r1, #3
        add r1, #1
        ret"""


def _machine_expr(rng, names, depth=0):
    roll = rng.random()
    if roll < 0.4 or depth > 2:
        return str(rng.randint(0, 30))
    if roll < 0.65 and names:
        return rng.choice(names)
    if roll < 0.75:
        return "(%s)" % _machine_expr(rng, names, depth + 1)
    if roll < 0.8:
        return "-" + _machine_expr(rng, names, 3)
    return "%s %s %s" % (_machine_expr(rng, names, depth + 1), rng.choice("++-*"), _machine_expr(rng, names, depth + 1))


def _machine_random(rng):
    """A program of random instructions with a loop around it."""
    names = ["cells", "loop", "K"]
    spots = ["r1", "r2", "r3", "r4", "cells", "cells + 1", "cells + K", "[r5]", "[r6]"]
    lines = ["const K = %d" % rng.randint(2, 6), "load r5, #cells", "load r6, #cells + K", "load r0, #%d" % rng.randint(2, 9), "loop:"]
    count = rng.randint(6, 16)
    skips = {}
    for k in range(count):
        for label in skips.pop(k, []):
            lines.append(label + ":")
            names.append(label)
        roll = rng.random()
        value = rng.choice(spots + ["#%d" % rng.randint(0, 40), "#K", "#" + _machine_expr(rng, names)])
        if roll < 0.55:
            lines.append("%s r%d, %s" % (rng.choice(["load", "add", "add", "sub", "mul", "div", "rem", "cmp"]), rng.randint(1, 4), value))
        elif roll < 0.68:
            lines.append("store r%d, %s" % (rng.randint(1, 4), rng.choice(spots)))
        elif roll < 0.8:
            lines.append("print " + value)
        elif roll < 0.85:
            lines.append("read " + rng.choice(spots))
        elif roll < 0.9:
            lines += ["push " + value, "pop " + rng.choice(spots)]
        else:
            label = "skip%d" % k
            lines += ["cmp r%d, %s" % (rng.randint(1, 4), value), "%s %s" % (rng.choice(["jeq", "jne", "jlt", "jgt", "jle", "jge"]), label)]
            skips.setdefault(rng.randint(k + 1, count), []).append(label)
    for labels in skips.values():
        lines += [label + ":" for label in labels]
    lines += ["sub r0, #1", "cmp r0, #0", "jgt loop", "halt",
              "cells: data " + ", ".join(_machine_expr(rng, names) for _ in range(rng.randint(2, 6))), "space %d" % rng.randint(2, 8)]
    if rng.random() < 0.3:
        lines[rng.randrange(len(lines))] += rng.choice([" ; remark", " 5", ", r1", " x", " - 1", " @"])
    return lines


def _machine(rng):
    lines, loaded = [], []
    for number in range(rng.randint(1, 3)):
        kind = rng.randrange(6)
        name = rng.choice(["one", "two", "main"])
        if kind == 0:
            size = rng.randint(3, 9)
            body = ["const SIZE = %d" % size] + _SORT.split("\n")
            body.append("items: data " + ", ".join(str(rng.randint(-50, 50)) for _ in range(size)))
        elif kind == 1:
            body = ["const MOST = %d" % rng.randint(10, 60)] + _SIEVE.split("\n")
        elif kind == 2:
            body = _COLLATZ.split("\n")
        else:
            body = _machine_random(rng)
        if rng.random() < 0.25:
            body = _damage(body, rng, 0.1)
        lines += ["program " + name] + body + ["end"]
        loaded.append(name)
        lines += rng.sample(["list " + name, "names " + name], rng.randint(0, 2)) + ["load " + name]
        cells = rng.randint(8, 30)
        for _ in range(rng.choice([8, 12, 20])):
            word = rng.choice(["run"] * 5 + ["step"] * 4 + ["input", "break", "watch", "clear", "regs", "set", "set", "show",
                                                           "dump", "profile", "load"])
            cell = rng.randint(0, cells)
            if word == "run":
                lines.append("run %d" % rng.choice([5, 20, 100, 2000]))
            elif word == "step":
                lines.append("step %d" % rng.randint(1, 12))
            elif word == "input":
                lines.append("input " + " ".join(str(rng.randint(-5, 60)) for _ in range(rng.randint(1, 5))))
            elif word in ("break", "watch", "clear"):
                lines.append("%s %d" % (word, cell))
            elif word == "set":
                lines.append("set %s %d" % (rng.choice(["at", "at", "r%d" % rng.randint(0, 7), cell]), rng.randint(0, 40)))
            elif word in ("show", "dump"):
                lines.append("%s %d %d" % (word, cell, cell + rng.randint(0, 25)))
            elif word == "profile":
                lines.append("profile %d" % rng.randint(1, 8))
            elif word == "load":
                lines.append("load " + rng.choice(loaded))
            else:
                lines.append(word)
    return _join([line if line.startswith(("program", "end")) else _corrupt(line, rng) if rng.random() < 0.02 else line
                  for line in lines])


# ----------------------------------------------------------------- lifts
def _lifts(rng):
    lines = []
    floors = rng.randint(4, 14)
    lines.append("building %d" % floors)
    names = []
    for _ in range(rng.randint(1, 4)):
        name = rng.choice("ABCDEFGH")
        low, high = (1, floors) if rng.random() < 0.6 else sorted(rng.sample(range(1, floors + 1), 2))
        lines.append("lift %s %d %d %d %d" % (name, low, high, rng.randint(1, 6), rng.randint(1, 4)))
        names.append(name)
    if rng.random() < 0.6:
        lines.append("log " + rng.choice(["all", rng.choice(names)]))
    now = persons = 0
    for _ in range(rng.choice([15, 25, 35])):
        word = rng.choice(["person"] * 8 + ["stream", "stream"] + ["run"] * 7 + ["show"] * 4 + [
            "where", "where", "predict", "predict", "besthome", "report", "report", "floors", "slowest", "waits", "close", "open", "home",
            "log", "lift", "finish"])
        name = rng.choice(names)
        if word == "person":
            lines.append("person %d %d %d" % (now + rng.randint(1, 15), rng.randint(1, floors), rng.choice([1, 1, rng.randint(1, floors)])))
            persons += 1
        elif word == "stream":
            count = rng.randint(2, 8)
            start, target = rng.sample(range(1, floors + 1), 2)
            lines.append("stream %d %d %d %d %d" % (now + rng.randint(1, 15), rng.randint(0, 6), count, start, target))
            persons += count
        elif word == "run":
            now += rng.randint(1, 25)
            lines.append("run %d" % now)
        elif word in ("where", "predict"):
            lines.append("%s %d" % (word, rng.randint(1, persons + 1)))
        elif word in ("close", "open", "besthome"):
            lines.append("%s %s" % (word, name))
        elif word == "home":
            lines.append("home %s %d" % (name, rng.randint(1, floors)))
        elif word == "log":
            lines.append("log " + rng.choice(["all", "none", name]))
        elif word == "slowest":
            lines.append("slowest %d" % rng.randint(1, 6))
        elif word == "waits":
            lines.append("waits %d" % rng.randint(3, 20))
        elif word == "lift":
            name = rng.choice("ABCDEFGH")
            lines.append("lift %s 1 %d %d %d" % (name, rng.randint(2, floors), rng.randint(1, 6), rng.randint(1, 3)))
            names.append(name)
        elif word == "finish":
            lines.append(word)
            now += 60
        else:
            lines.append(word)
    lines += ["show", "finish", "report", "floors", "slowest 3", "waits 10"]
    return _join(_damage(lines, rng, 0.03))


# ------------------------------------------------------------- nonograms
def _picture(rng, width, height, colours, density):
    """A random picture that is made of small patches rather than single cells."""
    rows = [["." for _ in range(width)] for _ in range(height)]
    while sum(cell != "." for row in rows for cell in row) < density * width * height:
        colour = rng.choice(colours)
        r, c = rng.randrange(height), rng.randrange(width)
        for y in range(r, min(height, r + rng.randint(1, 3))):
            for x in range(c, min(width, c + rng.randint(1, 4))):
                rows[y][x] = colour
    return ["".join(row) for row in rows]


def _clues_of(rows, rng):
    """The clues of a picture as texts."""
    texts = []
    for row in rows:
        items, before = [], "."
        for cell in row:
            if cell != "." and cell == before:
                items[-1][0] += 1
            elif cell != ".":
                items.append([1, cell])
            before = cell
        if items and rng.random() < 0.01:
            items[0][0] += 1
        texts.append(" ".join("%d%s" % (size, "" if cell == "X" else cell) for size, cell in items) or "0")
    return ", ".join(texts)


def _nonograms(rng):
    lines = []
    for _ in range(rng.randint(1, 3)):
        width, height = rng.randint(3, 10), rng.randint(3, 10)
        colours = rng.choice(["X", "X", "X", "XXa", "Xab", "abcX"])
        rows = _picture(rng, width, height, colours, rng.choice([0.4, 0.5, 0.6]))
        if rng.random() < 0.5:
            lines += ["picture"] + rows + ["end"]
        else:
            lines += ["puzzle %d %d" % (width, height), "columns " + _clues_of(zip(*rows), rng), "rows " + _clues_of(rows, rng)]
        lines.append(rng.choice(["clues", "show"]))
        for _ in range(rng.choice([8, 12, 18])):
            word = rng.choice(["set", "set", "line", "line", "line", "enter", "enter", "lines", "probe", "solve", "check", "check",
                               "count", "solution", "common", "turn", "mirror", "undo", "undo", "undo", "clear", "show", "show"])
            side = rng.choice(["row", "column"])
            index = rng.randint(1, height if side == "row" else width)
            if word == "set":
                r, c = rng.randint(1, height), rng.randint(1, width)
                lines.append("set %d %d %s" % (r, c, rows[r - 1][c - 1] if rng.random() < 0.8 else rng.choice("?.X" + colours)))
            elif word in ("line", "enter"):
                lines.append("%s %s %d" % (word, side, index))
            elif word == "count":
                lines.append("count %d" % rng.choice([1, 5, 20]))
            elif word == "common":
                lines.append("common %d" % rng.choice([2, 10, 20]))
            elif word == "solution":
                lines.append("solution %d" % rng.randint(1, 3))
            elif word == "undo":
                lines.append("undo %d" % rng.randint(1, 3))
            else:
                lines.append(word)
        lines += ["show", "solve", "show"]
    return _join(_damage(lines, rng, 0.03))


# ---------------------------------------------------------------- ledger
_PATHS = """assets:bank assets:cash assets:bank:savings debts:loan debts:bills equity:start income:fees income:sales income:sales:cakes
income:gifts costs:rent costs:food costs:food:fruit costs:food:drinks costs:travel costs:travel:train costs:paper""".split()
_TEXT = "Rent Fees of the members for new chairs Apples and juice Train to town Paper Gift from Anna Cake sale Big lunch Summer party".split()


def _money(rng, most=300):
    cents = rng.choice([0, 0, 50, 25, rng.randint(1, 99)])
    return "%d.%02d" % (rng.randint(1, most), cents) if cents or rng.random() < 0.3 else str(rng.randint(1, most))


def _date(rng, first=1, last=12):
    return "%02d-%02d" % (rng.randint(first, last), rng.randint(1, 28))


def _text(rng):
    return " ".join(rng.choice(_TEXT) for _ in range(rng.randint(1, 4)))


def _entry(rng, paths, date):
    count = rng.randint(2, 5)
    lines = ["entry %s %s" % (date, _text(rng))]
    if rng.random() < 0.7:
        body = ["  %s %s%s" % (rng.choice(paths), rng.choice(["", "", "-"]), _money(rng)) for _ in range(count - 1)]
        body.insert(rng.randint(0, len(body)), "  " + rng.choice(paths))
    else:
        amounts = [rng.randint(1, 200) * rng.choice([1, -1]) for _ in range(count - 1)]
        amounts.append(-sum(amounts) + (rng.random() < 0.2))
        body = ["  %s %d" % (rng.choice(paths), amount) for amount in amounts]
    return lines + body + ["end"]


def _span(rng):
    first, last = sorted(rng.choices(range(1, 13), k=2))
    return "%02d-01 %02d-31" % (first, last)


def _ledger(rng):
    paths = [path for path in _PATHS if rng.random() < 0.8] or ["assets:bank"]
    lines = ["open " + path for path in paths]
    paths = [path for path in paths if path.count(":") < 2 or path.rpartition(":")[0] in paths] + ["costs", "assets"]
    settled = 0
    for _ in range(rng.choice([25, 35, 45])):
        word = rng.choice(["entry"] * 5 + ["move"] * 9 + ["share"] * 3 + [
            "repeat", "repeat", "cancel", "cancel", "settle", "settle", "show", "show", "find", "find", "balance", "balance", "trial",
            "register", "register", "result", "months", "budget", "budget", "compare", "close", "shut", "rename", "open"])
        path = rng.choice(paths)
        if word == "entry":
            lines += _entry(rng, paths, _date(rng))
        elif word == "move":
            lines.append("move %s %s %s %s %s" % (_date(rng), path, rng.choice(paths), _money(rng), _text(rng)))
        elif word == "share":
            pairs = " ".join("%s %d" % (rng.choice(paths), rng.randint(1, 9)) for _ in range(rng.randint(1, 4)))
            lines.append("share %s %s %s %s = %s" % (_date(rng), path, _money(rng), pairs, _text(rng)))
        elif word == "repeat":
            lines.append("repeat %d %d" % (rng.randint(1, 12), rng.randint(1, 6)))
        elif word in ("cancel", "show"):
            lines.append("%s %d" % (word, rng.randint(1, 15)))
        elif word == "settle":
            settled += 1
            wanted = str(rng.randint(5, 60))
            spot = "assets:s%d" % settled
            lines += ["open " + spot]
            for _ in range(rng.randint(3, 9)):
                lines.append("move %s equity %s %s%d %s" % (_date(rng), spot, rng.choice(["", "", "", "-"]), rng.randint(1, 20), _text(rng)))
            lines += ["settle %s %s %s" % (spot, _date(rng, 9), wanted), "settle %s 12-31 %d" % (spot, rng.randint(5, 80))]
        elif word == "find":
            tests = rng.sample(["word " + rng.choice(_TEXT), "word " + rng.choice(_TEXT).lower(), "account " + path, "from " + _date(rng),
                                "to " + _date(rng), "over " + _money(rng)], rng.randint(1, 2))
            lines.append("find " + " ".join(tests))
        elif word in ("balance", "trial"):
            lines.append("%s %s" % (word, _date(rng, 3)))
        elif word == "register":
            lines.append("register %s %s" % (rng.choice([path, path.split(":")[0]]), _span(rng)))
        elif word == "result":
            lines.append("result " + _span(rng))
        elif word == "months":
            lines.append("months " + rng.choice([path, path.split(":")[0]]))
        elif word == "budget":
            lines.append("budget %s %s" % (rng.choice([p for p in paths if p[0] in "ci"]), _money(rng, 100)))
        elif word == "compare":
            lines.append("compare %d %d" % tuple(sorted(rng.choices(range(1, 13), k=2))))
        elif word == "close":
            lines.append("close %d" % rng.randint(1, 4))
        elif word == "rename":
            lines.append("rename %s %s" % (path, rng.choice(["other", "new2", "misc"])))
        else:
            lines.append("%s %s" % (word, path))
    lines += ["balance 12-31", "trial 12-31", "result 01-01 12-31", "months assets", "compare 1 12"]
    return _join(_damage(lines, rng, 0.03))


def make(name, rng):
    return {"machine": _machine, "lifts": _lifts, "nonograms": _nonograms, "ledger": _ledger}[name](rng)


# ------------------------------------------------------------------- big
def _big_machine(rng):
    lines = ["program sort", "const SIZE = 250"] + _SORT.split("\n") + ["items:"]
    for _ in range(25):
        lines.append("data " + ", ".join(str(rng.randint(-999999, 999999)) for _ in range(10)))
    lines += ["end", "program sieve", "const MOST = 900"] + _SIEVE.split("\n") + ["end", "program collatz"] + _COLLATZ.split("\n") + ["end"]
    lines += ["load sort", "run 9999999", "regs", "profile 10", "load sieve", "break 15"]
    lines += ["run 300"] * 20 + ["clear 15", "run 9999999", "profile 10", "load collatz"]
    for _ in range(36):
        lines += ["input " + " ".join(str(rng.randint(100, 9000)) for _ in range(12)), "run 9999999", "profile 5"]
    return _join(lines)


def _big_lifts(rng):
    lines = ["building 30", "lift A 1 30 12 1", "lift B 1 30 12 1", "lift C 1 15 8 2", "lift D 15 30 8 2", "lift E 1 30 4 1"]
    for part in range(60):
        begin = part * 400 + 1
        for _ in range(14):
            start, target = rng.sample(range(1, 31), 2)
            if rng.random() < 0.4:
                start = 1
                target = rng.randint(2, 30)
            lines.append("stream %d %d %d %d %d" % (begin + rng.randint(0, 200), rng.randint(5, 40), rng.randint(3, 10), start, target))
        lines += ["predict %d" % (part + 1)] if part < 1 else []
        lines += ["besthome D"] if part in (5, 15) else []
        lines += ["run %d" % (begin + 250), "show", "report", "run %d" % (begin + 399), "home %s %d" % (rng.choice("ABE"), rng.randint(1, 30))]
    lines += ["finish", "report", "floors", "slowest 50", "waits 10"]
    return _join(lines)


def _big_nonograms(rng):
    lines = []
    for number in range(12):
        rows = _picture(rng, 22, 20, ["X", "Xa", "Xab"][number % 3], 0.6)
        lines += ["picture"] + rows + ["end", "clues", "lines", "show", "count 3", "check", "turn", "clear", "lines", "show"]
    return _join(lines)


def _valid_entry(rng, paths, date):
    amounts = [rng.randint(1, 20000) for _ in range(rng.randint(1, 4))]
    lines = ["entry %s %s" % (date, _text(rng))]
    lines += ["  %s %d.%02d" % (rng.choice(paths), amount // 100, amount % 100) for amount in amounts]
    return lines + ["  " + rng.choice(paths), "end"]


def _big_ledger(rng):
    lines = ["open " + path for path in _PATHS]
    for _ in range(2000):
        roll = rng.random()
        if roll < 0.5:
            source, target = rng.sample(_PATHS, 2)
            lines.append("move %s %s %s %s %s" % (_date(rng), source, target, _money(rng), _text(rng)))
        elif roll < 0.7:
            pairs = " ".join("%s %d" % (path, rng.randint(1, 9)) for path in rng.sample(_PATHS, 4))
            lines.append("share %s %s %s %s = %s" % (_date(rng), rng.choice(_PATHS), _money(rng), pairs, _text(rng)))
        else:
            lines += _valid_entry(rng, _PATHS, _date(rng))
    lines += ["budget %s %s" % (path, _money(rng, 100)) for path in _PATHS if path[0] in "ci"]
    for month in range(1, 13):
        lines += ["balance %02d-31" % month, "trial %02d-31" % month, "result 01-01 %02d-31" % month, "compare 1 %d" % month]
        lines += ["register %s %02d-01 %02d-31" % (path, month, month) for path in rng.sample(_PATHS, 5)]
        lines += ["find word %s over 50" % rng.choice(_TEXT), "months " + rng.choice(_PATHS)]
    for number in range(4):
        lines.append("open assets:s%d" % number)
        amounts = [rng.randint(1, 99) for _ in range(15)]
        lines += ["move %s equity assets:s%d %d Paid" % (_date(rng), number, amount) for amount in amounts]
        lines.append("settle assets:s%d 12-31 %d" % (number, sum(rng.sample(amounts, 8))))
    return _join(lines)


def big(name, rng):
    return {"machine": _big_machine, "lifts": _big_lifts, "nonograms": _big_nonograms, "ledger": _big_ledger}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
