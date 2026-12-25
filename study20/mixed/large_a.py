"""python3 large.py OUT: one large, ordinary input for each task."""
import os
import random
import sys
from datetime import date, timedelta

FIRST = "Ann Bo Cy Di Ed Flo Gus Hal Ida Jo Kai Lea Max Nia Ole Pia Quin Rex Sue Tom".split()
LAST = "Lee Kim Dale Roe Stone Marsh Reed Holm Vance Wick Young Ames Birk Cole Dunn".split()


def write(out, name, args, files):
    folder = os.path.join(out, name)
    files = {f"files/{path}": text for path, text in files.items()}
    for path, text in {"args": args + "\n", **files}.items():
        full = os.path.join(folder, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="ascii") as handle:
            handle.write(text)


def clock(seconds):
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def regatta(rng):
    """The national season: six divisions, many boats, a file for each weekend."""
    entries = ["regatta National Season", "discards 4 8 12 16 20 25 30 36"]
    boats = {}
    divisions = ["Dinghy", "Skiff", "Keel", "Cruiser", "Multihull", "Junior"]
    for division in divisions:
        ratings = {f"{division[:4]}{k}": rng.randint(700, 1400) for k in range(1, 7)}
        entries += [f"class {name} {division} {rating}" for name, rating in ratings.items()]
        boats[division] = []
        for _ in range(500):
            sail = f"{rng.choice(['GBR', 'IRL', 'NED', 'FRA'])}{len(entries) * 7 + 1000}"
            name = rng.choice(list(ratings))
            boats[division].append((sail, ratings[name], rng.uniform(0.92, 1.12)))
            entries.append(f"boat {sail} {name} {rng.choice(FIRST)} {rng.choice(LAST)}")
    files = {"entries.txt": "\n".join(entries) + "\n"}
    for weekend in range(1, 19):
        lines = []
        for k, division in enumerate(divisions):
            for number in range(1, 5):
                start = 34200 + 300 * k + 6600 * (number - 1)
                lines.append(f"race {division[0]}{weekend}.{number} {division} {clock(start)}")
                laps = rng.randint(2, 4)
                for sail, rating, skill in rng.sample(boats[division], 400):
                    if rng.random() < 0.06:
                        code = rng.choice("DNS OCS DNF RET DSQ DNE RDG DNC".split())
                        lines.append(f"code {sail} {code}")
                        continue
                    done = laps if rng.random() < 0.8 else rng.randint(1, laps)
                    seconds = int(rating * done * skill * rng.uniform(0.9, 1.1))
                    lines.append(f"finish {sail} {clock(start + seconds)} {done}")
                    if rng.random() < 0.02:
                        lines.append(f"penalty {sail} 20")
        files[f"weekend{weekend:02d}.txt"] = "\n".join(lines) + "\n"
    return "--races " + " ".join(files), files


CHIP = """# a small signal processor
module lfsr
  input hold
  reg s:16 @0xACE1 = hold ? s : {s[14:0], s[15] ^ s[13] ^ s[12] ^ s[10]}
  output word:16 = s
end

module lane
  input run mode:2 gain:16 x:16
  use noise = lfsr(hold = ~run)
  wire mixed:16 = mode == 0'2 ? x + noise.word : mode == 1'2 ? x ^ noise.word : mode == 2'2 ? x - gain : {x[7:0], noise.word[15:8]}
  reg sum:32 = run ? sum + {0'16, mixed} : sum
  reg peak:16 = run & mixed > peak ? mixed : peak
  reg low:16 @0xFFFF = run & mixed < low ? mixed : low
  output total:32 = sum
  output top:16 = peak
  output over = mixed >= gain
  output range:16 = peak >= low ? peak - low : 0'16
end

module bank
  input run mode:2 gain:16 x:16
  use a = lane(run = run, mode = mode, gain = gain, x = x)
  use b = lane(run = run & a.over, mode = mode, gain = a.top, x = x + 1'16)
  use c = lane(run = run & ~b.over, mode = mode ^ 1'2, gain = b.range, x = a.top)
  use d = lane(run = run & (a.over | c.over), mode = ~mode, gain = gain, x = c.range ^ x)
  output total:32 = a.total + b.total + (c.total ^ d.total)
  output flags:4 = {d.over, c.over, b.over, a.over}
end

module chip
  input run mode:2 gain:16 x:16
  use p = bank(run = run, mode = mode, gain = gain, x = x)
  use q = bank(run = run & p.flags[0], mode = mode, gain = gain, x = p.total[15:0])
  use r = bank(run = run & p.flags != 0'4 & q.flags[1], mode = {mode[0], mode[1]}, gain = x, x = gain)
  reg time:24 = time + 1'24
  output total:32 = p.total ^ q.total ^ r.total
  output flags:12 = {r.flags, q.flags, p.flags}
  output busy = run & (p.flags[0] | q.flags[0] | r.flags[0])
end
"""


def gates(rng):
    """A long test of a small signal processor."""
    script = ["watch run mode x total flags busy", "watch p.a.peak q.b.sum r.c.noise.s time"]
    cycles = 0
    for _ in range(8000):
        run = int(rng.random() < 0.9)
        script.append(f"set run={run} mode={rng.randrange(4)} "
                      f"x={rng.randrange(65536)} gain={rng.randrange(65536):#06x}")
        steps = rng.randint(1, 9)
        script.append(f"step {steps}")
        cycles += steps
        if rng.random() < 0.4:
            script.append(f"expect time={cycles} p.a.noise.hold={1 - run}")
    files = {"chip.gd": CHIP, "long.gs": "\n".join(script) + "\n"}
    return "run chip.gd long.gs --format vcd --out chip.vcd", files


def timeclock(rng):
    """Two years of a firm with many bakeries, one clock file for each week."""
    people = [f"p{number:03d}" for number in range(1, 181)]
    staff = [f"{person};{rng.randint(1200, 2900) / 100:.2f};{rng.choice(FIRST)} {rng.choice(LAST)}"
             for person in people]
    first = date(2024, 1, 1)
    files = {"staff.txt": "\n".join(staff) + "\n"}
    for week in range(104):
        events = []
        for person in people:
            night = rng.random() < 0.2
            for day in rng.sample(range(6), 5):
                start = day * 1440 + (rng.randint(1290, 1330) if night else rng.randint(330, 560))
                end = start + rng.randint(300, 420 if night else 600)
                pause = start + rng.randint(90, 200)
                events += [(start, person, "in"), (pause, person, "break"),
                           (pause + rng.randint(10, 45), person, "back"), (end, person, "out")]
        lines = []
        for minute, person, action in sorted(events):
            day = first + timedelta(days=week * 7 + minute // 1440)
            lines.append(f"{day} {minute // 60 % 24:02d}:{minute % 60:02d} {person} {action}")
        files[f"clock/week{week + 1:03d}.log"] = "\n".join(lines) + "\n"
    args = ("pay clock --staff staff.txt --out slips --round 5 --paid-break 15 --night 22:00-06:00 "
            "--overtime-after 38 --holiday 2024-05-01 --holiday 2024-12-25 --holiday 2025-01-01")
    return args, files


def main(out):
    for number, make in enumerate((regatta, gates, timeclock)):
        args, files = make(random.Random(2700 + number))
        write(out, make.__name__, args, files)


if __name__ == "__main__":
    main(sys.argv[1])
