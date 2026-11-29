"""Verify fixed controls and report sampling cost and nominal headroom capture."""

import json
from pathlib import Path
from statistics import median
from summarize import analyze, SEEDS

results = Path(__file__).parent / "results"
for path in sorted((results / "sampled-set").glob("*.jsonl")):

    def read(file):
        return [json.loads(line) for line in file.read_text().splitlines()]

    rows = read(path)
    original = read(results / path.name)
    for new, old in zip(rows, original, strict=True):
        for key in ["refs", "window", "k", "next_k", "shift", "overlap"]:
            assert new[key] == old[key]
        for mode in ["half", "nominal", "double"]:
            for arm in ["base", "access", "walk", "access_cap", "walk_cap"]:
                assert new[mode][arm] == old[mode][arm]
    analyze(path)
    fraction = sum(sum(r["diagnosis"]["samples"]) for r in rows[:-1]) / (
        len(SEEDS) * sum(r["refs"] for r in rows[:-1])
    )

    def walks(arm):
        return sum(row["nominal"][arm][0] for row in rows[1:])

    access = walks("access")
    headroom = access - walks("walk")
    capture = (
        median((access - walks(f"proxy{s}")) / headroom for s in SEEDS)
        if headroom > 0
        else None
    )
    print(
        "Mean admitted references %",
        round(100 * fraction, 3),
        "median nominal capture %",
        round(100 * capture, 3) if capture is not None else None,
    )
