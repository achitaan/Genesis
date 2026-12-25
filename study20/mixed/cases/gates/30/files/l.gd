module m
  input a:4
  wire w:4 = {w[2:0], a[0]}
  output o:4 = w
end
