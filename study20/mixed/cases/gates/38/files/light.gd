module light          # traffic light
  input car tick
  reg state:2 = go ? state + 1'2 : state
  reg wait:4 = go ? 0'4 : tick ? wait + 1'4 : wait
  wire limit:4 = state == 0'2 ? 6'4 : state == 2'2 ? 5'4 : 1'4
  wire go = tick & wait >= limit & (state != 0'2 | car)
  output red = state >= 2'2
  output yellow = state[0]
  output green = state == 0'2
end
oops
