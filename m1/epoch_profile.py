"""Profile the two deterministic M1 graphs; check against the saved whole-run counts."""
import csv
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent
with (root / "fixed-profile.csv").open() as source:
    expected = {(r["graph"], int(r["region"])): int(r["modeled_walks"]) for r in csv.DictReader(source)}

def best(counts):
    return sorted(range(64), key=lambda r: (-counts[r], r))[:3]

with tempfile.TemporaryDirectory() as tmp, (root / "epoch-counts.csv").open("w", newline="") as raw, (root / "epoch-coverage.csv").open("w", newline="") as coverage:
    exe = Path(tmp) / "cc"
    subprocess.run(["cc", "-std=c11", "-O3", "-Wall", "-Wextra", "-Werror", root / "cc.c", "-o", exe], check=True)
    w, c = csv.writer(raw), csv.writer(coverage)
    w.writerow(["graph", "epoch", "region", "walks"])
    c.writerow(["graph", "epoch", "all_walks", "fixed_walks", "best_walks", "prior_walks", "best_regions"])
    for graph in ("kron", "shifting"):
        output = subprocess.check_output([exe, "profile-epochs", "0", graph], text=True)
        records = [tuple(map(int,line.split(","))) for line in output.splitlines()]
        assert len(records) == len({(e,r) for e,r,_ in records}) == 32*64
        counts = [[0]*64 for _ in range(32)]
        for e,r,n in sorted(records):
            counts[e][r] = n
            w.writerow([graph,e,r,n])
        totals = list(map(sum,zip(*counts)))
        assert all(n==expected[graph,r] for r,n in enumerate(totals))
        fixed = best(totals)
        prev = []
        sums = [0]*4
        for e,row in enumerate(counts):
            chosen = best(row)
            values = [sum(row),sum(row[r] for r in fixed),sum(row[r] for r in chosen),sum(row[r] for r in prev)]
            sums = [a+b for a,b in zip(sums,values)]
            c.writerow([graph,e,*values," ".join(map(str,chosen))])
            prev = chosen
        print(graph, fixed, sums, [round(100*x/sums[0],3) for x in sums[1:]])
