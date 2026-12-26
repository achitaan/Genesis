module alu
  input op:3 a:8 b:8
  wire diff:8 = a - b
  output y:8 = op == 0'3 ? a + b : op == 1'3 ? diff : op == 2'3 ? a & b : op == 3'3 ? a | b : op == 4'3 ? a ^ b : op == 5'3 ? ~a : op == 6'3 ? {a[6:0], 0} : {0, a[7:1]}
  output zero = y == 0'8
  output less = a < b
end

module file4            # four registers, one written per cycle
  input we ra:2 rb:2 wa:2 d:8
  reg r0:8 = we & wa == 0'2 ? d : r0
  reg r1:8 @0x11 = we & wa == 1'2 ? d : r1
  reg r2:8 @0b1010 = we & wa == 2'2 ? d : r2
  reg r3:8 @255 = we & wa == 3'2 ? d : r3
  output x:8 = ra[1] ? (ra[0] ? r3 : r2) : ra[0] ? r1 : r0
  output y:8 = rb[1] ? (rb[0] ? r3 : r2) : rb[0] ? r1 : r0
end

module machine
  input code:10 run      # op ra rb wa we
  use regs = file4(we = code[0] & run, ra = code[6:5], rb = code[4:3], wa = code[2:1], d = unit.y)
  use unit = alu(op = code[9:7], a = regs.x, b = regs.y)
  output result:8 = unit.y
  output flags:2 = {unit.zero, unit.less}
  reg cycles:16 = run ? cycles + 1'16 : cycles
end
