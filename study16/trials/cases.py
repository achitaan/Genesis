"""Original seeded Genesis 1.5 generation trial inputs."""

import random


def cases():
    r = random.Random(1181)
    result = []

    def add(name, data):
        result.append((name, data))

    add("cost", "1 1 1 0 1\r\n64000 262144 86400 86400 10\r\n\r\n125 128 120 0 10\r\n")
    for i, maximum in enumerate([64000, 262144, 86400, 86400, 10]):
        batch = []
        for n in (0, 1, maximum - 1, maximum, maximum + 1, 999999):
            v = [33, 128, 901, 120, 3]
            v[i] = n
            batch.append(" ".join(map(str, v)))
        add("cost", "\n".join(batch))
    add(
        "cost",
        "\n".join(
            " ".join(str(r.randint(1, m)) for m in [64000, 262144, 86400, 86400, 10])
            for _ in range(20000)
        ),
    )
    for size, step, cmd in [
        (2, 1, "all"),
        (10, 3, "first 7"),
        (10, 1, "first 0"),
        (10, 2, "first 11"),
        (3, 3, "range 1 3"),
        (5, 1, "range 4 4"),
        (5, 1, "range 0 6"),
        (4, 2, "ids u3 u1 u2"),
        (4, 1, "ids u0 u0"),
        (4, 1, "ids u0 u6 u0"),
        (1, 0, "other"),
        (2, 0, "all"),
        (2, 1001, "all"),
        (64, 1, "all"),
        (65, 1, "all"),
        (1000, 16, "all"),
        (2000, 100, "all"),
        (2000, 40, "first 1000"),
        (2000, 20, "ids " + " ".join("u" + str(i) for i in range(1001))),
        (2000, 20, "ids " + " ".join("u" + str(i) for i in range(999, -1, -1))),
    ]:
        add("plan", " ".join(f"u{i}" for i in range(size)) + f"\r\n{step}\r\n{cmd}\r\n")
    for direction in ["lower", "higher"]:
        for n in [1, 2, 15, 120, 10000]:
            units = [f"u{i}" for i in range(n)]
            lines = []
            for j, u in enumerate(units):
                for side in "BC":
                    for _ in range(r.choice([0, 1, 1, 1, 1, 1, 2]) if j > 1 else 1):
                        state = (
                            r.choice(["ok", "ok", "ok", "error", "missing", "partial"])
                            if j > 1
                            else "ok"
                        )
                        value = r.randrange(5) if j else 55
                        lines.append(f"{side} {u} {state} {value}")
            r.shuffle(lines)
            add("paired", "\n".join([direction, " ".join(units), *lines]))
    add(
        "paired",
        "higher\na b c d\nB a error 0\nC a partial 2\nB b missing 2\nC b partial 3\nB d ok 0\nB d ok 0\nC d error 0\n",
    )
    states = "queued dispatching provisioning running uploading terminating cancelling completed failed timed_out cancelled".split()
    for n in [1, 20, 1000, 50000]:
        add(
            "history",
            "\n".join(
                f"job{r.randrange(1 + n // 15)} {r.choice(states)}" for _ in range(n)
            ),
        )
    paths = [
        "",
        "dispatching",
        "dispatching provisioning",
        "dispatching provisioning running",
        "dispatching provisioning running uploading",
        "dispatching terminating",
        "dispatching cancelling",
        "dispatching provisioning running uploading completed",
        "dispatching failed",
        "dispatching provisioning running timed_out",
        "cancelled",
    ]
    add(
        "history",
        "\r\n".join(
            f"job{j}x{k} {s}"
            for j, path in enumerate(paths)
            for k, to in enumerate(states)
            for s in (path + " " + to).split()
        ),
    )
    return result
