watch code run result flags cycles
set code=273 run=1
expect result=0 flags=3 regs.x=0 unit.b=10
step
set code=409 run=1
step
set code=114 run=0
expect result=9 flags=0 regs.x=255 unit.b=10
step
set code=110 run=1
step
set code=946 run=1
step
set code=99 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=821 run=1
step
set code=111 run=1
expect result=253 flags=0 regs.x=255 unit.b=254
step
set code=664 run=1
expect result=0 flags=2 regs.x=255 unit.b=253
step
set code=101 run=1
expect result=252 flags=1 regs.x=253 unit.b=255
step
set code=47 run=0
step
set code=966 run=1
step
set code=796 run=0
expect result=254 flags=0 regs.x=255 unit.b=253
step
set code=837 run=1
step
set code=292 run=1
step
set code=153 run=1
expect result=2 flags=0 regs.x=255 unit.b=253
step
set code=706 run=1
step
set code=605 run=1
expect result=5 flags=1 regs.x=248 unit.b=253
step
set code=817 run=1
step
set code=482 run=1
expect result=253 flags=0 regs.x=252 unit.b=252
step
set code=1006 run=1
expect result=126 flags=1 regs.x=253 unit.b=254
step
set code=740 run=0
step
set code=517 run=1
expect result=0 flags=2 regs.x=252 unit.b=252
step
set code=14 run=1
step
set code=108 run=1
step
set code=825 run=1
expect result=252 flags=0 regs.x=254 unit.b=253
step
set code=834 run=1
step
set code=347 run=1
step
set code=744 run=1
expect result=2 flags=0 regs.x=253 unit.b=0
step
set code=469 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=932 run=1
expect result=0 flags=3 regs.x=1 unit.b=252
step
set code=305 run=1
step
set code=212 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=513 run=1
step
set code=46 run=1
expect result=0 flags=2 regs.x=0 unit.b=0
step
set code=253 run=1
expect result=0 flags=2 regs.x=253 unit.b=253
step
set code=641 run=1
expect result=255 flags=0 regs.x=0 unit.b=0
step
set code=773 run=1
expect result=254 flags=0 regs.x=255 unit.b=255
step
set code=978 run=1
expect result=127 flags=0 regs.x=254 unit.b=254
step
set code=537 run=0
expect result=2 flags=0 regs.x=255 unit.b=253
step
expect regs.r0=255 regs.r1=0 regs.r2=254 regs.r3=253 cycles=35
