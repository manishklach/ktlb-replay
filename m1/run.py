#!/usr/bin/env python3
"""Build locally, pin each fresh process, alternate policy order and verify output."""

import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

directory = Path(__file__).resolve().parent
cpu = min(os.sched_getaffinity(0))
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
            directory / "cc.c",
            "-o",
            exe,
        ],
        check=True,
    )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "pair,graph,policy,residue,Medges_s,batch_p99_ms,policy_ms,promotions,demotions,hash".split(
            ","
        )
    )
    for graph in ["kron", "shifting"]:

        def trial(policy, residue):
            return (
                subprocess.check_output(
                    ["taskset", "-c", str(cpu), exe, policy, str(residue), graph],
                    text=True,
                )
                .strip()
                .split(",")
            )

        reference = trial("reference", 2)
        writer.writerow([-1] + reference)
        for i, residue in enumerate([2, 3, 8, 3, 1] * 2):
            for policy in (["access", "proxy"] if i % 2 == 0 else ["proxy", "access"]):
                row = trial(policy, residue)
                assert row[-1] == reference[-1], (row, reference)
                writer.writerow([i] + row)
                sys.stdout.flush()
