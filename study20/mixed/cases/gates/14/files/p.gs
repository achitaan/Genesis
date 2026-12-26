watch cycles
watch regs.r0 regs.r1
watch regs.r2 regs.r3
set code=4 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=399 run=1
expect result=17 flags=1 regs.x=0 unit.b=17
step
set code=752 run=1
expect result=238 flags=0 regs.x=17 unit.b=10
step
set code=810 run=1
expect result=34 flags=0 regs.x=17 unit.b=17
step
set code=703 run=1
expect result=238 flags=0 regs.x=16 unit.b=17
step
set code=958 run=1
expect result=8 flags=1 regs.x=17 unit.b=238
step
set code=765 run=1
expect result=17 flags=0 regs.x=238 unit.b=238
step
set code=349 run=0
expect result=0 flags=3 regs.x=17 unit.b=238
step
set code=847 run=0
expect result=34 flags=0 regs.x=17 unit.b=17
step
set code=648 run=1
expect result=255 flags=1 regs.x=0 unit.b=17
step
set code=178 run=0
expect result=0 flags=2 regs.x=17 unit.b=17
step
set code=20 run=1
expect result=17 flags=1 regs.x=0 unit.b=17
step
set code=129 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=280 run=1
expect result=0 flags=3 regs.x=0 unit.b=238
step
set code=214 run=1
expect result=0 flags=2 regs.x=17 unit.b=17
step
set code=91 run=0
expect result=255 flags=1 regs.x=17 unit.b=238
step
set code=155 run=1
expect result=18 flags=1 regs.x=0 unit.b=238
step
set code=726 run=1
expect result=238 flags=0 regs.x=17 unit.b=17
step
set code=522 run=1
expect result=18 flags=1 regs.x=0 unit.b=18
step
set code=46 run=1
expect result=36 flags=0 regs.x=18 unit.b=18
step
set code=732 run=1
expect result=238 flags=1 regs.x=17 unit.b=238
step
set code=160 run=1
expect result=18 flags=0 regs.x=18 unit.b=0
step
set code=1014 run=1
expect result=119 flags=0 regs.x=238 unit.b=17
step
set code=865 run=0
expect result=220 flags=0 regs.x=238 unit.b=0
step
set code=961 run=1
expect result=8 flags=0 regs.x=17 unit.b=0
step
set code=97 run=1
expect result=246 flags=0 regs.x=238 unit.b=8
step
set code=927 run=1
expect result=123 flags=0 regs.x=246 unit.b=238
step
set code=532 run=1
expect result=231 flags=0 regs.x=246 unit.b=17
step
set code=763 run=1
expect result=132 flags=0 regs.x=123 unit.b=123
step
set code=218 run=1
expect result=150 flags=1 regs.x=17 unit.b=123
step
set code=982 run=1
expect result=8 flags=0 regs.x=17 unit.b=17
step
set code=1021 run=1
expect result=61 flags=0 regs.x=123 unit.b=123
step
set code=769 run=1
expect result=236 flags=0 regs.x=246 unit.b=246
step
set code=131 run=1
expect result=0 flags=2 regs.x=236 unit.b=236
step
set code=748 run=1
expect result=132 flags=0 regs.x=122 unit.b=0
step
set code=787 run=1
expect result=216 flags=0 regs.x=236 unit.b=61
step
set code=499 run=1
expect result=127 flags=0 regs.x=123 unit.b=61
step
set code=359 run=1
expect result=104 flags=1 regs.x=123 unit.b=236
step
set code=976 run=1
expect result=30 flags=0 regs.x=61 unit.b=61
step
set code=791 run=1
expect result=216 flags=0 regs.x=236 unit.b=61
step
set code=489 run=1
expect result=255 flags=0 regs.x=216 unit.b=127
step
set code=489 run=1
expect result=255 flags=0 regs.x=216 unit.b=127
step
set code=401 run=1
expect result=255 flags=0 regs.x=255 unit.b=61
step
set code=989 run=1
expect result=30 flags=1 regs.x=61 unit.b=216
step
set code=370 run=1
expect result=24 flags=0 regs.x=216 unit.b=30
step
set code=549 run=0
expect result=128 flags=1 regs.x=127 unit.b=255
step
set code=877 run=1
expect result=176 flags=0 regs.x=216 unit.b=127
step
set code=533 run=1
expect result=79 flags=0 regs.x=255 unit.b=176
step
set code=782 run=1
expect result=254 flags=0 regs.x=255 unit.b=127
step
set code=492 run=0
expect result=255 flags=0 regs.x=216 unit.b=127
step
set code=845 run=1
expect result=158 flags=1 regs.x=79 unit.b=127
step
set code=987 run=0
expect result=79 flags=1 regs.x=158 unit.b=216
step
set code=270 run=1
expect result=127 flags=0 regs.x=255 unit.b=127
step
set code=301 run=1
expect result=127 flags=0 regs.x=127 unit.b=127
step
set code=753 run=1
expect result=39 flags=0 regs.x=216 unit.b=127
step
set code=760 run=1
expect result=39 flags=0 regs.x=217 unit.b=216
step
set code=204 run=0
expect result=0 flags=2 regs.x=127 unit.b=127
step
set code=787 run=1
expect result=78 flags=1 regs.x=39 unit.b=127
step
set code=718 run=0
expect result=128 flags=0 regs.x=127 unit.b=78
step
set code=372 run=1
expect result=88 flags=0 regs.x=216 unit.b=127
step
set code=80 run=1
expect result=254 flags=0 regs.x=127 unit.b=127
step
set code=561 run=1
expect result=49 flags=1 regs.x=79 unit.b=127
step
set code=415 run=1
expect result=249 flags=1 regs.x=49 unit.b=216
step
set code=254 run=1
expect result=0 flags=2 regs.x=249 unit.b=249
step
set code=232 run=1
expect result=171 flags=0 regs.x=249 unit.b=78
step
set code=68 run=1
expect result=176 flags=0 regs.x=127 unit.b=49
step
set code=217 run=1
expect result=134 flags=1 regs.x=127 unit.b=249
step
set code=258 run=1
expect result=134 flags=0 regs.x=134 unit.b=134
step
set code=438 run=1
expect result=127 flags=1 regs.x=78 unit.b=127
step
set code=399 run=1
expect result=206 flags=0 regs.x=134 unit.b=78
step
set code=266 run=1
expect result=6 flags=0 regs.x=134 unit.b=78
step
set code=829 run=1
expect result=156 flags=1 regs.x=78 unit.b=206
step
set code=627 run=1
expect result=82 flags=0 regs.x=206 unit.b=156
step
set code=43 run=1
expect result=164 flags=0 regs.x=82 unit.b=82
step
set code=610 run=1
expect result=72 flags=0 regs.x=206 unit.b=134
step
set code=169 run=1
expect result=0 flags=2 regs.x=164 unit.b=164
step
set code=711 run=1
expect result=99 flags=0 regs.x=156 unit.b=0
step
set code=195 run=1
expect result=156 flags=0 regs.x=156 unit.b=0
step
set code=491 run=1
expect result=255 flags=1 regs.x=99 unit.b=156
step
set code=574 run=1
expect result=156 flags=0 regs.x=255 unit.b=99
step
set code=182 run=1
expect result=99 flags=0 regs.x=255 unit.b=156
step
set code=332 run=1
expect result=156 flags=1 regs.x=156 unit.b=255
step
set code=661 run=1
expect result=255 flags=1 regs.x=0 unit.b=156
step
set code=74 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=967 run=1
expect result=127 flags=0 regs.x=255 unit.b=0
step
set code=557 run=1
expect result=0 flags=2 regs.x=255 unit.b=255
step
set code=75 run=1
expect result=255 flags=1 regs.x=0 unit.b=255
step
set code=892 run=1
expect result=254 flags=0 regs.x=127 unit.b=127
step
set code=135 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=742 run=1
expect result=255 flags=0 regs.x=0 unit.b=0
step
set code=306 run=1
expect result=0 flags=2 regs.x=255 unit.b=0
step
set code=142 run=1
expect result=1 flags=1 regs.x=0 unit.b=255
step
set code=81 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=626 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=647 run=1
expect result=255 flags=0 regs.x=0 unit.b=0
step
set code=19 run=1
expect result=0 flags=2 regs.x=1 unit.b=0
step
set code=484 run=0
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=390 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=122 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=382 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=274 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=1019 run=1
expect result=127 flags=0 regs.x=255 unit.b=255
step
set code=103 run=0
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=979 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=943 run=0
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=487 run=1
expect result=255 flags=0 regs.x=254 unit.b=0
step
set code=884 run=1
expect result=254 flags=0 regs.x=255 unit.b=0
step
set code=891 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=593 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=85 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=251 run=1
expect result=0 flags=2 regs.x=255 unit.b=255
step
set code=616 run=1
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=107 run=1
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=1008 run=1
expect result=127 flags=0 regs.x=255 unit.b=0
step
set code=299 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=287 run=1
expect result=0 flags=3 regs.x=0 unit.b=255
step
set code=354 run=0
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=941 run=1
expect result=127 flags=0 regs.x=255 unit.b=255
step
set code=197 run=1
expect result=127 flags=0 regs.x=127 unit.b=0
step
set code=356 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=578 run=1
expect result=127 flags=0 regs.x=127 unit.b=0
step
set code=933 run=1
expect result=127 flags=0 regs.x=255 unit.b=0
step
set code=706 run=1
expect result=128 flags=0 regs.x=127 unit.b=0
step
set code=528 run=1
expect result=127 flags=1 regs.x=0 unit.b=127
step
set code=449 run=1
expect result=127 flags=0 regs.x=127 unit.b=0
step
set code=63 run=1
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=256 run=1
expect result=127 flags=0 regs.x=127 unit.b=127
step
set code=546 run=1
expect result=128 flags=0 regs.x=255 unit.b=127
step
set code=825 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=259 run=1
expect result=254 flags=0 regs.x=254 unit.b=254
step
set code=514 run=1
expect result=0 flags=2 regs.x=254 unit.b=254
step
set code=683 run=1
expect result=1 flags=0 regs.x=254 unit.b=254
step
set code=70 run=1
expect result=125 flags=1 regs.x=127 unit.b=254
step
set code=474 run=1
expect result=255 flags=1 regs.x=127 unit.b=255
step
set code=361 run=1
expect result=1 flags=0 regs.x=255 unit.b=1
step
set code=3 run=1
expect result=2 flags=0 regs.x=1 unit.b=1
step
set code=685 run=1
expect result=253 flags=0 regs.x=3 unit.b=2
step
set code=607 run=1
expect result=2 flags=1 regs.x=253 unit.b=255
step
set code=829 run=1
expect result=4 flags=0 regs.x=2 unit.b=2
step
set code=151 run=1
expect result=253 flags=1 regs.x=1 unit.b=4
step
set code=971 run=1
expect result=2 flags=0 regs.x=5 unit.b=2
step
set code=814 run=1
expect result=4 flags=0 regs.x=2 unit.b=2
step
set code=202 run=1
expect result=2 flags=0 regs.x=4 unit.b=2
step
set code=558 run=1
expect result=0 flags=2 regs.x=2 unit.b=2
step
set code=468 run=1
expect result=4 flags=0 regs.x=4 unit.b=4
step
set code=27 run=0
expect result=254 flags=1 regs.x=1 unit.b=253
step
set code=115 run=1
expect result=1 flags=0 regs.x=252 unit.b=4
step
set code=977 run=1
expect result=2 flags=0 regs.x=4 unit.b=4
step
set code=956 run=1
expect result=0 flags=3 regs.x=1 unit.b=253
step
set code=776 run=1
expect result=4 flags=0 regs.x=2 unit.b=1
step
set code=1008 run=1
expect result=126 flags=0 regs.x=253 unit.b=4
step
set code=37 run=1
expect result=3 flags=1 regs.x=1 unit.b=2
step
set code=710 run=1
expect result=252 flags=0 regs.x=3 unit.b=2
step
set code=784 run=1
expect result=4 flags=1 regs.x=2 unit.b=3
step
set code=418 run=1
expect result=3 flags=1 regs.x=1 unit.b=2
step
set code=170 run=1
expect result=0 flags=2 regs.x=1 unit.b=1
step
set code=832 run=1
expect result=6 flags=0 regs.x=3 unit.b=2
step
set code=580 run=0
expect result=1 flags=0 regs.x=3 unit.b=2
step
set code=734 run=0
expect result=252 flags=1 regs.x=3 unit.b=253
step
set code=280 run=1
expect result=0 flags=3 regs.x=2 unit.b=253
step
set code=698 run=1
expect result=254 flags=1 regs.x=1 unit.b=253
step
set code=624 run=1
expect result=254 flags=0 regs.x=253 unit.b=3
step
set code=938 run=1
expect result=0 flags=2 regs.x=1 unit.b=1
step
set code=770 run=0
expect result=4 flags=0 regs.x=2 unit.b=2
step
set code=208 run=1
expect result=0 flags=2 regs.x=3 unit.b=3
step
set code=160 run=0
expect result=255 flags=1 regs.x=1 unit.b=2
step
set code=12 run=1
expect result=3 flags=0 regs.x=2 unit.b=1
step
set code=169 run=0
expect result=0 flags=2 regs.x=1 unit.b=1
step
set code=205 run=1
expect result=2 flags=0 regs.x=3 unit.b=1
step
set code=999 run=1
expect result=126 flags=0 regs.x=253 unit.b=2
step
set code=926 run=1
expect result=1 flags=1 regs.x=2 unit.b=126
step
set code=113 run=1
expect result=128 flags=0 regs.x=126 unit.b=2
step
set code=424 run=1
expect result=1 flags=0 regs.x=1 unit.b=1
step
set code=776 run=0
expect result=0 flags=2 regs.x=128 unit.b=1
step
set code=559 run=1
expect result=0 flags=2 regs.x=0 unit.b=1
step
set code=284 run=1
expect result=0 flags=2 regs.x=128 unit.b=0
step
set code=447 run=0
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=825 run=1
expect result=2 flags=0 regs.x=1 unit.b=0
step
set code=328 run=1
expect result=0 flags=2 regs.x=2 unit.b=1
step
set code=626 run=1
expect result=2 flags=1 regs.x=0 unit.b=2
step
set code=706 run=1
expect result=253 flags=0 regs.x=2 unit.b=2
step
set code=1001 run=1
expect result=0 flags=3 regs.x=0 unit.b=1
step
set code=213 run=1
expect result=0 flags=2 regs.x=2 unit.b=2
step
set code=448 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=612 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=421 run=0
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=557 run=1
expect result=0 flags=2 regs.x=1 unit.b=1
step
set code=599 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=279 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=893 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=800 run=1
expect result=2 flags=0 regs.x=1 unit.b=0
step
set code=118 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=881 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=436 run=1
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=256 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=569 run=1
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=383 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=499 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=596 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=139 run=1
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=151 run=1
expect result=1 flags=0 regs.x=1 unit.b=0
step
set code=223 run=1
expect result=255 flags=1 regs.x=0 unit.b=1
step
set code=377 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=477 run=1
expect result=255 flags=1 regs.x=0 unit.b=255
step
set code=51 run=1
expect result=0 flags=3 regs.x=1 unit.b=255
step
set code=328 run=1
expect result=0 flags=2 regs.x=255 unit.b=0
step
set code=904 run=1
expect result=127 flags=0 regs.x=255 unit.b=0
step
set code=626 run=1
expect result=0 flags=2 regs.x=255 unit.b=255
step
set code=106 run=1
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=193 run=1
expect result=0 flags=2 regs.x=255 unit.b=255
step
set code=827 run=1
expect result=0 flags=3 regs.x=0 unit.b=255
step
set code=203 run=1
expect result=255 flags=0 regs.x=255 unit.b=0
step
set code=368 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=431 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=877 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=839 run=0
expect result=252 flags=0 regs.x=255 unit.b=0
step
set code=159 run=1
expect result=1 flags=1 regs.x=0 unit.b=255
step
set code=477 run=1
expect result=255 flags=0 regs.x=254 unit.b=1
step
set code=1018 run=1
expect result=0 flags=2 regs.x=1 unit.b=1
step
set code=134 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=801 run=1
expect result=254 flags=0 regs.x=255 unit.b=0
step
set code=544 run=1
expect result=1 flags=0 regs.x=255 unit.b=254
step
set code=48 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=427 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=906 run=1
expect result=127 flags=1 regs.x=254 unit.b=255
step
set code=783 run=1
expect result=252 flags=1 regs.x=254 unit.b=255
step
set code=169 run=1
expect result=0 flags=2 regs.x=255 unit.b=255
step
set code=1011 run=1
expect result=126 flags=1 regs.x=252 unit.b=255
step
set code=134 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=338 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
set code=402 run=1
expect result=255 flags=1 regs.x=0 unit.b=255
step
set code=931 run=1
expect result=63 flags=0 regs.x=126 unit.b=0
step
set code=369 run=0
expect result=252 flags=1 regs.x=252 unit.b=255
step
set code=389 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=728 run=1
expect result=255 flags=1 regs.x=0 unit.b=252
step
set code=340 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=869 run=1
expect result=248 flags=0 regs.x=252 unit.b=0
step
set code=92 run=1
expect result=244 flags=1 regs.x=248 unit.b=252
step
set code=937 run=1
expect result=31 flags=0 regs.x=63 unit.b=63
step
set code=792 run=1
expect result=62 flags=1 regs.x=31 unit.b=252
step
set code=41 run=1
expect result=126 flags=0 regs.x=63 unit.b=63
step
set code=950 run=1
expect result=31 flags=1 regs.x=63 unit.b=248
step
set code=21 run=1
expect result=118 flags=1 regs.x=126 unit.b=248
step
set code=83 run=1
expect result=236 flags=0 regs.x=118 unit.b=118
step
set code=486 run=1
expect result=254 flags=0 regs.x=252 unit.b=126
step
set code=701 run=1
expect result=19 flags=1 regs.x=236 unit.b=252
step
set code=837 run=1
expect result=38 flags=1 regs.x=19 unit.b=126
step
set code=547 run=1
expect result=146 flags=0 regs.x=236 unit.b=126
step
set code=625 run=1
expect result=218 flags=0 regs.x=252 unit.b=38
step
set code=225 run=1
expect result=34 flags=0 regs.x=253 unit.b=218
step
set code=629 run=1
expect result=218 flags=0 regs.x=252 unit.b=38
step
set code=955 run=1
expect result=73 flags=1 regs.x=146 unit.b=252
step
set code=411 run=1
expect result=254 flags=1 regs.x=34 unit.b=252
step
set code=839 run=1
expect result=180 flags=0 regs.x=218 unit.b=34
step
set code=577 run=1
expect result=248 flags=0 regs.x=218 unit.b=34
step
set code=874 run=1
expect result=104 flags=1 regs.x=180 unit.b=254
step
set code=318 run=0
expect result=180 flags=0 regs.x=254 unit.b=180
step
set code=628 run=1
expect result=110 flags=1 regs.x=180 unit.b=218
step
set code=166 run=1
expect result=6 flags=0 regs.x=254 unit.b=248
step
set code=223 run=1
expect result=38 flags=0 regs.x=218 unit.b=180
step
set code=99 run=1
expect result=30 flags=1 regs.x=38 unit.b=248
step
set code=478 run=1
expect result=254 flags=0 regs.x=218 unit.b=38
step
set code=699 run=0
expect result=225 flags=1 regs.x=30 unit.b=38
step
set code=11 run=1
expect result=22 flags=0 regs.x=248 unit.b=30
step
set code=669 run=1
expect result=7 flags=0 regs.x=248 unit.b=38
step
set code=943 run=1
expect result=11 flags=0 regs.x=22 unit.b=22
step
set code=69 run=1
expect result=255 flags=1 regs.x=6 unit.b=248
step
set code=718 run=1
expect result=0 flags=2 regs.x=255 unit.b=22
step
set code=1005 run=1
expect result=5 flags=1 regs.x=11 unit.b=22
step
set code=2 run=1
expect result=240 flags=0 regs.x=248 unit.b=248
step
set code=80 run=1
expect result=10 flags=0 regs.x=5 unit.b=5
step
set code=846 run=1
expect result=10 flags=1 regs.x=5 unit.b=22
step
set code=875 run=1
expect result=22 flags=1 regs.x=11 unit.b=22
step
set code=874 run=1
expect result=22 flags=1 regs.x=11 unit.b=22
step
set code=186 run=1
expect result=11 flags=0 regs.x=22 unit.b=11
step
set code=75 run=1
expect result=27 flags=1 regs.x=5 unit.b=22
step
set code=954 run=1
expect result=13 flags=0 regs.x=27 unit.b=11
step
set code=201 run=1
expect result=234 flags=1 regs.x=5 unit.b=27
step
set code=236 run=1
expect result=240 flags=1 regs.x=11 unit.b=27
step
set code=278 run=1
expect result=0 flags=2 regs.x=234 unit.b=5
step
set code=837 run=1
expect result=10 flags=1 regs.x=5 unit.b=234
step
set code=593 run=1
expect result=0 flags=2 regs.x=10 unit.b=10
step
set code=807 run=1
expect result=54 flags=0 regs.x=27 unit.b=0
step
set code=210 run=1
expect result=0 flags=2 regs.x=10 unit.b=10
step
set code=811 run=0
expect result=54 flags=0 regs.x=27 unit.b=27
step
set code=240 run=1
expect result=44 flags=0 regs.x=54 unit.b=10
step
set code=763 run=1
expect result=201 flags=0 regs.x=54 unit.b=54
step
set code=73 run=1
expect result=211 flags=1 regs.x=10 unit.b=201
step
set code=113 run=1
expect result=64 flags=0 regs.x=54 unit.b=10
step
set code=290 run=1
expect result=64 flags=0 regs.x=201 unit.b=64
step
set code=675 run=1
expect result=54 flags=0 regs.x=201 unit.b=64
step
set code=747 run=0
expect result=201 flags=0 regs.x=54 unit.b=54
step
set code=574 run=1
expect result=0 flags=2 regs.x=54 unit.b=54
step
set code=593 run=1
expect result=0 flags=2 regs.x=10 unit.b=10
step
set code=78 run=1
expect result=64 flags=1 regs.x=10 unit.b=54
step
set code=351 run=1
expect result=2 flags=1 regs.x=10 unit.b=54
step
set code=170 run=1
expect result=0 flags=2 regs.x=54 unit.b=54
step
set code=38 run=1
expect result=54 flags=0 regs.x=54 unit.b=0
step
set code=659 run=1
expect result=255 flags=1 regs.x=0 unit.b=10
step
set code=428 run=1
expect result=255 flags=0 regs.x=255 unit.b=255
step
expect regs.r0=0 regs.r1=255 regs.r2=10 regs.r3=2 cycles=271
