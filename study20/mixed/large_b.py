"""python3 large.py OUT - write one large, ordinary use of each of the three tasks."""
import os
import random
import sys


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as file:
        file.write(text)


# --- soundlaw: a dictionary and a long history of sound changes ---

CLASSES = """sounds th ch sh ng aa ee ii oo uu
class V = a e i o u
class L = aa ee ii oo uu
class A = V L
class F = i e ii ee
class P = p t k
class B = b d g
class H = f th h
class N = m n ng
class R = l r
class C = P B H N R s w y ch sh
"""
CHANGES = [
    "P > H ! s_, H_", "B > P / _#, _P", "P > B / A_A, N_", "V > L / _R#, _NC", "L > V / _CC",
    "a > e / _(C)(C)F", "o > e / _C(C)i", "V > 0 / A(C)C_#", "0 > e / #_sP", "s > r / V_V",
    "k > ch / _F", "t > ch / _i A", "n > m / _p, _b", "n > ng / _k, _g", "h > 0 / #_, C_",
    "th > d / A_A, R_", "e > i / _N C", "u > o / _(C)*a", "w > 0 / _u, _o", "y > i / C_C",
    "C > @@ / #(C)V_y", "V > 0 / #(C)(C)A(C)_CA", "g > y / F_, _F ! N_", "f > h / _u",
    "L > V / _#", "m > n / _#", "R > 0 / R_", "sh > s / _C", "0 > d / n_r"]


def soundlaw(out, rng):
    lines = [CLASSES]
    for number, change in enumerate(CHANGES + [CHANGES[i] for i in (2, 4, 7, 12, 13, 24, 25)], 1):
        repeat = " repeat" if number % 9 == 0 else ""
        lines.append(f"rule law-{number}{repeat}: {change}\n")
        if number % 12 == 0:
            lines.append(f"stage Period-{number // 12}\n\n")
    write(f"{out}/files/laws.txt", "".join(lines))
    starts = "p t k b d g s m n l r w h st sk pr tr kl br sp y".split() + [""]
    vowels = "a e i o u a e i o u aa ii oo".split()
    ends = "n r s l t k m nt rk ng".split() + [""] * 12
    glosses = "water stone to go big fire hand house old river friend".split()
    words = []
    for _ in range(9000):
        word = "".join(rng.choice(starts) + rng.choice(vowels) + rng.choice(ends)
                       for _ in range(rng.choice((1, 2, 2, 3, 3, 4))))
        attested = ""
        if rng.random() < 0.4:
            attested = " = " + word.replace("p", "f").replace("k", "h")[:max(1, len(word) - 1)]
        words.append(f"{word}{attested} {rng.choice(glosses)}\n")
    write(f"{out}/files/dictionary.txt", "".join(words))
    write(f"{out}/args", "laws.txt dictionary.txt\n")


# --- fence: the traffic of a day against the rules of a large site ---

def fence(out, rng):
    nets = [f"net-{i}" for i in range(60)]
    lines = [f"address {name} = 10.{i}.0.0/16 !10.{i}.{rng.randint(0, 255)}.0/24\n"
             for i, name in enumerate(nets)]
    for i in range(20):
        lines.append(f"address group-{i} = {' '.join(rng.sample(nets, 4))} 192.168.{i}.0/24\n")
    write(f"{out}/files/lib/addresses.fw", "".join(lines))
    ports = [22, 25, 53, 80, 110, 123, 143, 389, 443, 445, 587, 993, 3306, 5432, 8080, 9100]
    lines = [f"service svc-{port} = tcp/{port} udp/{port}\n" for port in ports]
    lines.append("service high = tcp/20000-29999 udp/20000-29999\n")
    write(f"{out}/files/lib/services.fw", "".join(lines))
    services = [f"svc-{port}" for port in ports] + ["high"]
    names = nets + [f"group-{i}" for i in range(20)]
    lines = ["include lib/addresses.fw\ninclude lib/services.fw\n"]
    for part in range(4):
        lines.append(f"policy part-{part} default deny {{\n")
        for _ in range(45):
            lines.append(f"  {rng.choice(['allow', 'allow', 'deny'])} "
                         f"{' '.join(rng.sample(names, 2))} -> {' '.join(rng.sample(names, 2))}"
                         f" : {' '.join(rng.sample(services, 2))}{rng.choice(['', ' log'])}\n")
        lines.append("}\n")
    lines.append("policy main default deny {\n")
    lines.extend(f"  use part-{part}\n" for part in range(4))
    lines.append("  allow 10.0.0.0/8 -> any : icmp\n}\n")
    write(f"{out}/files/site.fw", "".join(lines))

    def address():
        return f"10.{rng.randint(0, 59)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"

    packets = []
    for _ in range(25000):
        service = rng.choice(["icmp", f"tcp/{rng.randint(20000, 32000)}"]
                             + [f"{rng.choice(['tcp', 'udp'])}/{rng.choice(ports)}"] * 8)
        packets.append(f"{address()} {address()} {service}\n")
    write(f"{out}/files/traffic.txt", "".join(packets))
    write(f"{out}/args", "test -f csv -o decisions.csv site.fw traffic.txt\n")


# --- orient: the split times of a very large event ---

def clock(seconds):
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def orient(out, rng):
    courses = {f"Course-{i}": rng.sample(range(31, 250), rng.randint(12, 28)) for i in range(12)}
    classes = {f"{sex}{age}": rng.choice(list(courses)) for sex in "MW" for age in range(20, 85, 5)}
    lines = [f"course {name} {' '.join(map(str, controls))}\n" for name, controls in courses.items()]
    lines += [f"class {name} {course} limit 240\n" for name, course in classes.items()]
    write(f"{out}/files/courses.txt", "".join(lines))
    first = "Ann Bo Cid Dan Eva Finn Gro Hal Ida Jon Kai Lea Mia Nils Ola Pia Roy Sif Tor Una".split()
    last = "Lund Ek Berg Dahl Moe Vik Holm Strand Aas Lie Ness Rud Hauge Bakke Solli".split()
    entries = ["card,name,club,class,start\n"]
    cards = [[] for _ in range(4)]
    for card in rng.sample(range(1000, 99999), 24000):
        group = rng.choice(list(classes))
        start = 9 * 3600 + 30 * rng.randint(0, 360)
        name = f"{rng.choice(first)} {rng.choice(last)}"
        entries.append(f"{card},{name},Club {rng.randint(1, 300)},{group},{clock(start)}\n")
        if rng.random() < 0.02:
            continue
        now = start
        parts = [str(card)]
        for control in courses[classes[group]]:
            now += int(rng.lognormvariate(5, 0.4))
            if rng.random() < 0.05:
                parts.append(f"{rng.randint(31, 249)}={clock(now)}")
                now += rng.randint(5, 60)
            if rng.random() > 0.003:
                parts.append(f"{control}={clock(now)}")
        parts.append(f"F={clock(now + rng.randint(20, 90))}")
        rng.choice(cards).append(" ".join(parts) + "\n")
    write(f"{out}/files/entries.csv", "".join(entries))
    for number, lines in enumerate(cards, 1):
        write(f"{out}/files/cards/{number}.txt", "".join(lines))
    write(f"{out}/args", "splits --slow 40 --dir splits courses.txt entries.csv "
          + " ".join(f"cards/{n}.txt" for n in range(1, 5)) + "\n")


def main():
    for make in (soundlaw, fence, orient):
        make(f"{sys.argv[1]}/{make.__name__}", random.Random(27))


if __name__ == "__main__":
    main()
