"""Summarize twelve matched blocks for each graph."""
import csv
from pathlib import Path
from statistics import median

with Path(__file__).with_name("burst-local.csv").open() as source:
    records = list(csv.DictReader(source))
assert len(records) == 72
for graph in ("kron", "shifting"):
    rows = [r for r in records if r["graph"] == graph]
    assert len({r["hash"] for r in rows}) == 1
    def series(arm, field):
        ordered = sorted((r for r in rows if r["policy"] == arm), key=lambda r:int(r["block"]))
        assert [int(r["block"]) for r in ordered] == list(range(12))
        return [float(r[field]) for r in ordered]
    print(graph)
    for arm in ("reference","proxy","burst"):
        print(arm, "median M edges/s, batch p99 ms, promotions, demotions, policy ms:",
              *[round(median(series(arm,f)),3) for f in ("Medges_s","batch_p99_ms","promotions","demotions","policy_ms")])
    for control in ("reference","proxy"):
        changes = [[100*(a/b-1) for a,b in zip(series("burst",field),series(control,field))]
                   for field in ("Medges_s","batch_p99_ms")]
        speed, tail = changes
        print("burst vs", control, "paired throughput and p99 changes %:", round(median(speed),2),round(median(tail),2),
              "faster / lower tail / both:",sum(x>0 for x in speed),sum(y<0 for y in tail),sum(x>0 and y<0 for x,y in zip(speed,tail)))
