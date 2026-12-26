"""Test inputs: HAND, make(name, rng), big(name, rng) and cases()."""

import random

NAMES = ("juggle", "folds", "blazon", "patience")
HAND = {}

HAND["juggle"] = [
    """define SHOWER = 51
define TOWERS = (SHOWER^2 3^2)^2 [43]1
info 531
info 3 3 3
orbits 6451
watch 6 [43]23
reverse 6451
swap 2 3 5313
start 744
go 3, 51
join 3, SHOWER^2
find 3 3 6
info 5 4 3
info TOWERS
go 3, 4
define X = SHOWER ^3
info 5(3
info [40]3
info (3 LAMP)^61
watch 0 3
throw 3
""",
    "",
    """# nothing

  # more
info
orbits 3)
info ()
info [
info []
info [3
info [3 (
info 3^
info 3 ^2
info ^2
info 3^2^2
info g
info 3 , 3
go 3
go 3,
go , 3
go 3,3,3
join 3 3
define
define X
define X =
define X = 3 =
define x = 3
define 3 = 3
define X 3
watch
watch 3
watch x 3
watch 201 3
watch 3(3)
watch 3 (3)
swap 1
swap 1 2
swap 1 2 3
swap 0 x 3
swap 1 61 3
swap 1 x 3
find
find 3
find 3 3
find 3 3 3 3
find 16 3 3
find 3 7 3
find 3 3 16
find 3 0 3
find 3 3 0
find a 3 3
info(3)
Info 3
info 3 ! 4
info X
""",
    """info 0
info 00
info 1
info 2
info f
info ff
orbits 0
orbits 0000
orbits 00f0f0
watch 3 0
watch 5 1
reverse 0
start 0
go 0, 0
join 0, 0
go 0,0^3
swap 1 2 0 0
swap 1 1 0
swap 1 2 0
swap 1 2 20
swap 2 1 20
swap 2 1 02
swap 1 2 fd
swap 1 2 ff
find 0 1 1
find 0 2 5
find 1 1 1
find 15 1 15
find 15 6 15
find 15 2 14
find 1 6 6
find 2 3 1
""",
    """info [31]
info [13]2
info [21]
info [33]33
info [3]
info 3^3[3]
info [54321]
info [543210]
info [5432100]
info [111111][0]X
info [54][22]2
info [22]0
info [32]1[0]
info 24[54]
orbits [43]23
swap 1 2 [22]0
start [22]0
go [22]0, 2
go 2, [22]0
join 2, [22]0
go 2, [2]
reverse [43]23
reverse [54][22]2
reverse [22]0
watch 12 [54][22]2
watch 12 [22]0
watch 20 24[54]
watch 9 [fffff]
watch 9 [55555]
watch 9 [66655]
orbits [3]
""",
    """define A = 3
define B = A^2 4
info B
define A = 51
info B
info A
info A^2 3
define A = A A
info A
define A = (A)^60
define A = A^15
info A
info A 3
info ((((3)^60)^60)^60)^60
go A 3, A 5
info (3^30)^2
info (3^30)^2 3
define C1 = ( 5 1 )^3
define CC2=C1 3^3
info C1
info CC2
info C 1
info C3 ^61 ^2
info C3^61
info 3^61 C3
info 3^0
info 3^007
info 3^000
info [30] Q ^0
info Q [30]
info CC2^
join A, A
join 51^15, 3^14
join 51^14, 3^30
join 51^14, 3^28
define E = 4 3
info E
go E, 3
orbits E
define E = E 5
info E
swap 1 2 E
""",
    """info 7531
info 97531
info b97531
info db97531
info 441
info 552
info 744
info 771
info 5241
info 55514
info 123456789
info 423
info 330
info 312
info 3122
info 75751
info 933
info 8040
info a0
info 5 3 4 5 3 4
orbits 423
orbits 441
orbits 97531
orbits 123456789
orbits 5241
orbits 330
orbits 534534
orbits 75314
watch 20 97531
watch 12 441
watch 7 330
""",
    """start 3
start 51
start 531
start 744
start 771
start 5241
start 8040
start a0
start f000
start 933
start b1
start 97531
go 3, 51
go 51, 3
go 51, 15
go 744, 5
go 5, 744
go 5, 97531
go 771, 97531
go 97531, a5000
go 97531, d9111
join 97531, d9111
join 3, 51
join 51, 15
join 5, 744
join 744, 771
join f000, 0f00
join f1, 1f
go 3, 4
go 543, 4
go 4, 543
go 4, 21
join 5, [55]0
""",
    """swap 1 2 3 3
swap 1 2 53 3
swap 1 3 333
swap 3 1 333
swap 1 3 534
swap 1 4 333
swap 4 5 333
swap 5 4 333
swap 2 2 333
swap 4 4 333
swap 1 2 333^2
swap 6 1 333^2
swap 1 6 777777
swap 1 2 51 3^4
swap 2 3 51 3^4
swap 01 02 97531
swap 1 5 97531
swap 1 2 f0 6666
swap 1 3 9 9 d
swap 1 3 9 9 e
reverse 3
reverse 51
reverse 531
reverse 97531
reverse 744
reverse 423
reverse 5241
reverse 3^4 51
reverse 330
""",
    """find 3 1 5
find 3 2 5
find 3 3 5
find 3 3 7
find 3 4 5
find 3 5 5
find 3 6 5
find 4 3 9
find 4 4 7
find 5 3 9
find 5 5 9
find 5 2 5
find 2 6 4
find 1 3 9
find 0 1 9
find 03 03 09
find 7 4 11
""",
    """watch 5 f
watch 30 f0
watch 10 [ff]
watch 4 [ee]
watch 4 [ff] [ff]
watch 4 [ff] [dd]
watch 4 [fd] [db]
watch 4 [dd]
watch 28 [dd]
info [fffff]
info 5 [35] 1
info 2 [35] 1
info [24] [35] 1
info [21] 1
watch 200 51
start 7 [53] 3
start 21
orbits 543
info [53] 5 4 3
info [53] 2
info 2 [53]
""",
]

HAND["folds"] = [
    """sheet 4 6
ink 1 1 A
fold left 3 over
view
fold up 1 under
thick
layers 1 1
punch 2 2
cut 2 3 left
cut 2 1 up
creases
where 1 6
press
unfold 1
view
unfold all
show front
show back
pieces
sheet 3 5
fold right 2 over
fold left 1 over 1
fold right 1 over 1
meet 1 1 3 5 2
layers 1 2
unfold 9
fold up 3 over
punch 4 1
show side
folds
""",
    "",
    """# nothing

flip
fold
fold left
fold left 1
fold left 1 over
fold left 1 over 1 1
fold middle 1 over
fold left 0 over
fold left 100 over
fold left x over
fold left 1 around
fold left 1 over 0
fold left 1 over 1000
fold left x around 0
sheet
sheet 3
sheet 0 3
sheet 3 0
sheet 31 3
sheet 3 31
sheet 3 3 3
view
view 1
unfold
unfold 0
unfold some
unfold all
punch 1
punch 1 x
cut 1 1
cut 1 1 top
ink 1 1 a
ink 1 1 AB
ink 1 1 7
layers 1
where 1 1 1
show
show Front
creases x
pieces 1
meet 1 1 1 1
meet 1 1 1 1 3
meet 1 1 1 1 0
Sheet 3 3
""",
    """sheet 1 1
view
thick
fold left 1 over
fold up 1 under
fold down 2 over
flip
view
turn
view
layers 1 1
where 1 1
where 1 2
creases
pieces
unfold 3
unfold 2
view
unfold 1
unfold all
ink 1 1 Q
show front
show back
view
flip
view
ink 1 1 R
show back
press
punch 1 2
punch 2 1
punch 01 01
punch 1 1
view
thick
fold left 1 over
flip
turn
cut 1 1 up
ink 1 1 A
layers 1 1
where 1 1
pieces
creases
show front
show back
unfold all
meet 1 1 1 1 1
meet 1 1 1 2 1
press
""",
    """sheet 1 8
ink 1 1 A
ink 1 2 B
ink 1 8 H
fold left 4 over
view
layers 1 1
fold left 2 over
layers 1 1
layers 1 2
fold left 1 over
layers 1 1
creases
unfold all
fold left 1 over
fold left 1 over
fold left 1 over
fold left 1 over
layers 1 1
creases
unfold all
fold left 1 over
fold left 1 under
fold left 1 over
fold left 1 under
layers 1 1
creases
unfold 2
view
thick
fold right 4 over
thick
view
flip
view
layers 1 1
unfold all
view
fold left 7 over
thick
view
unfold 1
fold right 7 under
view
thick
""",
    """sheet 3 5
ink 1 1 A
ink 1 2 B
ink 2 3 C
ink 3 5 E
turn
view
where 1 1
where 3 5
flip
view
where 1 1
turn
view
fold down 1 over
view
show front
show back
turn
turn
view
layers 1 1
layers 3 1
unfold 2
view
unfold 9
unfold 4
view
flip
ink 1 1 Z
show back
show front
unfold all
view
""",
    """sheet 2 6
fold left 2 over
fold left 1 over 1
fold right 3 over
fold right 1 over 1
fold right 1 over 2
fold right 1 over 3
unfold all
fold left 2 over
cut 1 1 left
cut 2 1 left
pieces
creases
fold left 1 over 1
thick
view
fold left 1 under 1
thick
unfold 1
creases
fold up 1 over 1
fold up 1 over
thick
unfold all
creases
show front
thick
fold left 1 over 3
fold left 1 under 999
layers 1 1
""",
    """sheet 6 6
fold left 3 over
fold up 3 over
punch 1 1
punch 3 3
cut 2 2 left
cut 2 2 right
cut 2 2 up
cut 2 2 down
cut 2 2 down
cut 1 2 up
cut 1 3 right
cut 3 3 down
pieces
thick
creases
unfold all
show front
show back
creases
pieces
punch 1 1
punch 6 6
view
where 6 6
where 5 5
where 7 1
""",
    """sheet 4 4
ink 1 1 A
ink 2 2 B
ink 3 4 C
fold left 2 over
press
press
show front
show back
ink 1 1 X
fold up 2 under
press
fold left 1 over
press
press
press
view
unfold all
show front
show back
fold right 1 over
press
fold right 1 over
press
fold right 1 over
press
layers 1 1
unfold all
show front
show back
""",
    """sheet 4 5
meet 1 1 1 2 1
meet 1 1 1 3 1
meet 1 1 1 3 2
meet 1 1 4 5 1
meet 1 1 4 5 2
meet 1 1 4 4 2
meet 1 2 4 5 2
meet 2 2 3 3 2
meet 2 2 2 2 2
meet 5 1 1 6 2
meet 1 1 1 6 2
fold left 2 over
meet 1 1 1 4 1
meet 1 1 2 5 2
punch 1 1
meet 1 1 1 4 1
meet 2 2 1 3 1
meet 2 2 4 5 2
pieces
view
punch 1 2
punch 1 3
view
meet 2 1 4 5 2
fold up 1 over
view
unfold all
view
""",
    """sheet 5 5
punch 1 1
punch 1 2
punch 1 3
punch 1 4
punch 1 5
view
fold up 1 over
fold left 2 under
view
thick
punch 1 1
punch 2 1
punch 3 1
view
where 3 4
where 5 5
unfold all
view
pieces
creases
cut 2 1 left
cut 2 1 right
cut 2 1 down
cut 2 2 left
cut 9 1 left
cut 1 1 left
punch 2 2
layers 2 2
cut 2 2 right
cut 2 3 left
pieces
""",
]

HAND["blazon"] = [
    """arms Oak = per pale azure and gules, a fess or charged with 3 roundels argent between 3 mascles counterchanged
arms Elm = quarterly or and vert, a bend sinister sable, a billet ermine in chief
arms Ash = impale Oak ( paly of 6 argent and gules, a bordure azure )
draw Oak 24 12
draw Ash 30 10
write Ash
area Elm
rule Oak
rule Ash
arms Fir = azure, a cross or charged with a lozenge gules
arms Fir = azure, 3 roundels counterchanged
arms Fir = azure, 7 roundels or, a bend green
arms Fir = quarter Oak Elm Ash Yew
arms Yew = azure, a chief or
compare Oak Elm
nearest Yew
closest
list
draw Yew 0 5
draw Fir 5 5
""",
    "",
    """# nothing

list
closest
arms
arms X
arms X =
arms x = or
arms or = or
arms X = X
arms X = or or
arms X = or,
arms X = or, a
arms X = or, a fess
arms X = or, a roundels gules
arms X = or, 3 roundel gules
arms X = or, 1 roundels gules
arms X = or, 7 roundels gules
arms X = or, roundel gules
arms X = or, an annulet gules
arms X = or, a fess gules in chief
arms X = or, a fess gules charged a roundel or
arms X = or, a fess gules charged with a fess or
arms X = or, a fess gules between a roundel or
arms X = or, a fess gules between 2 roundels or charged with a roundel or
arms X = or, a roundel gules in bend
arms X = or, a roundel gules between 2 billets or
arms X = per or and gules
arms X = per bend sinister sinister or and gules
arms X = per fess or gules
arms X = paly 6 or and gules
arms X = paly of six or and gules
arms X = paly of 1 or and gules
arms X = paly of 21 or and gules, a chief x
arms X = paly of 21 or and gules, a chief counterchanged
arms X = counterchanged
arms X = impale ( or )
arms X = impale ( or ) gules
arms X = impale ( or ) Y
arms X = quarter A B C
arms X = quarter A B C D
arms X = quarter ( or ( gules )
arms X = ( or )
arms X = or; gules
arms X = or, 2-roundels
draw
draw X
draw X 3 3
draw x 81 3
draw X 3 x
write
write X
area X Y
rule X
compare X
compare X Y
nearest X
nearest
closest 3
list x
arms X = or
nearest X
closest
nearest or
""",
    "".join("arms F = %s\ndraw F 20 20\narea F\n" % field for field in [
        "per pale or and gules", "per fess azure and argent", "per bend sable and ermine",
        "per bend sinister vert and purpure", "per chevron or and azure", "per saltire gules and or",
        "quarterly or and gules", "paly of 7 or and gules", "barry of 6 argent and azure", "bendy of 8 or and vert",
        "chequy of 5 sable and argent", "paly of 2 or and or", "chequy of 20 or and gules", "ermine"]),
    "".join("arms F = argent, a %s gules\ndraw F 30 30\narea F\n" % charge for charge in [
        "chief", "base", "pale", "fess", "bend", "bend sinister", "cross", "saltire", "chevron", "bordure", "canton",
        "pile"]),
    "".join("arms F = or, a %s azure\ndraw F 24 24\narms G = per pale or and sable, %d %ss counterchanged\ndraw G 40 30\n"
            % (shape, number, shape) for number, shape in
            [(2, "roundel"), (3, "annulet"), (4, "lozenge"), (5, "mascle"), (6, "billet"), (3, "crosslet")])
    + "compare F G\nclosest\n",
    "".join("arms F = per bend azure and vert, %s\ndraw F 40 40\n" % text for text in [
        "3 roundels or in chief", "a lozenge or in fess", "6 billets or in base", "4 crosslets or in pale",
        "a chief or charged with 2 mascles gules", "a base or charged with a annulet gules",
        "a pale counterchanged charged with 5 roundels or between 5 billets argent",
        "a fess argent charged with 6 lozenges sable between 2 roundels or",
        "a chevron or between 5 crosslets counterchanged", "a bend or charged with 4 roundels gules",
        "a bend sinister or charged with 3 billets counterchanged"]),
    """arms A = per pale azure and gules, a fess or
arms B = or, a roundel argent, a chief ermine charged with 2 billets or, a fess argent charged with 3 roundels or
arms C = impale A B
arms D = quarter C A ( impale B ( ermine, a cross ermine ) ) A
arms A = vert, a pile sable, 2 mascles purpure in base
arms D2 = or
write A
write B
write C
write D
rule A
rule B
rule C
rule D
arms E = quarter D D D D
arms E = impale D D
list
arms E = impale E ( or )
arms F = quarter C C ( or ) A
write F
draw D 40 20
draw F 79 80
draw F 1 1
draw F 80 1
draw F 1 80
draw F 2 2
closest
nearest C
nearest A
compare D D
compare D A
area D
""",
    """arms A = or, a chief counterchanged
arms A = or, 3 roundels counterchanged in chief, 9 billets or
arms A = paly of 0 or and gules, a chief counterchanged
arms A = or, a cross counterchanged charged with 1 roundels or between 7 lozenges or
arms A = per fess or and gules, a cross or charged with a roundel or between 2 lozenges or
arms A = or, a saltire or between 2 lozenges or
arms A = or, a bend sinister or between 2 lozenges or
arms A = or, a bend sinister or charged with 2 lozenges or
arms A = or, a chief or between 2 lozenges or
arms A = or, a pile or charged with 2 lozenges or
arms B = impale Q ( or, a canton counterchanged )
arms B = impale ( or, a canton counterchanged ) Q
arms B = impale ( or, 007 billets or ) Q
arms B = or, 003 billets gules, a bordure vert
write B
arms B = or,3 billets gules,a bordure vert
arms C=impale(or)(quarter B A B(gules))
write C
list
arms A = or, a fess gules & azure
arms A = or , a fess, gules
arms A = or , a fess gules , , a chief or
arms A1 = or
draw C 12 12
""",
    """arms One = azure, a bend or
arms Two = azure, a bend sinister or
arms Three = azure, a bend argent
arms Four = azure
arms Five = azure, a bend or, a canton azure
arms Six = or
closest
nearest One
nearest Two
nearest Four
nearest Six
compare One One
compare Six Four
compare Four Six
arms Two = or
closest
nearest Six
list
arms One = or
closest
nearest One
nearest Six
arms Seven = barry of 20 azure and or
arms Eight = barry of 20 or and azure
compare Seven Eight
nearest Seven
area Seven
area Eight
""",
    """arms A = per fess or and argent, a fess argent, a chief gules, 2 billets or, 3 billets azure
arms B = per fess or and gules, a fess argent, a chief gules
arms C = barry of 4 azure and gules, a chevron counterchanged between 2 roundels gules, a pale counterchanged charged with a roundel or
arms D = per pale ermine and gules, a cross gules, a bend ermine charged with a billet ermine, a bend sable charged with 2 annulets counterchanged
arms E = impale D ( gules, a bordure azure, a lozenge purpure in fess )
rule A
rule B
rule C
rule D
rule E
write E
draw E 60 20
area A
area B
area C
area D
area E
""",
]

HAND["patience"] = [
    """game
  suits 2
  ranks 4
  columns 3
  deal 6
  cells 1
  redeals 1
end
cards 2S AS 3H 2H 4S 3S AH 4H
show
moves
move 1 cell
move 2 3
move 2 1
draw
show
undo 3
solve
move 1 home
auto
history
moves
solve
shuffle 7
show
solve
move 9 home
move x home
game
  suits 5
end
""",
    "",
    """# nothing

show
moves x
move
move 1
move 1 2 3 4
move 0 1
move 11 1
move e 1
move 1 a
move 1 w
move 1 2 0
move 1 2 53
move home 1
undo
undo 0
undo 1000
undo 1
shuffle
shuffle x
shuffle 1000000
shuffle 999999
cards
cards AS
draw
solve 3
deal 3
end
suits 3
game
end
show
draw
cards XX
cards AS as
cards AS AS
cards AS 2S 3S
Show
game x
end
game
end x
end
shuffle 0
show
game
suits
end
game
suits 0
end
game
ranks 14
end
game
rows 3
end
game
columns 3
columns 3
end
game
columns 3 3
end
game
columns x
end
game
build Suit
end
game
empty lowest
end
game
group 3
end
game
suits 1
end
game
suits 1
ranks 5
deal 6
end
show
move 1 2
game
suits 1
""",
    """game
end
shuffle 1
show
moves
draw
draw
draw
show
moves
auto
show
solve
history
undo 99
undo 1
show
shuffle 2
show
history
auto
""",
    """game
suits 1
ranks 1
columns 1
deal 1
end
cards AS
moves
solve
auto
solve
moves
show
undo 1
move 1 home
undo 1
move 1 1
move 1 cell
move 1 2
move a home
draw
game
suits 1
ranks 1
columns 1
deal 0
redeals 1
cells 1
end
moves
cards AS
moves
solve
draw
draw
moves
draw
draw
move w cell
move w cell
move a 1
move a cell
move a b
move 1 cell
move a cell
move b cell
move a home
show
history
""",
    """game
suits 4
ranks 5
columns 4
deal 20
cells 2
build colour
group cells
empty highest
end
cards 5S 4H 3S 2H 5H 4S 3H 2S 5C 4D 3C 2D 5D 4C 3D 2C AS AH AC AD
show
moves
move 1 home
move 2 home
move 1 cell
move 1 cell
move 1 cell
move 2 1
move 3 2 2
move 3 2 9
move 3 3
move 3 3 2
move 3 4 4
move 3 home 2
move 3 cell 2
move 4 3 3
show
solve
auto
show
move a 1
undo 2
history
moves
""",
    """game
suits 2
ranks 6
columns 3
deal 9
build suit
group any
draw 2
redeals 2
end
cards 6S 5H 4H 5S 4S 3H 4H 3S 2H AS AH 2S
cards 6S 5H 4H 5S 4S 3H 6H 3S 2H AS AH 2S
show
move 3 2 3
move 2 1 2
move 1 2 3
move 1 2 2
move 02 1
move 02 1 9
draw
draw
show
draw
show
draw
draw
draw
draw
draw
show
moves
solve
undo 7
solve
auto
show
""",
    """game
suits 3
ranks 3
columns 2
deal 9
cells 4
build any
empty none
group one
end
cards AS 2S 3S AH 2H 3H AC 2C 3C
show
moves
move 1 cell
move 1 cell
move 1 cell
move 1 cell
move 1 cell
move 2 cell
move 1 2
move 2 1 2
show
move a home
move d home
move c home
moves
solve
auto
game
suits 3
ranks 3
columns 2
deal 9
cells 4
build any
empty none
group one
end
moves
shuffle 5
show
solve
""",
    """game
ranks 2
columns 4
deal 8
end
shuffle 1
show
solve
shuffle 2
show
solve
shuffle 3
solve
game
ranks 2
columns 4
deal 8
empty none
build suit
end
shuffle 1
solve
shuffle 2
solve
shuffle 3
show
solve
cards 2S 2H 2C 2D AS AH AC AD
solve
auto
cards AS AH AC AD 2S 2H 2C 2D
solve
moves
auto
""",
    """game
suits 1
ranks 10
columns 1
deal 0
draw 3
redeals 3
end
cards 3S 2S AS 6S 5S 4S 9S 8S 7S TS
solve
draw
move w 1
move w 1
move w 1
auto
show
draw
auto
show
draw
auto
history
draw
auto
draw
show
draw
draw
draw
draw
draw
solve
""",
    """game
suits 2
ranks 13
columns 10
deal 26
cells 4
end
shuffle 77
show
moves
solve
auto
game
suits 1
ranks 13
columns 10
deal 13
cells 4
build any
end
shuffle 77
show
moves
solve
auto
game
suits 5
end
show
game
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


# ---------------------------------------------------------------- juggle
_HEX = "0123456789abcdef"


def _throws(rng, length, balls, most=15):
    """Heights of a random pattern of single throws that can be juggled."""
    for _ in range(3000):
        landing = list(range(length))
        rng.shuffle(landing)
        heights = [(landing[i] - i) % length for i in range(length)]
        missing = balls - sum(heights) // length
        if missing < 0:
            continue
        for _ in range(missing):
            heights[rng.randrange(length)] += length
        if max(heights) <= most:
            return heights
    return [balls] * length


def _spell(heights):
    return "".join(_HEX[h] for h in heights)


def _multi(rng, length):
    """A pattern with several balls at some beats, usually one that can be juggled."""
    beats = [[] for _ in range(length)]
    for _ in range(rng.randint(1, 3)):
        for beat, height in zip(beats, _throws(rng, length, rng.randint(0, 3), 9)):
            if height:
                beat.append(_HEX[height])
    return " ".join("0" if not b else b[0] if len(b) == 1 else "[" + "".join(b) + "]" for b in beats)


def _pattern(rng, balls, known):
    roll = rng.random()
    if known and roll < 0.2:
        return rng.choice(known)
    if roll < 0.3:
        return _multi(rng, rng.randint(1, 5))
    if roll < 0.36:
        return "".join(rng.choice("0123456") for _ in range(rng.randint(1, 5)))
    text = _spell(_throws(rng, rng.randint(1, 7), balls, rng.choice([9, 12, 15])))
    if roll < 0.5:
        text = "%s(%s)^%d" % (rng.choice(["", _HEX[balls]]), text, rng.randint(1, 4))
    elif roll < 0.6:
        text += " %s^%d" % (_HEX[balls], rng.randint(1, 5))
    return text


def _juggle(rng):
    lines, known = [], []
    balls = rng.randint(1, 7)
    for _ in range(rng.choice([10, 20, 35])):
        if rng.random() < 0.15:
            balls = rng.randint(1, 7)
        word = rng.choice(["define", "info", "info", "orbits", "watch", "reverse", "swap", "start", "go", "join", "find"])
        one = _pattern(rng, balls, known)
        if word == "define":
            name = rng.choice(["BOX", "MESS", "HIGH", "X2"])
            lines.append("define %s = %s" % (name, one))
            if name not in known:
                known.append(name)
        elif word == "watch":
            lines.append("watch %d %s" % (rng.randint(1, 16), one))
        elif word == "swap":
            lines.append("swap %d %d %s" % (rng.randint(1, 5), rng.randint(1, 5), one))
        elif word in ("go", "join"):
            lines.append("%s %s, %s" % (word, one, _pattern(rng, balls, known)))
        elif word == "find":
            lines.append("find %d %d %d" % (rng.randint(1, 6), rng.randint(1, 5), rng.randint(3, 10)))
        else:
            lines.append("%s %s" % (word, one))
    return _join(_damage(lines, rng, 0.05))


# ----------------------------------------------------------------- folds
def _folds(rng):
    lines = []
    for _ in range(rng.randint(1, 2)):
        rows, cols = rng.randint(2, 9), rng.randint(2, 9)
        lines.append("sheet %d %d" % (rows, cols))
        high, wide, steps = rows, cols, 0
        for _ in range(rng.choice([12, 25, 40])):
            word = rng.choice(["fold"] * 7 + ["flip", "turn", "unfold", "punch", "punch", "cut", "cut", "cut", "ink", "ink",
                                              "ink", "press", "press", "view", "view", "thick", "layers", "where", "show",
                                              "creases", "pieces", "meet"])
            side = rng.choice(["left", "right", "up", "down"])
            place = "%d %d" % (rng.randint(1, max(high, 1)), rng.randint(1, max(wide, 1)))
            cell = "%d %d" % (rng.randint(1, rows), rng.randint(1, cols))
            line = word
            if word == "fold":
                size = wide if side in ("left", "right") else high
                k = rng.randint(1, max(1, size - 1)) if rng.random() < 0.5 else rng.randint(1, max(1, size // 2))
                line += " %s %d %s" % (side, k, rng.choice(["over", "over", "under"]))
                if rng.random() < 0.3:
                    line += " %d" % rng.randint(1, 3)
                if size > 1:
                    if side in ("left", "right"):
                        wide = max(k, wide - k)
                    else:
                        high = max(k, high - k)
                    steps += 1
            elif word == "turn":
                high, wide = wide, high
                steps += 1
            elif word == "flip":
                steps += 1
            elif word == "unfold":
                if rng.random() < 0.5:
                    line += " all"
                    high, wide, steps = rows, cols, 0
                else:
                    line += " 1"
            elif word in ("punch", "layers"):
                line += " " + place
            elif word == "cut":
                line += " %s %s" % (place, side)
            elif word == "ink":
                line += " %s %s" % (place, rng.choice("ABCDEFGXYZ"))
            elif word == "where":
                line += " " + cell
            elif word == "show":
                line += " " + rng.choice(["front", "back"])
            elif word == "meet":
                line += " %s %d %d %d" % (cell, rng.randint(1, rows), rng.randint(1, cols), rng.randint(1, 2))
            lines.append(line)
        lines += ["thick", "creases", "unfold all", "show front", "show back", "pieces"]
    return _join(_damage(lines, rng, 0.03))


# ---------------------------------------------------------------- blazon
_TINCTURES = ["or", "argent", "gules", "azure", "sable", "vert", "purpure", "ermine"]
_SHAPES = ["roundel", "annulet", "lozenge", "mascle", "billet", "crosslet"]


def _many(rng, colour):
    return "%d %ss %s" % (rng.randint(2, 6), rng.choice(_SHAPES), colour())


def _some(rng, colour):
    return "a %s %s" % (rng.choice(_SHAPES), colour()) if rng.random() < 0.4 else _many(rng, colour)


def _blazon_text(rng, charges):
    two = "%s and %s" % tuple(rng.sample(_TINCTURES, 2))
    roll = rng.random()
    if roll < 0.3:
        text = rng.choice(_TINCTURES)
    elif roll < 0.65:
        text = "per %s %s" % (rng.choice(["pale", "fess", "bend", "bend sinister", "chevron", "saltire"]), two)
    elif roll < 0.75:
        text = "quarterly " + two
    else:
        text = "%s of %d %s" % (rng.choice(["paly", "barry", "bendy", "chequy"]), rng.randint(2, 12), two)
    plain = roll < 0.3

    def colour():
        if rng.random() < (0.01 if plain else 0.25):
            return "counterchanged"
        return rng.choice(_TINCTURES)

    for _ in range(charges):
        if rng.random() < 0.6:
            word = rng.choice(["chief", "base", "pale", "fess", "bend", "bend sinister", "cross", "saltire", "chevron",
                               "bordure", "canton", "pile"])
            text += ", a %s %s" % (word, colour())
            if word in ("chief", "base", "pale", "fess", "bend", "bend sinister") and rng.random() < 0.5:
                text += " charged with " + _some(rng, colour)
            if word in ("fess", "chevron", "pale") and rng.random() < 0.6:
                text += " between " + _many(rng, colour)
        else:
            text += ", " + _some(rng, colour)
            if rng.random() < 0.5:
                text += " in " + rng.choice(["chief", "fess", "base", "pale"])
    return text


def _arms(rng, known):
    def part():
        if known and rng.random() < 0.7:
            return rng.choice(known)
        return "( %s )" % _blazon_text(rng, rng.randint(0, 1))

    roll = rng.random()
    if roll < 0.12:
        return "impale %s %s" % (part(), part())
    if roll < 0.2:
        return "quarter %s %s %s %s" % (part(), part(), part(), part())
    return _blazon_text(rng, rng.choice([0, 1, 1, 2, 3]))


def _blazon(rng):
    names = rng.sample(["Oak", "Elm", "Ash", "Fir", "Yew", "Bay", "Fig"], rng.randint(2, 5))
    lines, known = [], []
    for _ in range(rng.choice([10, 18, 26])):
        if len(known) < 2 or rng.random() < 0.3:
            name = rng.choice(names)
            lines.append("arms %s = %s" % (name, _arms(rng, known)))
            if name not in known:
                known.append(name)
            continue
        one, two = rng.choice(known), rng.choice(known)
        lines.append(rng.choice(["write " + one, "draw %s %d %d" % (one, rng.randint(8, 40), rng.randint(6, 24)),
                                 "draw %s %d %d" % (one, rng.randint(8, 40), rng.randint(6, 24)), "area " + one,
                                 "rule " + one, "rule " + two, "compare %s %s" % (one, two), "nearest " + one, "closest",
                                 "list"]))
    return _join(_damage(lines, rng, 0.05))


# -------------------------------------------------------------- patience
def _deck(suits, ranks):
    return [r + s for s in "SHCD"[:suits] for r in "A23456789TJQK"[:ranks]]


class _Table:
    """A rough picture of the table, so that many of the random moves are possible ones (single cards only)."""

    def __init__(self, cards, columns, deal, cells, build):
        self.columns = [[c for i, c in enumerate(cards[:deal]) if i % columns == k] for k in range(columns)]
        self.stock, self.waste, self.home = list(cards[deal:]), [], []
        self.cells, self.build = [""] * cells, build

    def free_cards(self):
        found = [(str(i), column[-1]) for i, column in enumerate(self.columns, 1) if column]
        found += [("abcd"[i], card) for i, card in enumerate(self.cells) if card]
        return found + [("w", card) for card in self.waste[-1:]]

    def fits(self, card, other):
        order = "A23456789TJQK"
        if order.index(card[0]) + 1 != order.index(other[0]):
            return False
        same, red = card[1] == other[1], (card[1] in "HD") != (other[1] in "HD")
        return self.build == "any" or (same if self.build == "suit" else red)

    def goes_home(self, card):
        return "A23456789TJQK".index(card[0]) == sum(c[1] == card[1] for c in self.home)

    def options(self):
        found = []
        for place, card in self.free_cards():
            if self.goes_home(card):
                found += [(place, "home")] * 2
            if place not in "abcd" and "" in self.cells:
                found.append((place, "cell"))
            for i, column in enumerate(self.columns, 1):
                if str(i) != place and (not column or self.fits(card, column[-1])):
                    found += [(place, str(i))] * 3
        return found

    def move(self, place, target):
        if place == "w":
            card = self.waste.pop()
        elif place in "abcd":
            card = self.cells["abcd".index(place)]
            self.cells["abcd".index(place)] = ""
        else:
            card = self.columns[int(place) - 1].pop()
        if target == "home":
            self.home.append(card)
        elif target == "cell":
            self.cells[self.cells.index("")] = card
        else:
            self.columns[int(target) - 1].append(card)


def _shuffled(seed, cards):
    cards = list(cards)
    for i in range(len(cards), 1, -1):
        seed = (seed * 1103515245 + 12345) % 2147483648
        j = seed // 65536 % i
        cards[i - 1], cards[j] = cards[j], cards[i - 1]
    return cards


def _patience(rng):
    lines = []
    for _ in range(rng.randint(1, 3)):
        suits, ranks, columns = rng.randint(1, 4), rng.randint(2, 6), rng.randint(2, 6)
        if rng.random() < 0.15:
            suits, ranks, columns = 4, 13, rng.randint(6, 10)
        cards = suits * ranks
        cells = rng.choice([0, 0, 1, 2, 3])
        deal = cards if rng.random() < 0.4 else rng.randint(cards // 2, cards)
        lines += ["game", "  suits %d" % suits, "  ranks %d" % ranks, "  columns %d" % columns, "  deal %d" % deal]
        if cells:
            lines.append("  cells %d" % cells)
        chosen = {"build": "colour", "draw": "1"}
        for rule, values in (("build", ["colour", "suit", "any"]), ("empty", ["any", "any", "highest", "none"]),
                             ("group", ["any", "cells", "one"]), ("draw", ["1", "2", "3"]), ("redeals", ["0", "1", "2"])):
            if rng.random() < 0.6:
                chosen[rule] = rng.choice(values)
                lines.append("  %s %s" % (rule, chosen[rule]))
        lines.append("end")
        for _ in range(rng.randint(1, 3)):
            deck = _deck(suits, ranks)
            if rng.random() < 0.7:
                seed = rng.randint(0, 999999)
                lines.append("shuffle %d" % seed)
                deck = _shuffled(seed, deck)
            else:
                rng.shuffle(deck)
                lines.append("cards " + " ".join(deck))
            table = _Table(deck, columns, deal, cells, chosen["build"])
            lines += ["show", "solve"] if rng.random() < 0.8 else ["show", "moves"]
            for _ in range(rng.choice([6, 12, 25])):
                word = rng.choice(["move"] * 11 + ["draw", "draw", "draw", "undo", "moves", "auto", "show", "show", "history",
                                                   "solve"])
                line = word
                options = table.options()
                if word == "move" and options and rng.random() < 0.8:
                    source, target = rng.choice(options)
                    table.move(source, target)
                    line += " %s %s" % (source, target)
                elif word == "move":
                    source = rng.choice([str(rng.randint(1, columns))] * 4 + ["w"] + list("abcd"[:cells]))
                    target = rng.choice([str(rng.randint(1, columns)), str(rng.randint(1, columns)), "home",
                                         "cell" if cells else "home"])
                    line += " %s %s %d" % (source, target, rng.randint(1, 3))
                elif word == "draw":
                    for _ in range(int(chosen["draw"])):
                        table.waste += table.stock[:1]
                        del table.stock[:1]
                elif word == "undo":
                    line += " %d" % rng.randint(1, 2)
                lines.append(line)
    return _join(_damage(lines, rng, 0.03))


def make(name, rng):
    return {"juggle": _juggle, "folds": _folds, "blazon": _blazon, "patience": _patience}[name](rng)


# ------------------------------------------------------------------- big
def _big_juggle(rng):
    lines = []
    for _ in range(16):
        balls = rng.randint(6, 8)
        one, two = (_spell(_throws(rng, rng.randint(5, 9), balls)) for _ in range(2))
        lines += ["start " + one, "go %s, %s" % (one, two), "join %s, %s" % (two, one)]
        lines += ["info (%s)^4 %s^3" % (one, _HEX[balls]), "orbits " + two, "watch 200 " + one, "watch 200 " + _multi(rng, 6)]
        three, four = (_spell(_throws(rng, 10, balls)) for _ in range(2))
        lines += ["start " + three, "go %s, %s" % (three, four), "join %s, %s" % (four, three), "go 777f00, 6", "join 6660cc, 7"]
        lines += ["go %s, %s" % (_spell(_throws(rng, 9, 7)), _spell(_throws(rng, 11, 7))) for _ in range(6)]
    for balls in range(3, 13):
        lines += ["find %d 6 %d" % (balls, most) for most in (12, 13, 14, 15)]
    return _join(lines)


def _big_folds(rng):
    lines = []
    for _ in range(3):
        rows, cols = rng.randint(26, 30), rng.randint(26, 30)
        lines.append("sheet %d %d" % (rows, cols))
        for _ in range(12):
            lines.append("ink %d %d %s" % (rng.randint(1, rows), rng.randint(1, cols), rng.choice("ABCDE")))
        for _ in range(6):
            high, wide = rows, cols
            for _ in range(5):
                if rng.random() < 0.5:
                    k = rng.randint(max(1, wide // 4), max(1, wide // 2))
                    lines.append("fold %s %d %s" % (rng.choice(["left", "right"]), k, rng.choice(["over", "under"])))
                    wide -= k
                else:
                    k = rng.randint(max(1, high // 4), max(1, high // 2))
                    lines.append("fold %s %d %s" % (rng.choice(["up", "down"]), k, rng.choice(["over", "under"])))
                    high -= k
                lines += ["press", "thick", "view"]
            lines += ["punch %d %d" % (rng.randint(1, max(high, 1)), rng.randint(1, max(wide, 1))) for _ in range(1)]
            for _ in range(3):
                lines.append("cut %d %d %s" % (rng.randint(1, max(high, 1)), rng.randint(1, max(wide, 1)),
                                               rng.choice(["left", "right", "up", "down"])))
            lines += ["creases", "pieces", "unfold all", "show front", "show back", "creases"]
    for _ in range(3):
        rows, cols = rng.randint(18, 20), rng.randint(18, 20)
        lines += ["sheet %d %d" % (rows, cols), "meet 1 1 %d %d 2" % (rows, cols - 1), "meet 2 1 %d %d 2" % (rows - 1, cols)]
    return _join(lines)


def _big_blazon(rng):
    lines, known = [], []
    for number in range(48):
        name = "Arms" + chr(65 + number // 26) + chr(65 + number % 26)
        lines.append("arms %s = %s" % (name, _blazon_text(rng, 3) if number % 5 or not number
                                       else "impale %s %s" % (rng.choice(known), rng.choice(known))))
        known.append(name)
        lines += ["draw %s 72 48" % name, "area " + name, "rule " + name]
    lines += ["closest"] + ["nearest " + name for name in known]
    return _join(lines)


def _big_patience(rng):
    lines = []
    for number in range(14):
        lines += ["game", "suits %d" % rng.randint(3, 4), "ranks %d" % rng.randint(5, 6), "columns %d" % rng.randint(4, 6),
                  "deal %d" % rng.randint(12, 15), "cells %d" % rng.randint(0, 2), "redeals 1",
                  "group " + rng.choice(["any", "cells"]), "build " + rng.choice(["colour", "any"]), "end",
                  "shuffle %d" % rng.randint(0, 999999), "show", "moves", "solve", "auto", "solve"]
    return _join(lines)


def big(name, rng):
    return {"juggle": _big_juggle, "folds": _big_folds, "blazon": _big_blazon, "patience": _big_patience}[name](rng)


def cases():
    """67 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in NAMES:
        texts = list(HAND[name])
        while len(texts) < 67:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
