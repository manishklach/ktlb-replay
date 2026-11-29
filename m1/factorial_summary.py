"""Report arm medians and within-block factorial contrasts."""
import csv
from pathlib import Path
from statistics import median

arms = ["reference", "proxy", "continuous-rare", "burst-frequent", "burst-rare"]
with Path(__file__).with_name("factorial-local.csv").open() as source:
    rows = list(csv.DictReader(source))
assert len(rows) == 100
for graph in ("kron", "shifting"):
    records = {(r["policy"], int(r["block"])): r for r in rows if r["graph"] == graph}
    assert len(records) == 50 and len({r["hash"] for r in records.values()}) == 1
    def vals(arm, field):
        return [float(records[arm,i][field]) for i in range(10)]
    def diffs(left, right, field):
        return [a-b for a,b in zip(vals(left,field),vals(right,field))]
    print(graph)
    for arm in arms:
        differences = [diffs(arm, "reference", f) for f in ("Medges_s","batch_p99_ms")]
        both = sum(s>0 and p<0 for s,p in zip(*differences))
        print(arm, "Medge/s, batch p99 ms, timed ms, transition ms, promotions, demotions:",
              *(round(median(vals(arm,f)),3) for f in ("Medges_s","batch_p99_ms","total_ms","policy_ms","promotions","demotions")), "joint wins", both)
    for left,right in [("burst-frequent","proxy"),("burst-rare","continuous-rare"),("continuous-rare","proxy"),("burst-rare","burst-frequent")]:
        print(left,"minus",right,"paired elapsed ms / p99 ms:",
              *(round(median(diffs(left,right,f)),3) for f in ("total_ms","batch_p99_ms")))
    for field in ("total_ms","batch_p99_ms"):
        print("interaction",field, round(median(a-b for a,b in zip(diffs("burst-rare","continuous-rare",field),diffs("burst-frequent","proxy",field))),3))
