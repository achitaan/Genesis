module two
 input a b
 output x = a
 output y = b
end
module t
 input i
 use p = two(a = i, b = p.x)
 output o = p.y
end
module bad
 input i
 use p = two(a = p.y, b = p.x)
 output o = i
end
