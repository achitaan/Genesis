module wide
  input a:64 b:64
  output sum:64 = a + b
  output diff:64 = a - b
  output inv:64 = ~a
  output top = a[63]
  output mix:64 = {b[31:0], a[63:32]}
  output cmp:6 = {a == b, a != b, a < b, a <= b, a > b, a >= b}
end
