# a car comes after some time
set tick=1
step 8
expect green=1 wait=8
set car=1
step
expect yellow=1 state=1 wait=0
step 12
