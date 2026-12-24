"""Test inputs: HAND, make(name, rng) and big(name, rng)."""

import random

HAND = {}

HAND["infer"] = [
    'let rec map = \\f xs. case xs of [] -> [] | y :: ys -> f y :: map f ys\nassume fst : (a, b) -> a\nlet twice = \\f x. f (f x)\ntype map (\\n. (n, n < 3)) [1, 2]\ntype \\x. let y = \\z. (x, z) in (y 1, y true)\ntype \\x. x x\ntype map fst [(1, "one"), (true, "two")]\ntype twice fst\nfind (int -> int) -> int -> int\ntype (if true then 1 else 2) 3\ntype 1 < 2 < 3\nlet twice = \\f x. f (f y)\nfind (a, a) -> a\n',
    "",
    "# nothing here\n\n   # indented\nfind int\nshow x\nlet\nlet x\nlet x =\nlet = 3\nlet rec = 3\nlet rec x 3\nlet x = 3 in x\nassume x\nassume x int\nassume x :\nassume if : int\nassume x : int int\nassume X : int\ntype\nfind\nfind int |\ntypes 3\n",
    'type 1 $ 2\ntype "abc\ntype "a" "b\ntype 1 & 2\ntype a ? "\n type   Foo\ntype 1 | 2\ntype 1 = 2\ntype a - > b\ntype ( 1\ntype [1,]\ntype []]\ntype ()\ntype (1,2\ntype \\ . 3\ntype \\x y 3\ntype \\1. 3\ntype f \\x. x\ntype 1 + if true then 1 else 2\ntype case [] of [] -> 1\ntype case [] of [1] -> 1 | x :: y -> 2\ntype case [] of [] -> 1 | (x :: y) -> 2\ntype if true then 1\ntype let x 1 in x\ntype let x = 1\ntype 1 == 2 == 3\ntype 1 == 2 < 3\ntype -1\ntype 3x\ntype ->\ntype a:b\n',
    "find foo\nfind a b\nfind a(b)\nfind (a, b\nfind [a, b]\nfind [a\nfind int ->\nfind -> int\nfind ()\nfind 3\nfind true\nfind aa\nassume f : ((a -> b)) -> (([a]) -> [(b, (text))])\nassume g : (((int)))\nassume h : a -> b -> (c -> d) -> a\nassume k : ((a -> b) -> c, d)\nfind b\nfind int\nfind (x -> y) -> [x] -> [(y, text)]\nfind int -> bool -> (text -> text) -> int\nfind int -> bool -> (text -> text) -> bool\nfind ((int -> int) -> c, c)\n",
    'type nope\ntype (nope)\ntype 1 2\ntype ("a") 2 3\ntype true + nope\ntype 1 + true * 2\ntype (1, 2) + 1\ntype 1 < "a"\ntype 1 && nope\ntype true && 1 || false\ntype true || (1)\ntype 1 == true\ntype [] == [1]\ntype [[]] == [1]\ntype 1 :: [true]\ntype 1 :: 2 :: 3\ntype 1 :: 2 :: []\ntype [] :: []\ntype [1, 2, true, nope]\ntype [[], [1], [true]]\ntype if 1 then nope else 3\ntype if true then 1 else "b"\ntype if true then [] else [(1, "")]\ntype case 1 of [] -> 1 | x :: y -> 2\ntype case [1] of [] -> true | x :: y -> x\ntype case [1] of [] -> [] | x :: x -> x\ntype case [] of [] -> [] | h :: t -> h\n',
    "type \\x. x x\ntype \\x y. x y x\ntype \\f. (f 1, f true)\ntype let f = \\x. x in (f 1, f true, f f)\ntype \\x. let y = x in (y 1, y true)\ntype \\x. let y = [x] in y\ntype \\x. let f = \\z. x in (f 1, f true, f)\ntype \\x x. x\ntype \\x. \\x. x + 1\nlet rec f = \\x. f\nlet rec f = f\ntype f 1\nlet rec g = \\x. g (x + 1)\ntype g true\nlet rec h = \\x. [h x]\ntype let rec p = \\x. (p 1, p true) in p\ntype let rec p = \\x. if x < 1 then [] else x :: p (x - 1) in (p 3, p)\ntype \\y. let rec p = \\x. if true then y else p x in p\ntype \\x. case x of [] -> x | a :: b -> (let c = a in c :: [1])\n",
    "let id = \\x. x\nlet id2 = id id\nlet const = \\x y. x\nlet comp = \\f g x. f (g x)\nlet flip = \\f x y. f y x\nfind int -> int\nfind a -> a\nfind (a -> b) -> a -> b\nlet id = 3\nlet id = id true\ntype id2 id2\nfind int\nfind a -> b -> a\nfind (a -> b -> c) -> b -> a -> c\ntype flip const\ntype comp comp comp\ntype flip flip\nlet pair = \\a b f. f a b\ntype pair (pair 1 true) id2\nassume id : a\ntype id id + id\n",
    'type \\a b c d e f g h i j k l m n o p q r s t u v w x y z a1 b1 c1. (a1, z, b1)\ntype \\a b c d e f g h i j k l m n o p q r s t u v w x y z aa bb. bb aa z y\ntype (((((1)))))+  ((2))*3-4\n   type  \\  f  . f(1)[2]("x",true)"y"\ntype\\x. x\nlet f=\\x.x::[]\ntype f(f 1)==[[002]]\ntype "#"\ntype 1<2&&true||false==(1==2)\ntype "\\x. ("\n',
    'let rec fold = \\f s xs. case xs of [] -> s | y :: ys -> f y (fold f s ys)\nlet sum = fold (\\a b. a + b) 0\nlet append = \\x y. fold (\\h t. h :: t) y x\nlet rec zip = \\x y. case x of [] -> [] | a :: b -> case y of [] -> [] | c :: d -> (a, c) :: zip b d\nlet len = fold (\\x n. n + 1) 0\ntype append [1] (append [true] [])\ntype zip [1, 2] ["a"]\ntype sum (zip [1] [2])\ntype len (zip [1] [true]) + sum [1]\ntype fold (\\x. x) 1\ntype fold (\\x. x)\nfind [int] -> int\nfind [a] -> [b] -> [(a, b)]\nfind [a] -> [a] -> [a]\n',
]

HAND["frames"] = [
    'message point\n  x s8\n  y s8\nend\nmessage shape\n  fixed 4 10\n  kind u2\n  align\n  n u8\n  title text n when kind = 1\n  points point times n when kind = 2\n  tag text 3\n  sum\nend\nencode shape {kind: 1, n: 2, title: "hi", tag: "A"}\nencode shape {kind: 2, n: 1, points: [{x: 5, y: -300}], tag: ""}\ndecode shape a8 02 01ff 05fd 000000 ac\ndecode shape a4026869 410000 be\ndecode shape a4026869\nencode point {x: 1, y }\nmessage bad\n  n s8\n  list u4 times n\nend\n',
    "",
    "# nothing\n\nencode\nencode p\ndecode\ndecode p 00\nencode p 3\nsize p\nend\nmessage\nx u8\nend\nmessage 1a\nx u8\nend\nmessage a b\nx u8\nend\nmessage u8\nx u8\nend\nmessage s\nx u8\nend\nmessage text\nx u8\nend\nmessage s\ny u8\nend\nmessage A\nend\nmessage e\n\n# just this\nend\nmessage s\nend\nencode s {x: 7}\nencode e {}\nmessage last\nx u8\nencode s {x: 7}\n",
    "message m0\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x\nend\nmessage m1\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 u8\nend\nmessage m2\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u0\nend\nmessage m3\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u33\nend\nmessage m4\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x s1\nend\nmessage m5\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x s33\nend\nmessage m6\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times\nend\nmessage m7\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times 0\nend\nmessage m8\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times 1000\nend\nmessage m9\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times b\nend\nmessage m10\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times c\nend\nmessage m11\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times d\nend\nmessage m12\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times e\nend\nmessage m13\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 times zz\nend\nmessage m14\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x text\nend\nmessage m15\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x text 0\nend\nmessage m16\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x text q\nend\nmessage m17\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x text a times q when q = 1\nend\nmessage m18\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x text 3 times 2 when b = 1\nend\nmessage m19\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 when a = 1 times 2\nend\nmessage m20\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 when a=1\nend\nmessage m21\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 when a = -1\nend\nmessage m22\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8 when a = 99999\nend\nmessage m23\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed 8\nend\nmessage m24\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed 0 0\nend\nmessage m25\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed 33 1\nend\nmessage m26\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed 4 16\nend\nmessage m27\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed 4 015\nend\nmessage m28\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  fixed x 1\nend\nmessage m29\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  align 3\nend\nmessage m30\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  align\nend\nmessage m31\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  sum 8\nend\nmessage m32\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  sum\nend\nmessage m33\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  a u99\nend\nmessage m34\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  a u8\nend\nmessage m35\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  nope\nend\nmessage m36\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x nope\nend\nmessage m37\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x m22\nend\nmessage m38\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x m22 times a\nend\nmessage m39\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  X u8\nend\nmessage m40\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  text u8\nend\nmessage m41\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u8x\nend\nmessage m42\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u08 times 03\nend\nmessage m43\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x flag times 2x\nend\nmessage m44\n  a u4\n  b s4\n  c u17\n  d u2 times 2\n  e u2 when a = 1\n  x u0 times 0\nend\nencode m22 {a: 1, b: -8, c: 131071, d: [0, 3], e: 2, x: 255}\nencode m30 {a: 1, b: -8, c: 0, d: [0, 3], e: 2}\nencode m27 {a: 2, b: 7, c: 0, d: [0, 3]}\n",
    'message p\nx u8\ny text 4\nend\nencode p\nencode p {\nencode p {x\nencode p {x:\nencode p {x: 1\nencode p {x: 1,\nencode p {x: 1,}\nencode p {,}\nencode p {}\nencode p {} }\nencode p {X: 1}\nencode p {x 1}\nencode p {x: 1 y: 2}\nencode p {x: 1 2}\nencode p {x: - 1}\nencode p {x: -}\nencode p {x: [1, ]}\nencode p {x: [ ], y: "ab}\n   encode   p   {x: "abc   \nencode p {x: true}\nencode p x\nencode p{x: 1}\nencode p {x: 1, y: "a\\b"}\nencode p{ x: 1}\nencode q {\nencode p {1: 2}\nencode p {x1 : 2, 3}\nencode p " \nencode p {x: 1, y: "  "}   \n',
    'message in\na u3\nb s5\nend\nmessage out\nn u2\np in\nq in times n\nt text n when n = 2\nz text 2 times 2\nend\nencode out 5\nencode out [1]\nencode out {n: 1, foo: 2, n: 3}\nencode out {n: 1, n: 3, foo: 1}\nencode out {p: 3}\nencode out {n: "a"}\nencode out {n: 4}\nencode out {n: -1}\nencode out {n: 1}\nencode out {n: 1, p: 3}\nencode out {n: 1, p: {a: 8, b: 1}}\nencode out {n: 1, p: {a: 7, b: 16}}\nencode out {n: 1, p: {a: 7, b: -17}}\nencode out {n: 1, p: {a: 7, b: -16, in: 3}}\nencode out {n: 1, p: {a: 7, b: -16}, q: {}}\nencode out {n: 1, p: {a: 7, b: -16}, q: []}\nencode out {n: 1, p: {a: 7, b: -16}, q: [4]}\nencode out {n: 1, p: {a: 7, b: -16}, q: [{b: 1}]}\nencode out {n: 1, p: {a: 7, b: -16}, q: [{b: 1, a: 2}], t: 1}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: []}]}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: 0}]}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: 0}], t: 3}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: 0}], t: "abc"}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: 0}], t: "ab", z: ["", "xyz"]}\nencode out {n: 2, p: {a: 7, b: -16}, q: [{b: 1, a: 2}, {b: 2, a: 0}], t: "ab", z: ["", "x"]}\nencode out {n: 0, z: ["yz", "x"], p: {a: 7, b: -0}, q: []}\ndecode out 3 f002161628000000\ndecode out 38 00\ndecode out 380000000000\ndecode out 38000000001\n',
    "message one\na u4\nalign\nb u4\nsum\nend\nmessage two\nf u3\ni one times 2\nfixed 5 21\nsum\nend\nencode one {a: 9, b: 6}\ndecode one 906 0f0\ndecode one 9060f0ff00\ndecode one 9060f001\ndecode one 9160f0\ndecode one 9061f0\ndecode one 9060f1\ndecode one 90\ndecode one 9\ndecode one 9x\ndecode one\ndecode one 9060\nencode two {f: 5, i: [{a: 1, b: 2}, {a: 15, b: 15}]}\ndecode two b2040687e1e0d5 97\ndecode two a2040607a1fe1e1d5\ndecode two ffffffffffffffffff\ndecode zero\n",
    'message t\nn u8\ns text n\nk text 4 times 2\nend\ndecode t 03 41225c 41004200 00000000\ndecode t 02 0000 7e7f1fFF 20202000\ndecode t 00 00000000 00000041\ndecode t 05 41\ndecode t 01 41 414243\nencode t {n: 3, s: "a\\\\", k: ["abcd", ""]}\nencode t {n: 3, s: "a\\\\", k: ["abcde", ""]}\nencode t {n: 4, s: "a\\\\", k: ["abcd", ""]}\nencode t {n: 0, s: "", k: ["# x"]}\n',
    "message a\nx u3 \nend\nmessage opt\nk u2\nv u7 when k = 1\nw a when k = 2\nl a times k when k = 3\nm a times k\nend\nencode opt {k: 0, m: []}\ndecode opt 00\ndecode opt 20\ndecode opt 0000\nencode opt {k: 1, v: 100, m: [{x: 7}]}\ndecode opt 727f\ndecode opt 723e\ndecode opt 723c\nencode opt {k: 2, w: {x: 1}, m: [{x: 7}, {x: 0}]}\nencode opt {k: 3, l: [{x: 1}, {x: 2}, {x: 3}], m: [{x: 7}, {x: 0}, {x: 5}]}\nencode opt {k: 3, m: [{x: 7}, {x: 0}, {x: 5}], w: {x: 1}}\nencode opt {k: 0, l: []}\ndecode opt ffff\ndecode opt ffffffff\nmessage maybe\n h opt\n z u1 when h = 1\nend\nmessage none\n c u1\n q u8 when c = 5\nend\nencode none {c: 1}\ndecode none 80\ndecode none c0\n",
    "message big\na u32\nb s32\nc u16\nd s2\nend\nencode big {a: 4294967295, b: -2147483648, c: 65535, d: -2}\nencode big {a: 4294967296, b: -2147483648, c: 65535, d: -2}\nencode big {a: 0, b: 2147483648, c: 65535, d: -2}\nencode big {a: 0, b: 2147483647, c: 65536, d: -2}\nencode big {a: 0, b: 2147483647, c: 0, d: 2}\nencode big {a: 00, b: -007, c: 0, d: 01}\ndecode big ffffffff 80000000 ffff 80\ndecode big ffffffff 80000000 ffff 81\ndecode big ffffffff 80000000 ffff\ndecode big ffffffff 80000000 ffff 80 00 0000\nmessage end2\nalign\nend\nencode end2 {}\ndecode end2\ndecode end2 00\ndecode end2 0\nmessage only\nsum\nend\nencode only {}\ndecode only 00\ndecode only 01\n",
]

HAND["terrain"] = [
    "map\n9 8 7 6 5\n8 2 3 6 4\n7 3 9 1 3\n9 8 7 6 5\nend\nlakes\nrivers 3\ndrain 2 2\nflood 5 2 2\npeaks 3\nwalk 3 1 5 3 1\nview 1 2 1\nlevel 4 3 3 2 4\nraise 6 1 1 2 2\nshow\nundo\nwalk 0 1 1 1 5\ndrain 5 1\n",
    "",
    "# none\nshow\nlakes\nlakes 1\nraise 1 1 1 1\nraise 0 1 1 1 1\nraise 1 1 1 1 201\nraise x 0 1 1 1\nlevel 1000 1 1 1 1\nlevel -1 1 1 1 1\nundo\nwalk 0 1 1 1 1\nrivers 0\nrivers 40001\npeaks 0\npeaks 1000\nend\nmap\nshow\n",
    "map x\n1 2\nend\nmap\nend\nmap\n1 2\n3\nend\nmap\n1 1000\nend\nmap\n1 -2\nend\nmap\n1 a\nend\nshow\nmap\n\n  001 02\n# comment\n3 999\n  end  \nshow\nraise 1 1 1 2 2\nraise 5 2 1 1 1\nshow\nundo\nshow\nundo\nraise 2 1 1 3 1\nraise 2 3 3 1 1\nlower 2 1 1 1 1\nlower 1 1 1 1 1\nshow\nmap 2\n1\nend\nundo\nmap\n5\nend\nundo\nshow\nmap\n1\n",
    "map\n7\nend\nlakes\nrivers 1\nrivers 2\ndrain 1 1\ndrain 1 2\nflood 7 1 1\nflood 8 1 1\npeaks 7\npeaks 8\nwalk 0 1 1 1 1\nwalk 0 1 1 2 1\nview 0 1 1\nlevel 0 1 1 1 1\npeaks 1\n",
    "map\n5 5 5 5 5\n5 1 5 2 5\n5 5 1 5 5\n5 3 5 5 4\n5 5 5 5 5\nend\nlakes\nrivers 2\nrivers 1\ndrain 3 3\ndrain 2 4\nflood 6 1 1\nflood 5 2 2\nflood 1 2 2\nlower 1 3 5 3 4\nlakes\nrivers 3\ndrain 2 2\ndrain 3 3\nundo\nlevel 0 2 2 4 4\nlakes\nrivers 5\ndrain 3 3\n",
    "map\n9 1 9 1 8\n1 1 5 1 1\n7 2 9 3 6\n7 7 1 1 6\nend\npeaks 1\npeaks 7\npeaks 9\nraise 1 1 1 1 1\npeaks 1\nlevel 4 1 1 4 5\npeaks 4\npeaks 5\nraise 3 2 2 3 3\npeaks 1\nlevel 9 2 3 2 3\npeaks 1\npeaks 8\n",
    "map\n0 0 0 0\n0 0 0 0\n0 0 0 0\nend\nwalk 0 1 1 3 4\nwalk 0 3 4 1 1\nwalk 0 3 1 1 4\nraise 5 2 1 2 3\nwalk 4 1 1 3 1\nwalk 5 1 1 3 1\nwalk 999 2 1 2 3\nraise 3 1 4 3 4\nwalk 5 1 1 3 1\nwalk 3 1 1 3 1\nwalk 2 1 1 3 1\nwalk 9 2 2 3 4\n",
    "map\n1 2 3 4 5 6 7\n1 3 2 6 6 9 9\n9 1 1 0 5 5 20\nend\nview 0 1 1\nview 1 1 1\nview 9 1 7\nview 0 3 4\nview 3 2 3\nview 999 2 4\nview 0 1 8\nview 0 4 1\nwalk 9 4 1 1 8\nraise 1 1 1 4 9\nraise 1 3 7 1 8\n",
    "map\n9 9 9 9 9 9\n9 1 9 1 1 9\n9 1 8 2 9 9\n9 9 9 7 7 3\n9 5 9 9 9 9\n9 9 9 9 0 9\nend\nlakes\nrivers 4\ndrain 2 2\ndrain 2 5\ndrain 6 5\nflood 8 2 2\nflood 9 2 2\nflood 10 5 2\npeaks 1\nwalk 8 2 2 2 5\nwalk 3 2 2 2 5\nlevel 0 5 1 5 6\nlakes\nrivers 6\n",
]

HAND["tricks"] = [
    "players ann bob cat dan\ndeal H ann KA.2.3. Q.K.T.9 .Q5.K.A J.A.2.A\ndeal H ann KA.2.3. Q.K.T.9 .Q5.K.A J.A.A.2\nbid ann 2\nbid bob 2\nbid bob pass\nbid cat 3\nbid dan pass\nbid ann pass\nbid bob pass\nhint\nplay dan DA\nplay ann SA\nplay ann D3\ntable\nsolve\nfinish\nscores\n",
    "",
    "# none\nscores\ntable\nplayers a b c\nplayers a b c a\nplayers a b c D\nplayers a b c d1\nundo x\ndeal S a A... K... Q... J...\nrefuse\nhand a\nplayers a b c d\nscores\ntable\ntricks\nhand a\nhand z\nundo\nsolve\nhint\nfinish\nbid a 1\nplay a SA\nbid z 1\nplay z SA\n",
    "players ann bob cat dan\ndeal X ann A... K... Q... J...\ndeal S Ann A... K... Q... J...\ndeal S eve A... K... Q... J...\ndeal S eve A.. K... Q... J...\ndeal S ann ... K... Q... J...\ndeal S ann AA... K... Q... J...\ndeal S ann A1... K... Q... J...\ndeal S ann AKQJT98765432.2.. K... Q... J...\ndeal S ann A... K.2.. Q... J...\ndeal S ann A... K... Q... A...\ndeal S ann 2A... K3... 3K... J4...\ndeal S ann A... K... Q... J...\ndeal S ann A... K... Q... J...\nbid ann 0\nbid ann 14\nbid ann Pass\nbid ann 2\nbid bob 1\nbid ann 01\nbid bob 1\nbid bob 2\nplay bob SK\nbid bob pass\nbid cat pass\ntable\nbid dan pass\nbid ann pass\nplay bob S1\nplay bob S10\nplay bob SK\ntable\nundo\ntable\nundo\ntable\nbid dan pass\nfinish\ntable\ntricks\nundo\nscores\nhand ann\n",
    "players ann bob cat dan\nundo\ndeal N cat A... K... Q... J...\nundo\nbid cat pass\nbid dan pass\nbid ann pass\ntable\nundo\nundo\nundo\nundo\ntable\nbid cat pass\nbid dan pass\nbid ann pass\nbid bob pass\nundo\ntable\ntricks\nhint\nscores\nhand dan\ndeal N dan A... K... Q... J...\nbid dan pass\nbid ann pass\nbid bob pass\nbid cat 1\nbid dan pass\nbid ann pass\nbid bob pass\nsolve\nhint\nplay dan SJ\nplay ann SA\nplay bob SK\nplay cat SQ\nscores\nplayers bob ann cat dan\nscores\ntable\n",
    "players ann bob cat dan\ndeal N ann AK.2.. QJ.3.. T9..2. ..34.2\nbid ann 3\nbid bob pass\nbid cat pass\nbid dan pass\nplay ann SA\nplay bob DA\nplay bob S2\nplay bob H3\nplay bob SQ\nplay cat D2\nplay cat S9\nplay dan C2\nplay bob SJ\nplay ann H2\nplay bob SJ\nplay bob H3\nplay cat ST\nplay dan D3\ntable\ntricks\nsolve\nhint\nplay bob SJ\nplay cat D2\nplay dan D4\nplay ann SK\ntricks\ntable\nscores\ndeal S bob A... K... Q... J...\nscores\ntable\n",
    "players ann bob cat dan\ndeal C ann .AKQJT9.. .876543.. ....  \ndeal C ann .AKQJ9.. .87654.. AKQJT... 87653...\nbid ann 5\nbid bob pass\nbid cat pass\nbid dan pass\nsolve\nhint\nfinish\nplay bob H8\nplay cat SA\nplay dan S3\nplay ann H9\nhint\nsolve\ntable\nundo\nhint\nplay ann HA\nfinish\nscores\n",
    "players ann bob cat dan\ndeal D bob AT.7.K. K2..Q3. Q.A.2.3 J.K..A4\nbid bob 1\nbid cat pass\nbid dan 2\nbid ann 3\nbid bob pass\nbid cat pass\nbid dan pass\nhint\nplay bob D3\nhint\nplay cat D2\nhint\nplay dan C4\nhint\nsolve\nplay ann DK\nundo\nundo\nundo\nundo\nundo\ntable\nbid dan 4\nbid ann pass\nbid bob pass\nbid cat pass\nfinish\ntricks\nscores\n",
    "players ann bob cat dan\ndeal S dan 23456789TJQKA... .23456789TJQKA.. ..23456789TJQKA. ...23456789TJQKA\nbid dan 7\nbid ann 13\nbid bob pass\nbid cat pass\nbid dan pass\nplay bob H2\nplay cat D3\nplay dan C4\nplay ann S5\nplay ann S2\nplay bob HA\nplay cat DA\nplay dan CA\ntable\nhint\ntricks\nplayers a b c d\nplayers d c b\ntable\n",
    "players ann bob cat dan\ndeal H ann K.Q.J.T T.K.Q.J J.T.K.Q Q.J.T.K\nbid ann 1\nbid bob 2\nbid cat 3\nbid dan 4\nbid ann pass\nbid bob pass\nbid cat pass\nsolve\nhint\nfinish\nscores\ndeal N ann K.Q.J.T T.K.Q.J J.T.K.Q Q.J.T.K\nbid ann pass\nbid bob pass\nbid cat pass\nbid dan 1\nbid ann pass\nbid bob pass\nbid cat pass\nfinish\ntricks\nscores\ndeal N ann K.Q.J.T T.K.Q.J J.T.K.Q Q.J.T.K\nbid ann pass\nbid bob pass\nbid cat pass\nbid dan pass\nscores\ntable\n",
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
        words.insert(spot, rng.choice(["x", "7", "0", "Q"]))
    elif action == 2:
        words[spot] = rng.choice(["0", "?", "zz", "9999", "-3"])
    else:
        words[spot] = words[spot][:-1] + rng.choice("aZ3(%")
    return " ".join(words) or "x"


# ----------------------------------------------------------------- infer
_GLOBALS = [
    ("map", "let rec map = \\f xs. case xs of [] -> [] | y :: ys -> f y :: map f ys"),
    ("fold", "let rec fold = \\f s xs. case xs of [] -> s | y :: ys -> f y (fold f s ys)"),
    ("fst", "assume fst : (a, b) -> a"),
    ("snd", "assume snd : (a, b) -> b"),
    ("comp", "let comp = \\f g x. f (g x)"),
    ("id", "let id = \\x. x"),
    ("const", "let const = \\x y. x"),
    ("len", "assume len : [a] -> int"),
    ("words", "assume words : text -> [text]"),
]
_BASE = ["int", "bool", "text"]


def _random_type(rng, depth):
    roll = rng.random()
    if depth == 0 or roll < 0.6:
        return rng.choice(_BASE)
    if roll < 0.75:
        return ("list", _random_type(rng, depth - 1))
    if roll < 0.9:
        return ("pair", _random_type(rng, depth - 1), _random_type(rng, depth - 1))
    return ("fun", _random_type(rng, depth - 1), _random_type(rng, depth - 1))


def _type_text(kind):
    if isinstance(kind, str):
        return kind
    parts = [_type_text(k) for k in kind[1:]]
    return {"list": "[%s]", "pair": "(%s, %s)", "fun": "((%s) -> %s)"}[kind[0]] % tuple(parts)


def _leaf(kind, rng):
    if kind == "int":
        return str(rng.randint(0, 99))
    if kind == "bool":
        return rng.choice(["true", "false"])
    if kind == "text":
        return rng.choice(['"a"', '"some words"', '""'])
    if kind[0] == "list":
        return "[]"
    if kind[0] == "pair":
        return "(%s, %s)" % (_leaf(kind[1], rng), _leaf(kind[2], rng))
    return "(\\u. %s)" % _leaf(kind[2], rng)


def _expression(kind, scope, depth, rng):
    """An expression of the given type; now and then one of another type."""
    if rng.random() < 0.012:
        kind = _random_type(rng, 1)
    known = [name for name, other in scope if other == kind]
    if known and rng.random() < 0.4:
        return rng.choice(known)
    if depth == 0:
        return _leaf(kind, rng)

    def sub(other, extra=()):
        return _expression(other, scope + list(extra), depth - 1, rng)

    name = rng.choice("pqrstvw") + rng.choice(["", "1", "x"])
    other = _random_type(rng, 1)
    roll = rng.random()
    if roll < 0.10:
        return "(if %s then %s else %s)" % (sub("bool"), sub(kind), sub(kind))
    if roll < 0.22:
        return "(let %s = %s in %s)" % (name, sub(other), sub(kind, [(name, other)]))
    if roll < 0.30:
        return "(case %s of [] -> %s | %s :: z -> %s)" % (
            sub(("list", other)), sub(kind), name, sub(kind, [(name, other), ("z", ("list", other))]))
    if roll < 0.40:
        return "((\\%s. %s) %s)" % (name, sub(kind, [(name, other)]), sub(other))
    if roll < 0.46:
        return "(fst (%s, %s))" % (sub(kind), sub(other))
    if roll < 0.52:
        return "(id %s)" % sub(kind)
    if roll < 0.56:
        return "(const %s %s)" % (sub(kind), sub(other))
    if kind == "int":
        return rng.choice([lambda: "(%s %s %s)" % (sub("int"), rng.choice("+-*"), sub("int")),
                           lambda: "(len %s)" % sub(("list", other)),
                           lambda: "(fold (\\m n. m + n) %s %s)" % (sub("int"), sub(("list", "int")))])()
    if kind == "bool":
        return rng.choice([lambda: "(%s < %s)" % (sub("int"), sub("int")),
                           lambda: "(%s == %s)" % (sub(other), sub(other)),
                           lambda: "(%s %s %s)" % (sub("bool"), rng.choice(["&&", "||"]), sub("bool"))])()
    if kind == "text":
        return "(snd (%s, %s))" % (sub(other), sub("text"))
    if kind[0] == "list":
        if roll < 0.7:
            return "[" + ", ".join(sub(kind[1]) for _ in range(rng.randint(0, 3))) + "]"
        if roll < 0.85:
            return "(%s :: %s)" % (sub(kind[1]), sub(kind))
        return "(map %s %s)" % (sub(("fun", other, kind[1])), sub(("list", other)))
    if kind[0] == "pair":
        return "(%s, %s)" % (sub(kind[1]), sub(kind[2]))
    return "(\\%s. %s)" % (name, sub(kind[2], [(name, kind[1])]))


def _bounded(kind, scope, depth, rng):
    while True:
        text = _expression(kind, scope, depth, rng)
        if len(text) < 450:
            return text


def _loose(depth, names, rng):
    """An expression without regard to types."""
    roll = rng.random()
    if depth == 0 or roll < 0.25:
        return rng.choice(names + ["1", "true", "[]"])

    def sub(extra=()):
        return _loose(depth - 1, names + list(extra), rng)

    name = rng.choice("xyzfg")
    if roll < 0.5:
        return "(\\%s. %s)" % (name, sub([name] * 3))
    if roll < 0.75:
        return "(%s %s)" % (sub(), sub())
    if roll < 0.85:
        return "(let %s%s = %s in %s)" % (rng.choice(["", "rec "]), name, sub([name]), sub([name] * 2))
    return rng.choice(["(%s, %s)", "[%s, %s]", "(%s :: %s)", "(%s == %s)"]) % (sub(), sub())


def _infer(rng):
    lines = [text for _, text in _GLOBALS if rng.random() < 0.95]
    scope = []
    for _ in range(rng.choice([4, 10, 20, 35, 50])):
        roll = rng.random()
        if roll < 0.35:
            name = rng.choice("abcdefgh") + rng.choice(["", "2"])
            kind = _random_type(rng, 2)
            line = "let %s = %s" % (name, _bounded(kind, scope, rng.randint(0, 3), rng))
            scope = [pair for pair in scope if pair[0] != name] + [(name, kind)]
        elif roll < 0.55:
            line = "type " + _bounded(_random_type(rng, 2), scope, rng.randint(1, 3), rng)
        elif roll < 0.82:
            names = ["id", "const", "map", "comp", "fst"]
            line = rng.choice(["type ", "let k = ", "let rec k = "]) + _loose(rng.randint(2, 4), names, rng)
        elif roll < 0.92:
            line = "find " + rng.choice([_type_text(_random_type(rng, 1)), "a -> a", "int -> int", "[a] -> int",
                                         "(a, a) -> a", "(int -> b) -> [int] -> [b]", "a"])
        else:
            line = rng.choice(["", "# note", "print 3", "type [1, 2", "assume q : int -> [text]"])
        if line and rng.random() < 0.1:
            spot = rng.randrange(len(line))
            line = line[:spot] + rng.choice([")", "(", "::", "?", "->", "", "[", " + ", "true "]) + line[spot + 1:]
        lines.append(line)
    return _join(lines)


# ---------------------------------------------------------------- frames
def _description(name, known, rng):
    """Item lines and the structure (kind, details...) used to make values."""
    lines, items, counters = [], [], []
    for number in range(rng.randint(1, 6)):
        roll = rng.random()
        if roll < 0.22 and number:
            text = rng.choice(["align", "sum", "fixed %d %d" % (rng.randint(3, 12), rng.randint(0, 7))])
            lines.append("  " + text)
            continue
        field = "abcdefgh"[number]
        if roll < 0.45:
            bits = rng.randint(1, 3)
            lines.append("  %s u%d" % (field, bits))
            items.append((field, ("u", bits), None, None))
            counters.append((field, bits))
            continue
        kind = rng.choice([("u", rng.randint(1, 32)), ("s", rng.randint(2, 20)), ("text", rng.randint(1, 5))])
        if known and rng.random() < 0.5:
            kind = ("message", rng.choice(known))
        elif counters and rng.random() < 0.3:
            kind = ("text", rng.choice(counters)[0])
        line = "  %s %s" % (field, {"u": "u%s", "s": "s%s", "text": "text %s",
                                    "message": "%s"}[kind[0]] % (kind[1] if kind[0] != "message" else kind[1][0]))
        times = when = None
        if rng.random() < 0.3:
            times = rng.choice(counters)[0] if counters and rng.random() < 0.7 else rng.randint(1, 3)
            line += " times %s" % times
        if counters and rng.random() < 0.3:
            counter, bits = rng.choice(counters)
            when = (counter, rng.randrange(min(2 ** bits, 3)))
            line += " when %s = %d" % when
        lines.append(line)
        items.append((field, kind, times, when))
    return ["message " + name] + lines + ["end"], (name, items)


def _value(message, rng, wrong):
    """The text of a value; `wrong` is the chance of each kind of mistake."""
    counts, pairs = {}, []
    for field, kind, times, when in message[1]:
        if when and counts.get(when[0]) != when[1] and rng.random() >= wrong:
            continue
        if rng.random() < wrong:
            continue
        size = counts.get(times, 0) if isinstance(times, str) else times
        if times is None:
            text, number = _single(kind, counts, rng, wrong)
            counts[field] = number
        else:
            size += rng.random() < wrong
            text = "[" + ", ".join(_single(kind, counts, rng, wrong)[0] for _ in range(size)) + "]"
        pairs.append(field + ": " + text)
        if rng.random() < wrong:
            pairs.append(rng.choice(["a: 1", "zz: 0"]))
    if rng.random() < 0.3:
        rng.shuffle(pairs)
    return "{" + ", ".join(pairs) + "}"


def _single(kind, counts, rng, wrong):
    if rng.random() < wrong:
        return rng.choice(['"x"', "7", "[]", "{}", "-1", "99999999999"]), 0
    if kind[0] == "message":
        return _value(kind[1], rng, wrong), 0
    if kind[0] == "text":
        size = counts.get(kind[1], 0) if isinstance(kind[1], str) else rng.randint(0, kind[1])
        return '"' + "".join(rng.choice("abc XYZ019,{}\\#") for _ in range(size)) + '"', 0
    if kind[0] == "u":
        number = rng.randrange(2 ** kind[1])
    else:
        number = rng.randrange(-2 ** (kind[1] - 1), 2 ** (kind[1] - 1))
    return str(number), number


def _frames(rng):
    lines, known = [], []
    for name in ["head", "part", "body", "whole"][:rng.randint(1, 4)]:
        block, message = _description(name, known, rng)
        known.append(message)
        if rng.random() < 0.08:
            spot = rng.randrange(len(block) - 1)
            block[spot] = _corrupt(block[spot], rng)
        lines += block
    for _ in range(rng.choice([3, 8, 16, 30])):
        message = rng.choice(known)
        roll = rng.random()
        if roll < 0.6:
            line = "encode %s %s" % (message[0], _value(message, rng, rng.choice([0, 0, 0.05])))
            if rng.random() < 0.1:
                spot = rng.randrange(len(line))
                line = line[:spot] + rng.choice(["}", "", "[", ",", '"', "-", " "]) + line[spot + 1:]
        elif roll < 0.95:
            data = "".join(rng.choice("000000001248f") for _ in range(2 * rng.randint(0, 14)))
            line = "decode %s %s" % (message[0], data)
            if rng.random() < 0.05:
                line = _corrupt(line, rng)
        else:
            line = rng.choice(["", "# note", "encode", "decode foot 00", "sum", "encode head 5"])
        lines.append(line)
    return _join(lines)


# --------------------------------------------------------------- terrain
def _heights(rows, cols, rng):
    """Rows of heights, either rough or smoothed."""
    top = rng.choice([3, 9, 9, 30, 300])
    grid = [[rng.randint(0, top) for _ in range(cols)] for _ in range(rows)]
    if rng.random() < 0.4:
        grid = [[(grid[r][c] + grid[r - 1][c] + grid[r][c - 1] + grid[r - 1][c - 1]) // 4
                 for c in range(cols)] for r in range(rows)]
    return ["map"] + [" ".join(map(str, row)) for row in grid] + ["end"], top


def _terrain(rng):
    rows, cols = rng.randint(1, 9), rng.randint(1, 10)
    lines, top = _heights(rows, cols, rng)
    if rng.random() < 0.1:
        lines[rng.randrange(1, len(lines))] += rng.choice([" 5", " x", " 1000"])

    def cell():
        return "%d %d" % (rng.randint(1, rows + (rng.random() < 0.04)), rng.randint(1, cols + (rng.random() < 0.04)))

    for _ in range(rng.choice([4, 10, 20, 35, 50])):
        line = rng.choices([
            "%s %d %s %s" % (rng.choice(["raise", "lower", "level"]), rng.randint(1, max(2, top // 3)), cell(), cell()),
            "undo", "show", "lakes", "rivers %d" % rng.randint(1, 8), "drain " + cell(),
            "flood %d %s" % (rng.randint(1, top + 1), cell()), "peaks %d" % rng.randint(1, max(1, top // 3)),
            "walk %d %s %s" % (rng.randint(0, top), cell(), cell()), "view %d %s" % (rng.randint(0, top), cell()),
            rng.choice(["", "# note", "dig 3", "map 3\nend"])],
            [6, 2, 2, 3, 3, 3, 3, 3, 5, 3, 1])[0]
        if line and rng.random() < 0.05 and "map" not in line:
            line = _corrupt(line, rng)
            if line.split()[:1] == ["map"]:
                line = "x"
        lines.append(line)
    return _join(lines)


# ---------------------------------------------------------------- tricks
_SUITS, _RANKS = "SHDC", "AKQJT98765432"


def _hand_text(cards):
    return ".".join("".join(r for s, r in cards if s == suit) for suit in _SUITS)


class _Table:
    """Follows a deal closely enough to propose mostly sensible moves."""

    def __init__(self, names, size, rng):
        pack = [(s, r) for s in _SUITS for r in _RANKS]
        if rng.random() < 0.7:
            pack = [card for card in pack if card[1] in _RANKS[:max(size + 1, 5)]]
        rng.shuffle(pack)
        self.names, self.size, self.rng = names, size, rng
        self.hands = [pack[i * size:(i + 1) * size] for i in range(4)]
        self.trump = rng.choice("SHDCN")
        self.turn = rng.randrange(4)
        self.line = "deal %s %s %s" % (self.trump, names[self.turn], " ".join(map(_hand_text, self.hands)))

    def auction(self):
        lines, highest, declarer, passes = [], 0, None, 0
        while passes < 3 or (passes == 3 and declarer is None):
            call = "pass"
            if highest < self.size and self.rng.random() < 0.35:
                highest = self.rng.randint(highest + 1, self.size)
                call, declarer, passes = str(highest), self.turn, 0
            else:
                passes += 1
            lines.append("bid %s %s" % (self.names[self.turn], call))
            self.turn = (self.turn + 1) % 4
        if declarer is None:
            return lines, False
        self.turn = (declarer + 1) % 4
        return lines, True

    def trick(self):
        lines, cards = [], []
        for _ in range(4):
            hand = self.hands[self.turn]
            legal = [c for c in hand if cards and c[0] == cards[0][1][0]] or hand
            card = self.rng.choice(legal)
            hand.remove(card)
            cards.append((self.turn, card))
            lines.append("play %s %s%s" % ((self.names[self.turn],) + card))
            self.turn = (self.turn + 1) % 4
        led = cards[0][1][0]
        self.turn = max(cards, key=lambda c: (c[1][0] == self.trump, c[1][0] == led, -_RANKS.index(c[1][1])))[0]
        return lines


def _tricks(rng):
    names = rng.sample(["ann", "bob", "cat", "dan", "eve", "fay"], 4)
    lines = ["players " + " ".join(names)]
    reports = ["table", "tricks", "scores", "solve", "hint", "hand " + names[0]]
    for _ in range(rng.randint(1, 4)):
        size = rng.choice([1, 2, 3, 4, 4, 5, 5, 7])
        table = _Table(names, size, rng)
        lines.append(table.line)
        calls, played = table.auction()
        moves = list(calls)
        if played:
            tricks = rng.randint(0, size) if size <= 4 else rng.randint(size - 4, size)
            for _ in range(tricks):
                moves += table.trick()
        for move in moves:
            if rng.random() < 0.12:
                lines.append(rng.choice(reports))
            if rng.random() < 0.05:
                lines.append(rng.choice(["play %s %s%s" % (rng.choice(names), rng.choice(_SUITS), rng.choice(_RANKS)),
                                         "bid %s %s" % (rng.choice(names), rng.choice(["pass", "1", "9"])),
                                         _corrupt(move, rng), "", "# note", "scores now", table.line]))
            lines.append(move)
            if rng.random() < 0.06:
                lines += ["undo", move]
        if played and rng.random() < 0.7:
            lines += ["table", "solve", "hint", "finish"]
        lines += [rng.choice(reports), "tricks"]
    return _join(lines + ["scores"])


def make(name, rng):
    return {"infer": _infer, "frames": _frames, "terrain": _terrain, "tricks": _tricks}[name](rng)


# ------------------------------------------------------------------- big
def _big_infer(rng):
    lines = [text for _, text in _GLOBALS]
    scope = []
    for number in range(16000):
        kind = _random_type(rng, 2)
        name = "g%d" % (number % 300)
        lines.append("let %s = %s" % (name, _bounded(kind, scope[-20:], 3, rng)))
        scope = [pair for pair in scope if pair[0] != name] + [(name, kind)]
        if number % 200 == 0:
            lines += ["find int -> int", "find a"]
    return _join(lines)


def _big_frames(rng):
    lines = ["message point", "  x s12", "  y s12", "  k u1", "end",
             "message track", "  id u16", "  n u8", "  name text n", "  points point times n",
             "  align", "  extra u32 when n = 40", "  sum", "end",
             "message file", "  fixed 16 51966", "  m u8", "  tracks track times m", "  sum", "end"]
    for _ in range(50):
        tracks = []
        for _ in range(30):
            size = rng.randint(30, 50)
            points = ", ".join("{x: %d, y: %d, k: %d}" % (rng.randint(-2048, 2047), rng.randint(-2048, 2047),
                                                          rng.randint(0, 1)) for _ in range(size))
            extra = ", extra: 77" if size == 40 else ""
            tracks.append('{id: %d, n: %d, name: "%s", points: [%s]%s}' % (
                rng.randrange(65536), size, "ab c" * (size // 4) + "z" * (size % 4), points, extra))
        lines.append("encode file {m: 30, tracks: [%s]}" % ", ".join(tracks))
        size = rng.randint(180, 220)
        data = bytes([1, 2, size]) + b"q" * size + bytes(rng.randrange(256) for _ in range((25 * size) // 8))
        data += b"\0" if 25 * size % 8 else b""
        lines += ["decode track " + (data + bytes([sum(data) % 256])).hex()] * 6
    return _join(lines)


def _big_terrain(rng):
    size = 70
    grid = [[rng.randint(0, 60) for _ in range(size)] for _ in range(size)]
    for _ in range(2):
        grid = [[(grid[r][c] + grid[r - 1][c] + grid[r][c - 1] + grid[r - 1][c - 1] + 1) // 4
                 for c in range(size)] for r in range(size)]
    lines = ["map"] + [" ".join(map(str, row)) for row in grid] + ["end"]
    for step in range(36):
        cells = [rng.randint(1, size) for _ in range(4)]
        lines += ["raise %d %d %d %d %d" % (rng.randint(1, 4), *cells), "lakes", "drain %d %d" % tuple(cells[:2]),
                  "walk %d %d %d %d %d" % (rng.randint(4, 30), *[rng.randint(1, size) for _ in range(4)]),
                  "flood 25 %d %d" % tuple(cells[2:]), "view 2 %d %d" % tuple(cells[:2])]
        if step % 6 == 0:
            lines += ["rivers 20", "peaks 12"]
    return _join(lines + ["undo", "lakes"])


def _big_tricks(rng):
    names = ["ann", "bob", "cat", "dan"]
    lines = ["players " + " ".join(names)]
    for _ in range(24):
        table = _Table(names, 4, rng)
        lines.append(table.line)
        calls, played = table.auction()
        lines += calls
        if played:
            lines += ["solve", "hint", "finish", "tricks"]
    return _join(lines + ["scores"])


def big(name, rng):
    return {"infer": _big_infer, "frames": _big_frames, "terrain": _big_terrain, "tricks": _big_tricks}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in ("infer", "frames", "terrain", "tricks"):
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
