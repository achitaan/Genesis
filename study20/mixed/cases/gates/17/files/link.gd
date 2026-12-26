module shift8
  input load d:8
  reg q:8 = load ? d : {0, q[7:1]}
  output bit = q[0]
  output busy = q > 0'8
end
module collect
  input en bit
  reg q:8 = en ? {bit, q[7:1]} : q
  reg n:4 = en ? n + 1'4 : n
  output full = n == 8'4
  output q_out:8 = q
end
module link
  input load d:8
  reg on:4 = load ? 8'4 : on > 0'4 ? on - 1'4 : 0'4
  use tx = shift8(load = load, d = d)
  use rx = collect(en = on != 0'4, bit = tx.bit)
  output got:8 = rx.q_out
  output full = rx.full
end
