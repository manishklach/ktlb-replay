import lzma
import sys
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import replay as r
from sources import trace_stream

p = Path(__file__).parent


def candidate(name, smooth=False, sample_sets=False):
    log_path = p / "results" / ("screen-" + name + ".txt")
    with trace_stream(name) as raw, lzma.open(raw) as f:
        warm = [
            r.memory_pages(np.frombuffer(f.read(64 * 250000), dtype=r.DTYPE))
            for _ in range(20)
        ]
        pending = np.empty(0, dtype=np.int64)
        for block in range(2):
            windows = []
            tops = []
            for j in range(13):
                while len(pending) < 1000000:
                    data = f.read(64 * 250000)
                    if not data:
                        return False
                    pending = np.concatenate(
                        (pending, r.memory_pages(np.frombuffer(data, dtype=r.DTYPE)))
                    )
                pages, pending = pending[:1000000], pending[1000000:]
                windows.append(pages)
                ids, n = np.unique(pages >> 9, return_counts=True)
                tops.append(set(ids[np.lexsort((ids, -n))[: len(ids) // 20]]))
            slots = list(map(len, tops))
            shifts = sum(len(a & b) * 2 < len(a) for a, b in zip(tops, tops[1:]))
            with log_path.open("w" if block == 0 else "a") as log:
                print(name, block, min(slots), max(slots), shifts, file=log)
            print(name, block, min(slots), max(slots), shifts, flush=True)
            if min(slots) >= 4 and shifts >= 3:

                def source():
                    for x in warm:
                        yield True, x
                    for x in windows:
                        yield False, x

                directory = p / "results" / "four-window" if smooth else p / "results"
                if sample_sets:
                    directory = p / "results" / "sampled-set"
                directory.mkdir(exist_ok=True)
                final = directory / (name + ".jsonl")
                temporary = final.with_suffix(".tmp")
                r.run(
                    source,
                    temporary,
                    smooth=smooth or sample_sets,
                    sample_sets=sample_sets,
                )
                temporary.replace(final)
                return True
            warm = windows[-2:]
    return False


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=4) as pool:
        names = [
            arg for arg in sys.argv[1:] if arg not in ("--four-window", "--sampled-set")
        ]
        jobs = {
            name: pool.submit(
                candidate,
                name,
                "--four-window" in sys.argv,
                "--sampled-set" in sys.argv,
            )
            for name in names
        }
        for name, job in jobs.items():
            print(name, job.result(), flush=True)
