module alu
  input op:3 a:3 b:3
  wire diff:3 = a - b
  output y:3 = op == 0'3 ? a + b : op == 1'3 ? diff : op == 2'3 ? a & b : op == 3'3 ? a | b : op == 4'3 ? a ^ b : op == 5'3 ? ~a : op == 6'3 ? {a[1:0], 0} : {0, a[2:1]}
  output zero = y == 0'3
  output less = a < b
end
module lfsr
  input hold
  reg s:16 @0xACE1 = hold ? s : {s[14:0], s[15] ^ s[13] ^ s[12] ^ s[10]}
  output bit = s[15]
  output word:16 = s
end
