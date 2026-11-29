"""Profile full-stream modeled 4 KiB walks, freeze top three, then time paired fresh processes."""
import csv
import os
import subprocess
import tempfile
from pathlib import Path

directory = Path(__file__).resolve().parent
graphs = ("kron", "shifting")
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "cc"
    subprocess.run(["cc", "-O3", "-std=c11", "-Wall", "-Wextra", "-Werror", directory/"cc.c", "-o", exe], check=True)
    command = ["taskset", "-c", str(min(os.sched_getaffinity(0))), exe]
    masks = {}
    with (directory/"fixed-profile.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["graph","region","modeled_walks","selected"])
        for graph in graphs:
            output = subprocess.check_output(command+["profile","0",graph],text=True)
            counts = [tuple(map(int,line.split(","))) for line in output.splitlines()]
            assert [r for r,w in counts] == list(range(64))
            top = {r for r,w in sorted(counts,key=lambda x:(-x[1],x[0]))[:3]}
            masks[graph] = format(sum(1<<r for r in top),"x")
            writer.writerows((graph,r,w,int(r in top)) for r,w in counts)
    with (directory/"fixed-local.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow("pair,position,graph,policy,residue,Medges_s,batch_p99_ms,policy_ms,promotions,demotions,hash,total_ms,processing_p99_ms".split(","))
        hashes = {}
        for i in range(20):
            for graph in (graphs if i%2==0 else reversed(graphs)):
                for pos,arm in enumerate(["fixed","reference"] if (i//2+i)%2 else ["reference","fixed"]):
                    row = subprocess.check_output(command+[arm,masks[graph] if arm=="fixed" else "0",graph,"--cost"],text=True).strip().split(",")
                    assert len(row)==11 and row[8]==hashes.setdefault(graph,row[8]) and float(row[5])==0
                    writer.writerow([i,pos]+row)
                    f.flush()
