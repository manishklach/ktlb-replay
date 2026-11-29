"""Paired 2 x 2 ablation on the original connected-components slice."""
import json
import lzma
from pathlib import Path
import numpy as np
from replay import DTYPE, WINDOW, memory_pages, run
from sources import trace_stream
from summarize import analyze

root = Path(__file__).parent
output = root / "results" / "density"
output.mkdir(exist_ok=True)
with trace_stream("gap-cc") as raw, lzma.open(raw) as trace:
    def read_chunk():
        return memory_pages(np.frombuffer(trace.read(DTYPE.itemsize * 250000), dtype=DTYPE))
    warm = [read_chunk() for _ in range(20)]
    pieces = []
    size = 0
    while size < 13 * WINDOW:
        chunk = read_chunk()
        pieces.append(chunk)
        size += len(chunk)
    windows = np.split(np.concatenate(pieces)[:13*WINDOW], 13)

def source():
    for pages in warm:
        yield True, pages
    for pages in windows:
        yield False, pages

def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]

previous = rows(root / "results/four-window/gap-cc.jsonl")
for rate in [1024, 128]:
    for exact in [False, True]:
        path = output / f"{rate}-{'labels' if exact else 'lru'}.jsonl"
        run(source, path, smooth=True, rate=rate, exact_labels=exact)
        result = rows(path)
        for old, new in zip(previous, result, strict=True):
            for mode in ("half", "nominal", "double"):
                for arm in ("base", "access", "walk", "access_cap", "walk_cap"):
                    assert old[mode][arm] == new[mode][arm]
        if rate == 1024 and not exact:
            assert result == previous
        analyze(path)
