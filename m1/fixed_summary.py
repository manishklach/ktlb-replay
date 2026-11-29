"""Describe paired effects; bootstrap intervals describe this host and graph seed."""
import csv
import random
from pathlib import Path
from statistics import median

root = Path(__file__).parent
with (root/"fixed-local.csv").open() as f:
    rows=list(csv.DictReader(f))
with (root/"fixed-profile.csv").open() as f:
    profile=list(csv.DictReader(f))
assert len(rows)==80 and len(profile)==128
for graph in ("kron","shifting"):
    counts=[r for r in profile if r["graph"]==graph]
    top=[r for r in counts if int(r["selected"])]
    print(graph, "regions", [int(r["region"]) for r in top], "walk share %", round(100*sum(int(r["modeled_walks"]) for r in top)/sum(int(r["modeled_walks"]) for r in counts),2))
    data={(int(r["pair"]),r["policy"]):r for r in rows if r["graph"]==graph}
    changes=[]
    for field in ("Medges_s","batch_p99_ms"):
        a,b=([float(data[i,arm][field]) for i in range(20)] for arm in ("reference","fixed"))
        effects=[100*(y/x-1) for x,y in zip(a,b)]
        rng=random.Random(2026)
        simulated=sorted(median(rng.choices(effects,k=20)) for _ in range(10000))
        print(field, "4KiB / fixed",round(median(a),3),round(median(b),3),"paired median %",round(median(effects),2),"bootstrap 95% interval",round(simulated[249],2),round(simulated[9749],2))
        changes.append(effects)
    x,y=changes
    print("wins throughput / p99 / both:",sum(i>0 for i in x),sum(i<0 for i in y),sum(i>0 and j<0 for i,j in zip(x,y)))
