"""Run ten position-balanced blocks of all five policies on each graph."""

import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).parent
arms = ["reference", "monitor-access", "access", "monitor-proxy", "proxy"]
burst = sys.argv[1:] == ["--burst"]
factorial = sys.argv[1:] == ["--factorial"]
if factorial:
    arms = ["reference", "proxy", "continuous-rare", "burst-frequent", "burst-rare"]
if sys.argv[1:] and not (burst or factorial):
    raise SystemExit("usage: cost_run.py [--burst | --factorial]")
if burst:
    arms = ["reference", "proxy", "burst"]
cpu = min(os.sched_getaffinity(0))
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(
    "block,position,graph,policy,residue,Medges_s,batch_p99_ms,policy_ms,promotions,demotions,hash,total_ms,processing_p99_ms".split(
        ","
    )
)
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "cc"
    subprocess.run(
        [
            "cc",
            "-std=c11",
            "-O3",
            "-Wall",
            "-Wextra",
            "-Werror",
            root / "cc.c",
            "-o",
            exe,
        ],
        check=True,
    )
    hashes = {}
    for block, residue in enumerate(([2, 3, 8, 3, 1] * 3)[:12 if burst else 10]):
        for graph in (["kron", "shifting"] if block % 2 == 0 else ["shifting", "kron"]):
            start = block % len(arms)
            order = arms[start:] + arms[:start]
            if (block // len(arms)) % 2:
                order.reverse()
            for position, arm in enumerate(order):
                row = (
                    subprocess.check_output(
                        [
                            "taskset",
                            "-c",
                            str(cpu),
                            exe,
                            arm,
                            str(residue),
                            graph,
                            "--cost",
                        ],
                        text=True,
                    )
                    .strip()
                    .split(",")
                )
                assert len(row) == 11 and row[8] == hashes.setdefault(graph, row[8])
                writer.writerow([block, position] + row)
                sys.stdout.flush()
