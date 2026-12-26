module dff
 input input
 reg q = input
 output output = q
end
module ring
 use end = dff(input = b.output)
 use b = dff(input = c.output)
 use c = dff(input = ~end.output)
 reg x:4 @9 = y
 reg y:4 @6 = x
 output module:3 = {end.output, b.output, c.output}
end
