module prec
  input a:2 b:2 c d
  output o1 = c | d & c ^ d
  output o2 = c & a == b
  output o3 = a + b == b - 1'2
  output o4:2 = ~a + b
  output o5:2 = c ? a : d ? b : a ^ b
  output o6:2 = c ? d ? 1'2 : 2'2 : 3'2
  output o7 = ~~c & ~(c & d)
  output o8:2 = a - b - 1'2
  output o9:4 = { a , { c , d } }
end
