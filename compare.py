"""Compare saved paired replays and validate every common control record."""

import json
from pathlib import Path
from statistics import median

from summarize import SEEDS

ROOT = Path(__file__).parent / "results"


def read(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 13
    return rows


def compare():
    for path in sorted((ROOT / "four-window").glob("*.jsonl")):
        old, new = read(ROOT / path.name), read(path)
        for a, b in zip(old, new):
            for key in ("window", "refs", "k", "shift", "overlap", "next_k"):
                assert a[key] == b[key]
            for mode in ("half", "nominal", "double"):
                for arm in a[mode]:
                    if not arm.startswith("proxy"):
                        assert a[mode][arm] == b[mode][arm], (path.name, mode, arm)
        for label, rows in (("original", old[1:]), ("four-window", new[1:])):

            def walks(arm):
                return sum(row["nominal"][arm][0] for row in rows)

            access = walks("access")
            headroom = access - walks("walk")
            gains = [access - walks(f"proxy{s}") for s in SEEDS]
            print(
                path.stem,
                label,
                "median gain %",
                round(100 * median(gains) / access, 3),
                "median capture %",
                round(100 * median(gains) / headroom, 2) if headroom > 0 else None,
            )
        if path.stem == "gap-cc":
            rows = new[1:]
            print(
                "CC mean samples/window",
                sum(sum(r["diagnosis"]["samples"]) for r in new[:-1]) / (12 * 5),
            )
            for arm in ("access", "walknominal", "original", "proxy"):
                keys = (
                    [arm]
                    if arm in ("access", "walknominal")
                    else [arm + str(s) for s in SEEDS]
                )
                values = [r["diagnosis"][key] for r in rows for key in keys]
                print(
                    arm,
                    "mean overlap with next-window walk top 13",
                    round(sum(v[0] for v in values) / len(values), 2),
                    "fraction of next-window top-set walk mass",
                    round(
                        sum(v[1] for v in values)
                        / (
                            len(keys)
                            * sum(r["diagnosis"]["best_current"] for r in rows)
                        ),
                        3,
                    ),
                )


if __name__ == "__main__":
    compare()
