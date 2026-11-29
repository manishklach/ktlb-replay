import json


from pathlib import Path
from collections import OrderedDict, deque

import numpy as np
from numba import njit

ROOT = Path(__file__).parent
WINDOW = 1_000_000
SEEDS = [11, 23, 37, 53, 71]
MODES = ["half", "nominal", "double"]


@njit(cache=False)
def access(tag, bank, keys, ages, tick):
    slots = keys[bank]
    ways = slots.shape[1]
    bucket = tag % slots.shape[0]
    victim = 0
    for way in range(ways):
        if slots[bucket, way] == tag:
            ages[bank][bucket, way] = tick
            return True
        if ages[bank][bucket, way] < ages[bank][bucket, victim]:
            victim = way
    slots[bucket, victim] = tag
    ages[bank][bucket, victim] = tick
    return False


@njit(cache=False)
def replay(pages, ids, promoted, keys, ages, tick, tally):
    walks = 0
    for i in range(len(pages)):
        region = ids[i]
        large = promoted[region]
        bank = int(large)
        tag = pages[i] >> 9 if large else pages[i]
        if not access(tag, bank, keys, ages, tick + i):
            if not access(tag, bank + 2, keys, ages, tick + i):
                walks += 1
                if len(tally):
                    tally[region] += 1
    return walks


class TLB:
    def __init__(self, scale, region_count):
        self.keys = tuple(
            np.full((int(sets * scale), ways), -1, dtype=np.int64)
            for sets, ways in [(16, 4), (8, 4), (256, 8), (128, 8)]
        )
        self.ages = tuple(np.zeros_like(bank) for bank in self.keys)
        self.selected = set()

        self.tick = 1

    def run(self, pages, ids, regions, selected, tally):
        changed = self.selected ^ selected
        for bank_index, (keys, ages) in enumerate(zip(self.keys, self.ages)):
            if changed:
                tags = np.array(list(changed), dtype=np.int64)
                invalidate = np.isin(keys if bank_index % 2 else keys >> 9, tags)
                keys[invalidate] = -1
                ages[invalidate] = 0
        self.selected = selected
        bitmap = np.isin(regions, np.array(list(selected), dtype=np.int64))
        result = replay(pages, ids, bitmap, self.keys, self.ages, self.tick, tally)
        self.tick += len(pages)
        return result


DTYPE = np.dtype([("metadata", "V16"), ("dst", "<u8", 2), ("src", "<u8", 4)])


def memory_pages(records):
    refs = np.empty((len(records), 6), dtype=np.uint64)
    refs[:, :4] = records["src"]
    refs[:, 4:] = records["dst"]
    refs = refs.ravel()
    return (refs[refs != 0] >> 12).astype(np.int64)


def synthetic():
    rng = np.random.default_rng(2026)
    for index in range(8):
        phase = (max(0, index - 1) // 2) % 2
        # Twenty region pairs per phase. A references one page per region.
        # B references random pages, keeping its footprint larger than the TLB.
        is_a = rng.random(300_000) < 0.65
        pair = rng.integers(0, 20, len(is_a))
        region = phase * 40 + pair + np.where(is_a, 0, 20)
        page = np.where(is_a, pair, rng.integers(0, 512, len(is_a)))
        yield index == 0, region * 512 + page


def order(counts, region_count):
    return np.lexsort((region_count, -counts))


@njit(cache=False)
def walk_labels(pages, keys, ages, tick):
    labels = np.zeros(len(pages), dtype=np.bool_)
    for i, tag in enumerate(pages):
        if not access(tag, 0, keys, ages, tick + i):
            labels[i] = not access(tag, 2, keys, ages, tick + i)
    return labels


def sample(pages, ids, rng, lru, n_regions, rate=1024, labels=None):
    draws = np.cumsum(rng.geometric(1 / rate, 2 * len(pages) // rate + 100)) - 1
    assert draws[-1] >= len(pages)
    draws = draws[draws < len(pages)]
    refs = np.bincount(ids[draws], minlength=n_regions)
    if labels is not None:
        return refs, np.bincount(ids[draws[labels[draws]]], minlength=n_regions)
    cold = np.zeros(n_regions, dtype=np.int64)
    for idx in draws:
        page = int(pages[idx])
        if page in lru:
            lru.move_to_end(page)
        else:
            cold[ids[idx]] += 1
            lru[page] = None
            if len(lru) > 256:
                lru.popitem(last=False)
    return refs, cold


def choose(ranking, k, state, capped, first):
    if first or not capped:
        return set(ranking[:k])
    previous = state.selected
    limit = len(previous) // 4
    target = set(ranking[:k])
    retained = previous & target
    additions = [r for r in ranking[:k] if r not in previous]
    slots = min(len(additions), max(0, k - len(previous)) + limit)
    chosen = retained | set(additions[:slots])
    fill = [r for r in ranking if r in previous and r not in chosen]
    fill.extend(sorted(previous - chosen - set(fill)))
    return chosen | set(fill[: k - len(chosen)])


def run(source, out, smooth=False, rate=1024, exact_labels=False, sample_sets=False):
    # Each seed tracks a single page-number residue throughout the warmup and slice.
    set_models = (
        [
            (int(np.random.default_rng(seed).permutation(16)[0]), TLB(1, 0))
            for seed in SEEDS
        ]
        if sample_sets
        else []
    )
    label_model = TLB(1, 0) if exact_labels else None
    recent = {seed: deque(maxlen=4) for seed in SEEDS}
    states = {}
    for scale, mode in zip([0.5, 1, 2], MODES):
        states[mode] = {"base": TLB(scale, 0)}
        for capped in [False, True]:
            for arm in ["access", "walk"] + [
                f"{kind}{s}" for s in SEEDS for kind in ["sample", "proxy"]
            ]:
                states[mode][(arm, capped)] = TLB(scale, 0)
    empty = np.empty(0, dtype=np.int64)
    history = {}
    rngs = [np.random.default_rng(seed) for seed in SEEDS]
    lrus = [OrderedDict() for seed in SEEDS]
    index = 0
    diverged = False
    with out.open("w", encoding="utf-8") as stream:
        for warming, pages in source():
            if not len(pages):
                continue
            regions, ids = np.unique(pages >> 9, return_inverse=True)
            starts = np.r_[True, pages[1:] != pages[:-1]]
            compact_pages, compact_ids = pages[starts], ids[starts]
            labels = None
            if label_model is not None:
                labels = walk_labels(
                    pages, label_model.keys, label_model.ages, label_model.tick
                )
                label_model.tick += len(pages)
            if sample_sets:
                samples = []
                for residue, model in set_models:
                    mask = (pages & 15) == residue
                    selected_pages = pages[mask]
                    selected_ids = ids[mask]
                    misses = walk_labels(
                        selected_pages, model.keys, model.ages, model.tick
                    )
                    model.tick += len(selected_pages)
                    samples.append(
                        (
                            np.bincount(selected_ids, minlength=len(regions)),
                            np.bincount(selected_ids[misses], minlength=len(regions)),
                        )
                    )
            else:
                samples = [
                    sample(pages, ids, rng, lru, len(regions), rate, labels)
                    for rng, lru in zip(rngs, lrus)
                ]
            if warming:
                for mode in MODES:
                    states[mode]["base"].run(
                        compact_pages, compact_ids, regions, set(), empty
                    )
                continue
            if not diverged and history.get("k", 0):
                diverged = True
                for mode in MODES:
                    base = states[mode]["base"]
                    for key, tlb in states[mode].items():
                        if key != "base":
                            for dst, src in zip(
                                tlb.keys + tlb.ages, base.keys + base.ages
                            ):
                                dst[:] = src
                            tlb.tick = base.tick
            counts = np.bincount(ids, minlength=len(regions))
            k = len(regions) // 20
            access_order = regions[order(counts, regions)].tolist()
            current = {"access": access_order}
            sparse = []
            for seed, (refs, cold) in zip(SEEDS, samples):
                current[f"sample{seed}"] = regions[order(refs, regions)].tolist()
                current[f"original{seed}"] = regions[order(cold, regions)].tolist()
                score = cold
                if smooth:
                    recent[seed].append(dict(zip(regions.tolist(), cold.tolist())))
                    score = np.array(
                        [
                            sum(window.get(region, 0) for window in recent[seed])
                            for region in regions
                        ]
                    )
                current[f"proxy{seed}"] = regions[order(score, regions)].tolist()
                if np.count_nonzero(refs) < k or np.count_nonzero(cold) < k:
                    sparse.append(seed)
            prev_k = history.get("k", 0)
            top = set(access_order[:k])
            previous_top = set(history.get("access", [])[:prev_k])
            overlap = len(top & previous_top) / prev_k if prev_k else None
            row = {
                "window": index,
                "refs": len(pages),
                "k": prev_k,
                "sparse": sparse,
                "next_k": k,
                "overlap": overlap,
                "shift": overlap is not None and overlap < 0.5,
            }
            for mode in MODES:
                tally = np.zeros(len(regions), dtype=np.int64)
                model = states[mode]
                row[mode] = {
                    "base": int(
                        model["base"].run(
                            compact_pages, compact_ids, regions, set(), tally
                        )
                    )
                }
                if labels is not None and mode == "nominal":
                    assert np.array_equal(
                        np.bincount(ids[labels], minlength=len(regions)), tally
                    )
                current["walk" + mode] = regions[order(tally, regions)].tolist()
                if smooth and mode == "nominal":
                    oracle = set(current["walknominal"][:k])
                    weights = dict(zip(regions.tolist(), tally.tolist()))

                    def diagnosed(arm):
                        selected = history.get(arm, [])[:prev_k]
                        return [
                            len(oracle.intersection(selected)),
                            sum(weights.get(region, 0) for region in selected),
                        ]

                    row["diagnosis"] = {
                        arm: diagnosed(arm)
                        for arm in ["access", "walknominal"]
                        + [
                            kind + str(seed)
                            for kind in ("original", "proxy")
                            for seed in SEEDS
                        ]
                    }
                    row["diagnosis"]["best_current"] = int(
                        sum(weights[r] for r in oracle)
                    )
                    row["diagnosis"]["samples"] = [
                        int(refs.sum()) for refs, _ in samples
                    ]
                    row["diagnosis"]["original_vs_access"] = [
                        len(set(current[f"original{seed}"][:k]) & set(access_order[:k]))
                        for seed in SEEDS
                    ]

                for key, tlb in model.items():
                    if key == "base":
                        continue
                    arm, capped = key
                    if not diverged:
                        row[mode][arm + ("_cap" if capped else "")] = [
                            row[mode]["base"],
                            0,
                            0,
                        ]
                        continue
                    ranking = history.get(arm + mode if arm == "walk" else arm, [])
                    selected = choose(ranking, prev_k, tlb, capped, index == 1)
                    assert len(selected) == prev_k
                    added = len(selected - tlb.selected)
                    removed = len(tlb.selected - selected)
                    walks = int(
                        tlb.run(compact_pages, compact_ids, regions, selected, empty)
                    )
                    row[mode][arm + ("_cap" if capped else "")] = [
                        walks,
                        added,
                        removed,
                    ]
            for mode in MODES:
                row[mode]["ranking_overlap"] = len(
                    set(history.get("walk" + mode, [])[:prev_k]) & previous_top
                )
            current["k"] = k
            history = current
            print(json.dumps(row), file=stream, flush=True)
            if index % 25 == 0:
                print(f"Completed window {index}", flush=True)
            index += 1


if __name__ == "__main__":
    run(synthetic, ROOT / "results" / "synthetic.jsonl")
