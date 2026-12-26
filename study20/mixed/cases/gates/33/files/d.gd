module a
 input x
 output y = u.y
 use u = b(x = x)
end
module b
 input x
 output y = x
end
