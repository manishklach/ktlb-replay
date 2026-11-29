import csv
from pathlib import Path
from statistics import median

rows = list(csv.DictReader((Path(__file__).parent / "local.csv").open()))
for graph in ("kron", "shifting"):
    group = [r for r in rows if r["graph"] == graph and r["pair"] != "-1"]
    assert len(group) == 40 // 2
    policies = [
        [r for r in group if r["policy"] == policy] for policy in ("access", "proxy")
    ]
    print(graph)
    for field in ("Medges_s", "batch_p99_ms", "policy_ms", "promotions", "demotions"):
        a, b = [[float(r[field]) for r in subset] for subset in policies]
        assert [r["pair"] for r in policies[0]] == [r["pair"] for r in policies[1]]
        print(
            field,
            "access",
            round(median(a), 3),
            "proxy",
            round(median(b), 3),
            "paired change %",
            (
                round(median(100 * (y / x - 1) for x, y in zip(a, b)), 2)
                if all(a)
                else None
            ),
        )
