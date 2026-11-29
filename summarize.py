"""Report walk counts and the fixed decision rules from complete replay files."""

import json
import sys
from pathlib import Path
from statistics import median

SEEDS = [11, 23, 37, 53, 71]


def analyze(path):
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["window"] for r in records] == list(range(13))
    rows = records[1:]
    shifts = [r for r in rows if r["shift"]]
    print(
        path.stem,
        "slots",
        min(r["k"] for r in rows),
        max(r["k"] for r in rows),
        "shifts",
        len(shifts),
        "sparse ranking windows",
        sum(bool(r["sparse"]) for r in records[:-1]),
    )
    for mode in ("half", "nominal", "double"):

        def total(arm, subset=rows):
            return sum(
                r[mode]["base"] if arm == "base" else r[mode][arm][0] for r in subset
            )

        base, access, walk = map(total, ("base", "access", "walk"))
        headroom = access - walk
        gate1 = headroom >= 0.1 * base and (
            base <= access or headroom >= 0.3 * (base - access)
        )
        passing = 0
        gains = []
        capped = []
        for seed in SEEDS:
            proxy, sample = f"proxy{seed}", f"sample{seed}"
            gain = access - total(proxy)
            gains.append(100 * gain / access)
            cap_gain = total("access_cap") - total(proxy + "_cap")
            capped.append(100 * cap_gain / total("access_cap"))
            passing += (
                gain > 0
                and headroom > 0
                and gain >= headroom / 2
                and total(proxy) < total(sample)
                and total(proxy, shifts) < total("access", shifts)
                and cap_gain > 0
                and total(proxy + "_cap") < total(sample + "_cap")
            )
        print(
            mode,
            "G1",
            gate1,
            "increment/base %",
            round(100 * headroom / base, 3),
            "relative extra savings %",
            round(100 * headroom / (base - access), 3) if base > access else None,
            "G2 seeds",
            passing,
            "proxy advantage % [min, median, max]",
            [round(f(gains), 3) for f in (min, median, max)],
            "capped median %",
            round(median(capped), 3),
        )


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        analyze(Path(arg))
