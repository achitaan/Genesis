"""Test inputs: HAND, make(name, rng) and big(name, rng)."""

import random

HAND = {}

HAND["twist"] = [
    "turn R U\nshow\nstatus\nsolve 6\nname $a = [R, U]\norder $a\ncycles $a\nsimplify R L M2 R' U u' U2' D3 L ($a F)'\nundo\nundo\nstatus\nturn (R U] 2\nturn R $b 0\nturn R & U\nturn (($a)999)3\npaint UUUUUUUFULLLFUFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\nturn M2 E2 S2\nsolve 5\nsolve 6\ncycles x R'\n",
    "",
    "# nothing\n\nshow\nstatus\nundo\nundo 1\nsolve\nsolve 0\nsolve 7\nsolve x\nsolve 1\nsolve 1 2\nshow all\nnew cube\npaint\npaint UU RR\nturns R\nTurn R\nstatus x\nname\nturn\n  order\nsimplify   \ncycles\n",
    "turn R &\nturn $\nturn $R\nturn R,\nturn )\nturn ()\nturn (R\nturn (R]\nturn [R]\nturn [R, U\nturn [R U : F )\nturn [R, U, F]\nturn R''\nturn R'2\nturn R2'3\nturn R2 3\nturn 2R\nturn ' R\nname R = U\nname $a U\nname $a =\nname $a = = R\nname $a = R $\n name  $a=R U X\nname $ab = R)\nturn R = U\nturn R:U\nturn R \"\norder $a\n   cycles   [ R2',  U ] Q\nturn Rq\n",
    "turn $x\nturn R0 $x\nturn $x R0\nturn R1000\nturn (R 01)002'\nturn R999\nturn R 0999 U1001\nname $x = $x\nname $x = R U\nname $x = $x $x\nsimplify $x\nname $y = $x2'\nname $x = F\nsimplify $y $x\nsimplify ($y999)2\nsimplify ($y999)3\nturn (R999)10 U10\nturn (R999)10 U11\norder (((((R999)999)999)999)999)999\norder [(R999)5, U]\norder [(R999)5: U20]\norder [(R999)5: U]\nstatus\nundo\nundo\nundo\nstatus\nundo\n",
    "simplify R R' \nsimplify U R L R' L' D\nsimplify U R L2 R' L2 U' F\nsimplify U U' D U\nsimplify D U R R' u U E y d D2\nsimplify R r M l L x R r' M2 l L' x3\nsimplify z B b S f F z'\nsimplify R2 U R U' R4 F4 R\nsimplify [R, U] [U, R]\nsimplify [R U: F2']\nsimplify (R U F')3'\nsimplify U F U2 F4 U\nsimplify L R L R L R\nsimplify R7 U5' F6 D8 B\n",
    "cycles R\ncycles R'\ncycles U2\ncycles M\ncycles E2\ncycles S'\ncycles x\ncycles y\ncycles z2\ncycles r\ncycles R4\ncycles [R, U]2\ncycles [R, U]3\ncycles (R' D' R D)2 U (D' R' D R)2 U'\ncycles (M' U)4\ncycles x y\ncycles R U\norder R\norder R4\norder x y\norder M\norder [R, U]\norder R U\norder R U'\norder R2 U2\norder M U\norder r u\norder R L U2 F B'\ncycles R L U2 F B'\norder (R U2 D' B D')\n",
    "turn x\nstatus\nshow\nsolve 1\nturn y R\nstatus\nshow\nsolve 1\nturn M\nstatus\nsolve 2\nsolve 1\nturn z' L' f\nsolve 4\nshow\nnew\nturn R L' F2\nsolve 2\nsolve 3\nturn U D B\nsolve 6\nsolve 5\nundo\nundo\nstatus\nundo\nshow\nundo\nsolve 6\nundo\nturn M2 E2 S2\nsolve 5\nsolve 6\nturn d\nshow\n",
    "paint UUUUUUUUULLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDD\npaint UUUUUUUUULLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDDD\npaint UUUUUUUUuLLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUUULLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDU\npaint UUUUUUUUULLLFFFRRBBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUUULLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\nundo\nundo\npaint RRRRRRRRRLLLFFFUUUBBBLLLFFFUUUBBBLLLFFFUUUBBBDDDDDDDDD\npaint FFFFFFFFFLLLUUURRRBBBLLLUUURRRBBBLLLUUURRRBBBDDDDDDDDD\npaint FFFFFFFFFUUULLLDDDRRRUUULLLDDDRRRUUULLLDDDRRRBBBBBBBBB\npaint LLLLLLLLLFFFUUUBBBDDDFFFUUUBBBDDDFFFUUUBBBDDDRRRRRRRRR\nstatus\nturn F U\nstatus\nsolve 2\nshow\n",
    "# flipped edge, twisted corner, swapped pieces, all kinds together\npaint UUUUUUUFULLLFUFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUURLLLFFUFRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUFFLLLFURUFRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUFFLLLFUURRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUURURRLLLFFUFURBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUURLLLFFURFRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUUULLLFRFRFRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUFULLLFRFRURBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUFRLLLFRURFFBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUUFLLLFFURRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUDULLLFFFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDUDDDDDDD\npaint UUUUUUULULLLFFFRRRBBBLLLFFFRRRBBBLULFFFRRRBBBDDDDDDDDD\npaint UUUUUUUURLLLFFURFRBBBLLLFFFRRRBBBLLUFRFFRRBBBDDDDDDDDD\npaint UUUUUUUUULLRFFFLRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UBUUUUUUULLLFFFRRRBUBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\npaint UUUUUUUUULLLFFFRRRBBBLLLFFFRRRBBBLDLFFFRRRBBBDDDLDDDDD\nstatus\nshow\n",
    "turn [R2, U2] B'\npaint UUUUUUUFULLLFUFRRRBBBLLLFFFRRRBBBLLLFFFRRRBBBDDDDDDDDD\nsolve 4\nsolve 6\nstatus\nundo\nturn R3 U03 F D L2 B\nsolve 6\nturn D'\nsolve 6\nturn D\nturn B' L2 D' F' U R $a\nturn B' L2 D' F' U R\nstatus\nsolve 3\nturn L D2 R\nsolve 2\nsolve 03\nturn L D2 R\nsolve 3\nshow\n",
]

HAND["land"] = [
    'plot a 0 0 4 0 4 4 0 4\nplot b 2 2 6 2 6 6 2 6\njoin c a b\nshow c\nplot d 1 1 5/2 1 1 3\nminus e a d\nshow e\narea d\nminus a a b\nshow a\ncompare a b\ncompare e b\ncut l r c 0 0 6 6\nshow l\nplot x 0 0 2 2 2 0 0 2\ncommon f d b\ncompare d f\nat 2 2\nat 1/2 1/2\nturn d d 0 0\nhull h e\ncompare h a\nlist\n',
    "",
    "# none\nlist\nlist all\nat 0 0\nat 1\nshow\nshow a\narea A\nplot\nplot a\nplot a 1 2 3 4\nplot a 1 2 3 4 5\nplot a 1 2 3 4 5 6 7\nplot 1a 0 0 1 0 0 1\nplot a 0 0 1 0 0 1/0\nplot a 0 0 1 0 0 1/\nplot a 0 0 +1 0 0 1\nplot a 0 0 1.5 0 0 1\nplot a 0 0 10001 0 0 1\nplot a 0 0 1 0 0 - 1\nplot a 0 0 1 0 0 -10000\nplot a 0 0 1 0 0 --1\nplot b 0 0 20001/2 0 0 1\njoin b a c\njoin b c d\njoin c a\ncut a a a 1 1 1 1\ncut b c a 1 1 2/2 1\ncut b c x 1 1 1 1\ndrop b\ndrop a\ndrop a\nlist\nshow -\nfly a\n",
    "plot a 0 0 2 2 2 0 0 2\nplot a 0 0 0 0 1 1 2 0\nplot a 0 0 4 0 2 0 2 2\nplot a 0 0 4 0 4 4 2 0 0 4\nplot a 0 0 4 0 4 4 2 -1 0 4\nplot a 0 0 1 1 2 2\nplot a 0 0 4 0 4 4 0 4 0 0\nplot a 0 0 2 0 4 0 4 4 2 4 0 4 0 2\nshow a\nplot b 0 4 4 4 4 0 0 0\nshow b\ncompare a b\ncompare a a\nplot c 0 0 4 0 4 4 1 1 0 4 1 1\nplot d 1/2 1/3 -5/10 6/2 3/4 7/8\nshow d\narea d\narea a\nplot e 0 0 6 0 6 6 3 6 3 3 5 3 5 5 4 5 4 4 2 4 2 6 0 6\nshow e\narea e\n",
    "plot a 0 0 6 0 6 6 0 6\nplot b 1 1 2 1 2 2 1 2\nplot c 2 2 3 2 3 3 2 3\nplot d 0 3 2 4 2 5\nminus h a b\nminus h h c\nshow h\nminus k h d\nshow k\njoin bc b c\nshow bc\ncompare b c\ncompare bc k\ncompare d k\nminus r a bc\nshow r\ncompare r h\nminus z b a\nshow z\narea z\ncompare z a\ncompare a z\njoin z z b\ncompare z b\nhull q bc\nshow q\nplot far 9 9 10 9 9 10\nhull w bc\njoin w bc far\nshow w\nhull w w\nshow w\nlist\n",
    "plot a 0 0 4 0 4 1 1 1 1 3 4 3 4 4 0 4\nshow a\ncut l r a 2 -1 2 5\nshow l\nshow r\ncut u v a 1 1 4 1\nshow u\nshow v\ncut a b a 0 0 4 3\nshow a\nshow b\ncompare a b\ncut p q a 100 0 100 1\nshow p\nshow q\ncut q p p 0 100 1 100\nshow p\nshow q\ncut q p p 0 0 1 0\nshow p\nshow q\nmove e q 1 1\nhull e e\nturn e e 3 3\nflip e e 1/2\nshow e\ncut e f e 0 0 1 1\narea f\nlist\n",
    "plot a 0 0 3 0 0 3\nmove b a 1/2 -7/3\nshow b\nturn c a 0 0\nshow c\nturn c c 1/2 1/2\nshow c\nflip d a 0\nshow d\nflip d d 1/3\nshow d\nturn a a 1 1\nturn a a 1 1\nturn a a 1 1\nturn a a 1 1\nshow a\ncommon e a b\nshow e\narea e\njoin f a c\nshow f\nlist\nmove a a 10000 10000\nmove a a 10000 10000\nshow a\nat 1 1\nat 0 0\nat 0 1\nat -1/2 1/7\n",
    "plot a 0 0 4 0 4 4 0 4\nplot b 4 4 6 4 6 6 4 6\nplot c 4 1 6 1 6 3 4 3\nplot d 1 1 2 1 2 2 1 2\nplot e 0 0 2 0 2 2 0 2\nplot f 3 3 5 3 5 5 3 5\nplot g 7 7 8 7 8 8\nplot h 4 2 7 0 7 4\ncompare a b\ncompare a c\ncompare a d\ncompare d a\ncompare a e\ncompare e a\ncompare a f\ncompare a g\ncompare a h\ncompare c h\ncompare c x\ncompare x c\nminus r a d\ncompare r d\ncompare d r\ncompare r a\ncompare r e\nmove dd d 0 0\ncompare d dd\nat 1 1\nat 3/2 3/2\nat 4 4\nat 9 9\nat 4 2\nat 5 2\n",
    "plot a 0 0 6 0 6 6 0 6\nplot b 0 3 1 2 2 3 1 4\nminus c a b\nshow c\nplot d 0 0 1 1 0 2\nminus e a d\nshow e\nplot f 3 0 4 1 3 2 2 1\nminus g c f\nshow g\nplot i 3 2 4 3 3 4 2 3\nminus g g i\nshow g\nplot j 3 4 4 5 3 6 2 5\nminus g g j\nshow g\narea g\nplot k 0 0 3 0 3 6 0 6\ncommon l g k\nshow l\nminus m g k\nshow m\ncompare l m\njoin n l m\ncompare n g\nshow n\nflip o n 0\nshow o\nturn o n 0 0\nshow o\n",
    "plot s1 0 0 1 0 1 1 0 1\nplot s2 1 1 2 1 2 2 1 2\nplot s3 2 0 3 0 3 1 2 1\nplot s4 1 -1 2 -1 2 0 1 0\njoin ring s1 s2\njoin ring ring s3\njoin ring ring s4\nshow ring\narea ring\nplot mid 1 0 2 0 2 1 1 1\ncompare ring mid\njoin full ring mid\nshow full\nhull box ring\nminus rest box full\nshow rest\narea box\ncompare rest full\nat 3/2 1/2\nat 1 1\ndrop s1\nplot s1 0 0 1/3 0 0 1/7\nlist\nat 1/9 1/63\n",
]

HAND["editor"] = [
    'text\n"def area(w, h):"\n"  return (w * h)"\n""\n"print area(2, 30)"\nend\nkeys f( l ma dw j l &x yi( `a &x P\nstate\nkeys 4G c/"(2" "print size" $ hh d2h . .\nkeys 4G ciw"show" w ciw"size" e l d2l $ h d2b\nshow\nundo\nkeys 2G w Uaw w L$ dd P >k\nshow\nkeys g f( l ci("a) (b"\nkeys b di( 3G .\nundo\nundo\nundo\nredo\nstate\nmacro s 0i"- " j\nkeys g 3@s\nkeys g 9@s\nkeys 2G dd @s @t\nkeys g dd .\nreplace "- " "* "\nreplace "re\\t" ""\nshow 1 3\nshow 2 2\nundo\nkeys yy 3p kk\nstate\n',
    "",
    "# none\nshow\nstate\nundo\nredo\nundo 1\nredo x\nstate 1\nshow 1\nshow 1 1\nshow 0 1\nshow 1 2\nshow a 0\nshow 1 2 3\nshow 1 -\ntext a\n\"x\"\nend\ntext\n\"a\"\nb\n\"\nend\ntext\n\n# ignored\nend\nshow\ntext\n  \"  a \"b\\n \"  \n\"\"\n\"# c\"\n\"end\"\n  end\nshow\nstate\nend\nKeys\nkeysh\ntext\n\"never\"\n",
    "keys\nkeys q\nkeys 2\nkeys 0 5\nkeys 2 0\nkeys 1000h\nkeys 20$\nkeys 2^\nkeys d\nkeys dd2\nkeys 2dd\nkeys 2d2d\nkeys dU\nkeys Ud\nkeys di\nkeys dix\nkeys di)\nkeys d2iw\nkeys c w\nkeys cw \"a\nkeys cw \"a\\t\"\nkeys i\"a\\\nkeys i a\nkeys 3i\"a\"\nkeys &\nkeys &1\nkeys &a\nkeys &aw\nkeys &aU\nkeys &a3d\nkeys &a3\nkeys &A p\nkeys f\nkeys f \nkeys 2 f\nkeys /\"\"\nkeys ?\"a\nkeys m\nkeys mA\nkeys `\nkeys 2`a\nkeys 2m\nkeys 3@\nkeys @1\nkeys >\nkeys ><\nkeys >2\nkeys h h h ! \n   keys   h  %\nmacro\nmacro a\nmacro 1 h\nmacro a h2\nmacro ah\nmacro aa\nreplace\nreplace \"a\"\nreplace \"\" \"a\"\nreplace \"a\" b\nreplace \"a\" \"b\" c\nreplace \"a\"\"b\"\nreplace x\nkeys G1G2\n",
    "text\n\"one two  three\"\n\"\"\n\"  four_5, six.\"\n\"x\"\nend\nkeys l l ma\nkeys w mb w mc w md w me w mf\nstate\nkeys w\nkeys w w\nkeys 2b mg b mh 3b mi b mj 2h mk\nkeys e ml 2e mm e mn 2e mo\nstate\nkeys g 9l j j mp k mq 2j mr 3k ms\nstate\nkeys 5k\nkeys k\nkeys G j\nkeys G0 l l\nkeys 3G ^ ma $ mb 0 mc 1G md G me 4G mf 2G ^mg\nkeys 5G\nstate\nkeys 100l\nkeys g h\nkeys G 2w\nkeys G e e\nkeys G 5b b b\nkeys `z\nkeys `b mz `a m b\nstate\n",
    "text\n\"abcabcabc\"\n\"xaaax abc\"\nend\nkeys fa ma 2fa mb\nkeys 0 fc mc tc md 2tc me\nkeys 0 3fa\nkeys 0 2fa mf 0 ta mg 0 3ta mh\nkeys 0 4ta\nkeys f \nkeys n\nkeys g /\"abc\" mi n mj 1n mk\nstate\nkeys n\nkeys G$ ?\"aa\" ma n mb\nkeys n\nkeys n n n\nkeys g ?\"a\"\nkeys G /\"b\"\nkeys g 2/\"c\\nx\"\nkeys g /\"c\\nx\" mz d/\"aa\" dn dn\nkeys g 2l d?\"a\" n\nshow\nstate\nkeys g /\"zz\"\nkeys g n\nstate\nkeys /\" \\\\ \\\" \"\n",
    "text\n\"alpha beta gamma\"\n\"  delta epsilon\"\n\"zeta\"\n\"eta theta\"\nend\nkeys w ma w mb 0 dw\nstate\nkeys yy j p k k P\nstate\nshow\nkeys g dG\nstate\nkeys i\"x\" p\nundo\nundo\nundo\nredo\nredo\nredo\nundo\nshow\nkeys g 2G cc\"new\\nlines\" y0 $ 2p &q yy &q2P\nshow\nstate\nkeys U2j k L2L d$ . .\nkeys g >j . j <2< G < < >k\nshow\nkeys c3c\"\"\nkeys G d3d\nkeys G 2k d3d\nshow\nstate\nkeys g dG dd . yy p &z P\nkeys g dG dd . yy p\nstate\nshow\n",
    "text\n\"f(a, (b) c) [x {y} \"\n\"  z] 'q' \\\"r\\\" (\"\n\"say \"hi there\" and \"bye\" to \"\n\"word_1  next\"\nend\nkeys l l di(\nkeys l l yi( state\nkeys l l yi(\nstate\nkeys l ya(\nkeys g fb yi( &a ya( fc &b yi( &c ya(\nkeys g fy &d yi{ &e ya{ &f yi[ &g ya[\nstate\nkeys G yi(\nkeys G yaw &h yiw 6l &i yaw\nkeys G 7l yiw\nkeys g 3G fh yi\" &j ya\" $ h &k yi\"\nkeys 3G fh yi\" &j ya\"\nkeys 3G fb &l yi\"\nkeys 3G fa yi\"\nkeys 3G $ yi\"\nkeys 3G 4l yi\"\nkeys 3G 5l ci\"\" yi\" da\"\nstate\nkeys 2G yi[ ci[\"\\n\" ya[ da[\nshow\nstate\nkeys g da( di(\n",
    "text\n\"a b c d e f\"\n\"g h i j k l\"\n\"m n o p q r\"\nend\nmacro a dw i\"-\" w\nmacro b @a j\nmacro c @c\nmacro d @e\nmacro e h @d\nkeys @a 2@a\nshow\nkeys @b 2@b\nkeys 0 @b @b\nshow\nkeys @z\nkeys @c\nkeys l l @d\nkeys g l ma @e\nkeys g 2@b @x\nmacro b h\nkeys G$ 3@b mb\nstate\nmacro l i\"x\" h\nkeys 999@l 999@l 502@l\nkeys 999@l 999@l 500@l\nshow\nundo\nkeys g i\"x\" 999. 999. 999. 999. 999. 4.\nkeys g i\"x\" 999. 999. 999. 999. 999. 5.\nstate\nkeys g yy 999p 999p 999p\nmacro z 999@y\nmacro y 999@x\nmacro x 999@w\nmacro w l\nkeys @z\nkeys .\nshow 1 1\nundo\nundo\nundo\nundo\nredo\n",
    "keys .\nkeys n\nkeys p\nkeys &c P\nkeys i\"aXbXc\\nXX d\\\\ \\\"X\" ma 0 mb k mc $ md 0 l me 2l mf\nshow\nstate\nreplace \"X\" \"12\"\nstate\nreplace \"X\" \"\"\nreplace \"12\" \"\"\nstate\nreplace \"\\n\" \" \"\nstate\nundo\nredo\nredo\nundo\nundo\nundo\nundo\nundo\nredo\nstate\nredo\nkeys 0 l\nredo\nkeys x\nkeys i\"new\"\nredo\nshow\nreplace \"a\" \"a\"\nundo\nundo\nshow\nkeys yy\nundo\nreplace \"a\" \"aa\"\nreplace \"aa\" \"a\"\nreplace \"\\\\\" \"\\\"\"\nshow\n",
    "text\n\"a\"\n\"  b b\"\n\"\"\n\" c\"\n\"d\"\nend\nkeys ma l mb j mc $ md 2j me 0 mf G mg\nstate\nkeys g >G\nstate\nkeys g <G\nshow\nstate\nkeys g <G .\nshow\nstate\nkeys g vv\nkeys g l y`d >`d\nshow\nkeys g d`f\nstate\nkeys G dd\nstate\nkeys . . . . .\nstate\nundo\nkeys .\nredo\nundo\nundo\nundo\nshow\nkeys g 2l >l\nkeys g l l l l >l\nshow\nkeys G yG g P 2P\nshow\nstate\n",
]

HAND["hotel"] = [
    'room 12 2 100 sea\nroom 7 2 80\nroom 3 4 150 sea balcony\nrule summer percent 150 if nights 10 20\nrule long minus 15 if stay 5 and from 4\nrule gift price 20 final if every 7 0 and with sea\nrule group plus 9 if guests 3\nbook ann 2 8 6 sea\nbill ann\nbook bob 1 9 2\nbook cat 2 9 3 sea\nbook dan 2 12 4\nbook eve 3 10 2\nbook fay 1 9 2 sea\nwaiting\nbook gil 2 1 3\nbook gil 5 5 2\nbook ivy 2 1 2 sea\nbook kim 1 2 2 sea\ncancel ivy\nbook lou 4 3 2\nplan 1 20\nclose 12 13 1\nplan 1 20\ncancel cat\nday 10\nleave bob\nchange dan 13 5\nbill eve\nopen 12\nrule cheap percent 50 if night 4\nplan 1 20\nreport 1 20\nday 400\nfree 5 2\n',
    "",
    "# none\nwaiting\nplan 1 5\nreport 1 10\nfree 1 1\nfree 0 1\nfree 400 2\nfree 400 1\nplan 5 4\nplan 1 101\nplan 1 100\nreport 5 4\nwaiting x\nplan 1\nroom\nroom 1 2\nroom 0 2 3\nroom 1 0 3\nroom 10000 1 1\nroom 1 1 100001\nroom 1 1 1 Sea\nroom 1 1 1 sea sea\nroom 1 1 1 sea\nroom 001 1 1\nroom a b c\nbook\nbook a 1 1\nbook a 0 1 1\nbook a 1 1 1 7\nbook a 1 401 1\nbook a 1 400 2\nbook a 1 1 1 tv tv\nbook a 1 1 1 tv\nbook a 2 1 1\nbook A 2 1 1\nday 0\nday 1\nday 1\nbook a 1 1 1\nbook a 1 2 400\nbook a 1 2 399\nplan 001 5\nstay a\ndrop x\nopen 2\nopen 1\nclose 2 1 1\nclose 1 1 1\nleave a\nleave b\nbill b\npin b\ncancel b\nchange b 1 1\nreport 1 400\nbill a\n",
    "rule\nrule 1\nrule a\nrule a plus\nrule a plus 0\nrule a plus 100001\nrule a times 3\nrule a plus x\nrule a plus 5 if\nrule a plus 5 when stay 3\nrule a plus 5 final final\nrule a plus 5 if stay\nrule a plus 5 if stay 0\nrule a plus 5 if stay 401\nrule a plus 5 if nights 3\nrule a plus 5 if nights 4 3\nrule a plus 5 if every 1 0\nrule a plus 5 if every 7 7\nrule a plus 5 if every 7 6 and\nrule a plus 5 if every 7 6 or stay 3\nrule a plus 5 if every 7 6 and stay 3 4\nrule a plus 5 if from 0\nrule a plus 5 if beds 10\nrule a plus 5 if guests 0\nrule a plus 5 if with\nrule a plus 5 if with 3\nrule a plus 5 if with and and with if\nrule a plus 6\nrule a plus\ndrop a\ndrop a\ndrop A\nrule a plus 6 final\nroom 1 2 100\nroom 2 2 100 if and\nrule b plus 6 final if with if and with and\nbook x 2 1 2 and\nbill x\ndrop a\nbill x\nbook y 1 1 1\nbill y\n",
    "room 5 3 101 sea\nroom 6 1 40\nrule week minus 30 if stay 7\nrule sun plus 11 if every 7 0\nrule high percent 133 if nights 20 30\nrule fix price 77 final if every 7 6 and with sea\nrule crowd plus 5 if guests 3\nrule late minus 100000 if from 9\nrule tail plus 2 if beds 1\nbook a 3 1 10\nbill a\nbook b 3 17 7\nbill b\nbook c 1 1 1\nbill c\nbook d 1 26 14\nbill d\nreport 1 40\nday 30\ndrop late\nbill d\nreport 1 40\nreport 40 60\nrule late percent 1\nleave d\nbill d\nreport 1 40\nleave d\n",
    "room 1 1 10\nroom 2 2 20\nroom 3 2 20 tv\nroom 4 4 40 tv bath\nroom 9 2 20\nbook a 1 5 3\nbook b 1 5 3\nbook c 1 8 2\nbook d 1 2 2\nplan 1 12\nbook e 1 5 3\nbook f 1 5 3\nbook g 1 5 3\nbook h 1 7 1\nwaiting\nbook i 2 20 2 bath tv\nbook j 4 21 2\nbook k 2 10 2\nplan 1 25\nbook l 2 13 3\nbook m 2 16 4\nbook n 2 12 1\nbook o 2 10 1\nplan 1 25\nfree 10 1\nfree 5 3\nfree 24 300\n",
    "room 1 2 50\nroom 2 2 60 tv\nroom 3 4 90 tv\nbook a 2 5 5\nbook b 2 5 5\nbook c 1 5 5\nplan 1 12\ncancel a\nbook d 2 6 2 tv\nplan 1 12\npin b\nbook e 2 7 1 tv\nbook f 4 6 2\ncancel c\nplan 1 12\nwaiting\nchange d 20 3\nplan 1 25\npin e\npin z\nbook g 3 5 3\nchange e 8 3\nwaiting\nchange b 1 30\nchange b 1 3\nchange b 2 3\nbill b\nday 3\nchange b 5 2\nchange d 3 2\nchange d 4 2\nchange d 398 4\nchange d 398 3\ncancel b\npin b\nleave d\nleave b\nplan 1 25\ncancel f\ncancel e\nreport 1 400\n",
    "room 1 2 50\nroom 2 2 60 tv\nroom 3 4 90 tv\nclose 1 10 5\nclose 1 14 1\nclose 1 5 6\nclose 1 15 1\nbook a 2 9 2\nbook b 2 16 2\nbook c 2 10 1\nbook d 1 10 1\nbook e 1 10 1 tv\npin b\nplan 1 20\nclose 1 16 4\nclose 2 1 30\nplan 1 20\nwaiting\nopen 1\nplan 1 20\nopen 1\nopen 7\nwaiting\nday 9\nclose 1 9 1\nclose 1 10 1\nclose 2 30 4\nclose 3 10 1\nclose 3 11 9\nplan 1 40\nopen 2\nday 12\nopen 3\nplan 1 20\nreport 1 20\nwaiting\nday 31\nopen 2\nclose 2 32 1\nday 32\nopen 2\n",
    "room 10 1 30\nbook a 1 3 2\nbook b 1 3 2\nbook c 1 4 1\nbook d 1 5 1\nbook a 1 8 1\nbook b 1 8 1\nwaiting\nroom 5 2 35\nwaiting\nroom 7 9 99 x y z\nplan 1 9\nday 3\nleave a\nwaiting\nbook a 1 4 1\nbook q 1 4 2\nbook r 1 5 1\nbook s 1 4 1\nplan 1 9\nday 4\nleave b\nleave q\nplan 1 9\nbook b 1 5 1\nday 5\nday 9\nreport 3 6\nplan 1 9\nbook b 1 10 391\nday 400\nday 401\nday 400\nleave b\nbill b\nplan 390 400\n",
    "room 1 2 10\nroom 2 2 10\nroom 3 3 10\nbook a 2 1 3\nbook b 2 4 3\nbook c 2 1 6\nbook d 2 2 2\nbook e 3 2 4\nplan 1 8\nbook f 1 7 1\nbook g 1 7 1\nbook h 1 7 1\nbook i 3 7 1\nbook j 1 7 1\nday 1\nbook k 3 3 1\nplan 1 8\nroom 4 3 5\nplan 1 8\nbook l 3 3 2\nbook m 3 7 1\nwaiting\nday 8\nreport 1 8\n",
    "room 1 1 99\nroom 2 1 99\nroom 3 1 99 a\nroom 4 1 99 b\nroom 5 2 99\nbook a 1 10 5\nbook b 1 5 5\nbook c 1 15 5\nbook d 1 3 1\nbook e 1 20 380\nbook f 1 3 3\nbook g 1 11 2\nplan 1 40\nclose 2 1 2\nbook h 1 3 2\nbook i 1 3 2 b\nclose 1 1 25\nplan 1 40\nday 2\nbook j 1 3 4\nbook k 1 398 3\nplan 1 40\nplan 361 400\nbook ab 2 30 1\nbook ac 2 30 1\nopen 1\nbook ac 1 5 1\nbook ad 1 30 1\nplan 1 40\nreport 1 400\nwaiting\n",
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


# ----------------------------------------------------------------- twist
_TURNS = "URFDLB"
_MOVES = "URFDLBURFDLBurfdlbMESxyz"


def _move(rng, letters=_MOVES):
    return rng.choice(letters) + rng.choice(["", "", "'", "2", "2'", "3"][: 6 if letters is _MOVES else 4])


def _sequence(rng, depth, names):
    parts = []
    for _ in range(rng.randint(1, 5)):
        roll = rng.random()
        if depth == 0 or roll < 0.65:
            parts.append(_move(rng))
        elif roll < 0.75 and names:
            parts.append("$" + rng.choice(names) + rng.choice(["", "'", "2"]))
        else:
            left, right = _sequence(rng, depth - 1, names), _sequence(rng, depth - 1, names)
            form = rng.choice(["(%s)", "[%s, %s]", "[%s: %s]"])
            parts.append(form % ((left, right) if form.count("%s") == 2 else left)
                         + rng.choice(["", "'", "3", "2'"]))
    return " ".join(parts)


def _painted(rng):
    """The stickers of a new cube with a few of them exchanged."""
    text = list("U" * 9 + "LLLFFFRRRBBB" * 3 + "D" * 9)
    pairs = {(7, 13): 1, (1, 19): 1, (25, 26): 1, (34, 48): 1, (22, 25): 0}
    for a, b in rng.sample(sorted(pairs), rng.randint(0, 3)):
        text[a], text[b] = text[b], text[a]
    if rng.random() < 0.3:
        a, b, c = 8, 14, 15
        text[a], text[b], text[c] = text[b], text[c], text[a]
    return "".join(text)


def _make_twist(rng):
    lines, names = [], []
    for _ in range(rng.randint(35, 60)):
        roll = rng.random()
        if roll < 0.12:
            name = rng.choice(["a", "b", "sexy", "pll"])
            line = "name $%s = %s" % (name, _sequence(rng, 2, names))
            names.append(name)
        elif roll < 0.3:
            line = "turn " + _sequence(rng, 1, names)
        elif roll < 0.45:
            line = "simplify " + _sequence(rng, 3, names)
        elif roll < 0.55:
            line = "order " + _sequence(rng, 2, names)
        elif roll < 0.68:
            line = "cycles " + _sequence(rng, 2, names)
        elif roll < 0.78:
            count = rng.randint(1, 5)
            lines += ["new", "turn " + " ".join(_move(rng, _TURNS) for _ in range(count))]
            line = "solve %d" % max(1, count - (rng.random() < 0.2))
        elif roll < 0.85:
            line = "paint " + _painted(rng)
        else:
            line = rng.choice(["undo", "show", "status", "undo", "status"])
        lines.append(_corrupt(line, rng) if rng.random() < 0.06 else line)
    return _join(lines + ["show", "status"])


def _big_twist(rng):
    lines = ["name $a = R U R' U'", "name $b = [$a3, F2 D'] ($a L)5"]
    for _ in range(170):
        lines += ["turn " + _sequence(rng, 2, ["a", "b"]), "status",
                  "simplify (%s)9" % _sequence(rng, 3, ["a", "b"]),
                  "order " + _sequence(rng, 1, ["a", "b"]),
                  "cycles " + _sequence(rng, 2, ["a", "b"])]
    for _ in range(110):
        lines += ["new", "turn " + rng.choice(["", "x y ", "z' "]) + " ".join(_move(rng, _TURNS) for _ in range(6)),
                  "solve 6", "turn M U E R", "solve 5"]
    return _join(lines + ["show"])


# ----------------------------------------------------------------- land
def _box(rng, size, low=0):
    x, y = rng.randint(low, size - 1), rng.randint(low, size - 1)
    a, b = rng.randint(x + 1, size), rng.randint(y + 1, size)
    return [(x, y), (a, y), (a, b), (x, b)]


def _towers(rng, count, width, height):
    """A comb-shaped border that never meets itself: a skyline above a straight base."""
    points = [(count * width, 0), (0, 0)]
    for i in range(count + 1):
        points.append((i * width + (rng.randint(0, width - 1) if 0 < i < count else 0), rng.randint(1, height)))
    return points


def _corners(points):
    return " ".join("%s %s" % p for p in points)


def _make_land(rng):
    names = ["a", "b", "c", "d", "e2", "far"]
    lines = []
    for name in names[:4]:
        lines.append("plot %s %s" % (name, _corners(_box(rng, 9) if rng.random() < 0.5 else _towers(rng, 4, 2, 7))))
    for _ in range(rng.randint(35, 55)):
        roll = rng.random()
        new, a, b = (rng.choice(names) for _ in range(3))
        if roll < 0.14:
            shape = [(rng.randint(0, 8), rng.randint(0, 8)) for _ in range(rng.randint(3, 4))]
            line = "plot %s %s" % (new, _corners(shape if rng.random() < 0.6 else _box(rng, 9)))
        elif roll < 0.4:
            line = "%s %s %s %s" % (rng.choice(["join", "common", "minus"]), new, a, b)
        elif roll < 0.48:
            line = "cut %s %s %s %d %d %d %d" % (new, b, a, *[rng.randint(0, 8) for _ in range(4)])
        elif roll < 0.56:
            line = rng.choice(["hull %s %s", "move %s %s 1/2 -1", "turn %s %s 4 4", "flip %s %s 4"]) % (new, a)
        elif roll < 0.74:
            line = "show " + a
        elif roll < 0.8:
            line = "area " + a
        elif roll < 0.92:
            line = "compare %s %s" % (a, b)
        elif roll < 0.97:
            line = "at %d %d" % (rng.randint(0, 8), rng.randint(0, 8))
        else:
            line = rng.choice(["list", "drop " + a])
        lines.append(_corrupt(line, rng) if rng.random() < 0.05 else line)
    return _join(lines + ["list"] + ["show " + n for n in names])


def _big_land(rng):
    lines = []
    for round_number in range(4):
        lines.append("plot a " + _corners(_towers(rng, 40, 7, 200)))
        lines.append("plot b " + _corners([(y + 50, x - 20) for x, y in _towers(rng, 36, 6, 200)]))
        lines += ["join c a b", "common d a b", "minus e a b", "area c", "show d", "compare e b", "compare d a",
                  "minus f c d", "area f", "cut l r c 0 0 300 199", "area l", "area r", "hull h c", "compare c h",
                  "at 100 50", "list"]
    return _join(lines)


# ----------------------------------------------------------------- editor
_PHRASES = ["let total = add(first, (second), 3)", "  if (x < 10) { return [x, [y]] }", "", "say \"hello there\" to \"all\"",
            "one two  three", "    deep_name = 42 + deep", "x", "end, really (yes)", "a_b a b", "list[3] = {1: [2]}"]


def _motion(rng):
    kind = rng.choice("hljkwbeGn0$^gft/?`")
    if kind in "0$^g":
        return kind
    if kind == "`":
        return "`" + rng.choice("ab")
    count = rng.choice(["", "", "", "2", "3"])
    if kind == "h" or kind == "l":
        count = rng.choice(["", "4", "7"])
    if kind in "ft":
        kind += rng.choice("etaoxr,)")
    elif kind in "/?":
        kind += rng.choice(['"e"', '"re"', '"x"', '" "', '"\\n"', '"a"'])
    return count + kind


def _target(rng, operator):
    roll = rng.random()
    if roll < 0.55:
        return _motion(rng)
    if roll < 0.7:
        return rng.choice(["", "", "2", "3"]) + operator
    return rng.choice("ia") + rng.choice('wwww([{"')


def _key(rng):
    roll = rng.random()
    if roll < 0.42:
        return _motion(rng)
    if roll < 0.72:
        operator = rng.choice("dddycUL><")
        register = rng.choice(["", "", "", "&x", "&y"]) if operator in "dyc" else ""
        text = rng.choice(['"new"', '""', '"(a b)"', '"1\\n2"']) if operator == "c" else ""
        return register + operator + _target(rng, operator) + text
    if roll < 0.8:
        return rng.choice(["", "&x", "&y"]) + rng.choice(["", "", "2"]) + rng.choice("pP")
    if roll < 0.87:
        return "i" + rng.choice(['"abc"', '" "', '"q\\nr"', '"\\"in\\""', '"(o)"'])
    if roll < 0.92:
        return "m" + rng.choice("ab")
    return rng.choice([".", "2.", "@s", "2@s", "@t"])


def _text_block(rng, count):
    return ["text"] + ['"%s"' % rng.choice(_PHRASES) for _ in range(count)] + ["end"]


def _make_editor(rng):
    lines = _text_block(rng, 14) + ["keys 5G 3l ma 9G mb yy &x yk &y yw 6G", "macro s w i\"+\"", "macro t 0 @s j"]
    for _ in range(rng.randint(45, 70)):
        roll = rng.random()
        if roll < 0.66:
            size = rng.choice([1, 1, 2, 2, 3, 4])
            line = "keys " + " ".join(_key(rng) for _ in range(size))
        elif roll < 0.7:
            line = "macro %s %s" % (rng.choice("st"), " ".join(_key(rng) for _ in range(2)))
        elif roll < 0.75:
            line = "replace " + rng.choice(['"e" "E"', '"re" ""', '" " "  "', '"x" "(x)"', '"\\n" ";\\n"'])
        elif roll < 0.85:
            line = "undo"
        elif roll < 0.9:
            line = "redo"
        elif roll < 0.96:
            line = "state"
        else:
            line = "show"
        lines.append(_corrupt(line, rng) if rng.random() < 0.05 else line)
    return _join(lines + ["show", "state"])


def _big_editor(rng):
    lines = _text_block(rng, 1500) + ["macro s w i\"+\"", "macro t 0 e @s j", "macro r 0 l t(di(P j"]
    for step in range(1100):
        row = rng.randint(1, 1100)
        lines.append("keys %dG %s %s" % (row, rng.choice(["ma", "mb", "0", "$"]), _key(rng)))
        lines.append("keys %dG %dw d%de P %s" % (row, rng.randint(1, 30), rng.randint(1, 9), rng.choice(["", ".", "`a"])))
        if step % 14 == 0:
            lines += ["keys g 90@t", "undo", "keys %dG yy >20j y30j 2P" % row, "undo", "redo", "undo"]
        if step % 60 == 0:
            lines += ["replace \"e\" \"ee\"", "state", "replace \"ee\" \"e\"", "show %d %d" % (row, row + 5)]
    return _join(lines + ["state", "show"])


# ----------------------------------------------------------------- hotel
_FEATURES = ["sea", "tv", "bath", "quiet"]
_GUESTS = ["ann", "bob", "cat", "dan", "eve", "fay", "gil", "hal", "ivy", "jim", "kim", "lou", "max", "nan", "oda",
           "pia", "qui", "ron", "sue", "tom", "una", "vic", "wes", "xia", "yan", "zoe"]


def _features(rng, most):
    return "".join(" " + f for f in rng.sample(_FEATURES, rng.randint(0, most)))


def _condition(rng):
    kind = rng.choice(["nights", "every", "stay", "from", "guests", "beds", "with"])
    if kind == "nights":
        start = rng.randint(1, 40)
        return "nights %d %d" % (start, start + rng.randint(0, 25))
    if kind == "every":
        size = rng.randint(2, 7)
        return "every %d %d" % (size, rng.randrange(size))
    if kind == "with":
        return "with " + rng.choice(_FEATURES)
    return "%s %d" % (kind, rng.randint(1, 4))


def _rule(rng, name):
    effect = rng.choice(["plus %d" % rng.randint(1, 40), "minus %d" % rng.randint(1, 40),
                         "percent %d" % rng.randint(50, 180), "price %d" % rng.randint(30, 200)])
    conditions = " and ".join(_condition(rng) for _ in range(rng.randint(0, 3)))
    return "rule %s %s%s%s" % (name, effect, rng.choice(["", "", "", " final"]), " if " + conditions if conditions else "")


def _make_hotel(rng):
    lines = ["room %d %d %d%s" % (n, rng.choice([1, 2, 2, 2, 4]), rng.randint(40, 200), _features(rng, 2))
             for n in rng.sample(range(1, 30), 5)]
    lines += [_rule(rng, name) for name in ("low", "high", "week", "club")]
    today, names = 0, []
    for _ in range(rng.randint(55, 80)):
        roll = rng.random()
        guest = rng.choice(names) if names else "ann"
        first, count = today + rng.randint(1, 16), rng.randint(1, 8)
        if roll < 0.45:
            guest = rng.choice(_GUESTS)
            names.append(guest)
            line = "book %s %d %d %d%s" % (guest, rng.choice([1, 1, 2, 2, 3]), first, count,
                                           _features(rng, 1) if rng.random() < 0.4 else "")
        elif roll < 0.52:
            line = "change %s %d %d" % (guest, first, count)
        elif roll < 0.6:
            line = "cancel " + guest
        elif roll < 0.66:
            line = rng.choice(["pin ", "leave "]) + guest
        elif roll < 0.72:
            line = "close %s %d %d" % (rng.choice(lines[:5]).split()[1], first, count)
        elif roll < 0.76:
            line = "open " + rng.choice(lines[:5]).split()[1]
        elif roll < 0.84:
            today += rng.randint(1, 4)
            line = "day %d" % today
        elif roll < 0.9:
            line = "bill " + guest
        elif roll < 0.95:
            line = rng.choice(["plan %d %d" % (max(1, today - 5), today + 25), "waiting", "free %d %d" % (first, count)])
        else:
            line = rng.choice(["report %d %d" % (max(1, today - 9), today + 9), "drop week", _rule(rng, "week"),
                               "room %d 2 %d" % (rng.randint(30, 40), rng.randint(40, 90))])
        lines.append(_corrupt(line, rng) if rng.random() < 0.05 else line)
    return _join(lines + ["waiting", "plan 1 %d" % (today + 25), "report 1 %d" % (today + 25), "day %d" % (today + 30)])


def _letters(number):
    return "".join(chr(97 + number // 26 ** k % 26) for k in (2, 1, 0))


def _big_hotel(rng):
    lines = ["room %d %d %d%s" % (n, rng.choice([1, 2, 2, 3, 4]), rng.randint(40, 200), _features(rng, 3))
             for n in range(1, 101)]
    lines += [_rule(rng, "r" + c) for c in "abcdefgh"]
    today = 0
    for number in range(4200):
        lines.append("book %s %d %d %d%s" % (_letters(number), rng.randint(1, 4), min(385, today + rng.randint(1, 50)),
                                             rng.randint(1, 14), _features(rng, 1)))
        guest = _letters(rng.randint(max(0, number - 400), number))
        roll = rng.random()
        if roll < 0.1:
            lines.append("cancel " + guest)
        elif roll < 0.16:
            lines.append("change %s %d %d" % (guest, min(380, today + rng.randint(1, 50)), rng.randint(1, 9)))
        elif roll < 0.2:
            lines.append("bill " + guest)
        if number % 12 == 0:
            today += 1
            lines += ["day %d" % today, "close %d %d 3" % (rng.randint(1, 100), today + 5)]
        if number % 600 == 0:
            lines += ["report %d %d" % (today, today + 30), "plan %d %d" % (today, today + 60)]
    return _join(lines + ["report 1 400"])


# ----------------------------------------------------------------- all
def make(name, rng):
    """A random, mostly valid input of medium size."""
    return {"twist": _make_twist, "land": _make_land, "editor": _make_editor, "hotel": _make_hotel}[name](rng)


def big(name, rng):
    """A heavy input."""
    return {"twist": _big_twist, "land": _big_land, "editor": _big_editor, "hotel": _big_hotel}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in ("twist", "land", "editor", "hotel"):
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
