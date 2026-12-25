# ripple adder
module half
  input a b
  output sum = a ^ c
  output carry = a & b
end
module full
  input a b cin
  use h1 = half(a = a, b = b)
  use h2 = half(a = h1.sum, b = cin)
  output sum = h2.sum
  output cout = h1.carry | h2.carry
end
module add4
  input a:4 b:65 cin
  use f0 = full(a = a[0], b = b[0], cin = cin)
  use f1 = full(a = a[1], b = b[1], cin = f0.cout)
  use f2 = full(a = a[2], b = b[2], cin = f1.cout)
  use f3 = full(a = a[3], b = b[3], cin = f2.cout)
  output s:4 = {f3.sum, f2.sum, f1.sum, f0.sum}
  output cout = f3.cout
end
