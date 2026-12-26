# a counter with two digits
module digit
  input step clear
  reg q:2 @1 = clear ? 0'2 : step ? q + 1'2 : q
  output value:2 = q
  output carry = step & q == 3'2
end

module counter
  input go
  use low = digit(step = go, clear = 0)
  use high = digit(step = low.carry, clear = value[3])
  output value:4 = {high.value, low.value}
end
