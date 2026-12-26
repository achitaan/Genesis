module consts # no inputs
output x : 8 = 0x0F ' 8
output y=1
output z:12=y?{x,0b1010'4}:0'12
end