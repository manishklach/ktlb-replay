"""Summarize paired contrasts; calculate quantiles within each process first."""

import csv
from pathlib import Path
from statistics import median

rows = list(csv.DictReader((Path(__file__).parent / "cost-local.csv").open()))
assert len(rows) == 100
for graph in ("kron", "shifting"):
    groups = {}
    for row in rows:
        if row["graph"] == graph:
            groups.setdefault(row["policy"], {})[int(row["block"])] = row

    def values(arm, field):
        return [float(groups[arm][i][field]) for i in range(10)]

    def delta(a, b):
        return median(x - y for x, y in zip(a, b))

    print(graph)
    for arm in ("reference", "monitor-access", "access", "monitor-proxy", "proxy"):
        print(
            arm,
            "Medge/s, total ms, p99 ms, transition ms, processing p99 ms:",
            *(
                round(median(values(arm, f)), 3)
                for f in (
                    "Medges_s",
                    "total_ms",
                    "batch_p99_ms",
                    "policy_ms",
                    "processing_p99_ms",
                )
            )
        )
    for arm in ("access", "proxy"):
        base = values("reference", "total_ms")
        full = values(arm, "total_ms")
        monitor = values("monitor-" + arm, "total_ms")
        transition = values(arm, "policy_ms")
        processing = [t - p for t, p in zip(full, transition)]
        tail = values(arm, "batch_p99_ms")
        target = values("reference", "batch_p99_ms")
        print(
            arm,
            "paired full gap ms, monitor gap ms, full minus monitor ms, residual after free transitions ms:",
            *(
                round(x, 3)
                for x in (
                    delta(full, base),
                    delta(monitor, base),
                    delta(full, monitor),
                    delta(processing, base),
                )
            )
        )
        print(
            "paired p99 gap ms, residual after free transitions ms:",
            round(delta(tail, target), 3),
            round(delta(values(arm, "processing_p99_ms"), target), 3),
        )
        print(
            "required throughput increase %, p99 reduction %:",
            round(median(100 * (x / y - 1) for x, y in zip(full, base)), 1),
            round(median(100 * (1 - y / x) for x, y in zip(tail, target)), 1),
        )
        print(
            "blocks winning throughput, p99, both:",
            sum(x < y for x, y in zip(full, base)),
            sum(x < y for x, y in zip(tail, target)),
            sum(x < y and a < b for x, y, a, b in zip(full, base, tail, target)),
        )
