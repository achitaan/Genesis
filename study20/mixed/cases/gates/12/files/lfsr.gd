module lfsr
  input hold
  reg s:16 @0xACE1 = hold ? s : {s[14:0], s[15] ^ s[13] ^ s[12] ^ s[10]}
  output bit = s[15]
  output word:16 = s
end
