# kTLB: budgeted huge-page promotion on Linux

kTLB combines a trace-driven TLB simulator with a C connected-components benchmark. It asks whether software can choose a small set of 2 MiB mappings well enough to recover the cost of monitoring references and changing page size.

**Decision at v0.1.1: stop here for these two workloads and skip the EC2 campaign.** On Kronecker, choosing the best three regions separately for each epoch increased modeled walk coverage from 5.44% to just 5.47%. On the moving-hot-set graph, coverage rose from 6.57% to 17.49%. The live adaptive policies still failed to deliver a repeatable joint throughput and p99 win over 4 KiB. Even with all setup prepaid, fixed placement won both metrics in only 10 of 20 pairs on each graph.

A deployment workload with demonstrated walk concentration and a concrete target-CPU decision would justify revisiting EC2. The evidence behind this decision is in the [epoch profile](#epoch-level-walk-concentration-and-ec2-decision) and [paired timing results](m1/FACTORIAL_RESULTS.txt).

| Question | Where to start |
|---|---|
| Which trace regions benefit from promotion? | [Offline proxy comparisons](SET_RESULTS.txt) |
| What does monitoring and changing mappings cost? | [M1 cost breakdown](m1/COST_RESULTS.txt) |
| How do monitoring frequency and transition frequency interact? | [Factorial trials](m1/FACTORIAL_RESULTS.txt) |
| What remains when the timed loop has no monitoring or transitions? | [Fixed-placement results](m1/FIXED_RESULTS.txt) and [raw paired timings](m1/fixed-local.csv) |

### Reproduce the latest local experiment

On x86-64 Linux with 4 KiB base pages, 2 MiB anonymous THP, MADV_COLLAPSE, a C compiler, taskset and Python 3, run the following from the repository root. The runner compiles the C benchmark, profiles each graph, freezes the placement and writes fresh results under m1/.

~~~sh
python3 m1/fixed_run.py
python3 m1/fixed_summary.py
~~~

## Replay protocol

Each archive contains ordered instruction records. The parser uses the 64-byte ChampSim layout, reads the four source memory operands followed by the two destinations, skips empty operands and preserves virtual-page alignment. Each window contains one million data references. The screen starts after five million warm-up instructions. Each candidate slice has one decision window and twelve scored windows. For the second slice, the replay warms the model and sampler with the last two reference windows of the preceding slice. Selection for each scored window uses only the preceding window.

Each policy receives floor(distinct touched 2 MiB regions / 20) slots. A slice qualifies when every window has at least four slots and at least three consecutive-window boundaries retain less than half of the preceding access-ranked set. The unit of selection is a region. These traces lack allocation metadata for validating physical huge-page eligibility. The screen examines up to two consecutive slices per input, stopping at its first qualifier. A shift describes turnover in the access-ranked set. It can also reflect near-tied rankings.

## Policies and TLB model

* The baseline maps all addresses with 4 KiB pages.
* Exact access ranking promotes the highest reference counts. The walk-ranked reference uses last-level misses from the independent all-4-KiB replay. Both use historical information. Address order resolves ties.
* For seeds 11, 23, 37, 53 and 71, geometric sampling selects references with probability 1/1024. Sampled access ranking counts all sampled references. The proxy counts misses in a shared 256-entry LRU of sampled virtual pages. Both rank the same candidate roster. Sparse windows flag when fewer regions receive positive sample scores than there are slots.
* All selections are replayed using mixed page sizes. The nominal model uses independent size-specific L1 banks with 64 small and 32 large entries (four ways) and L2 banks with 2048 small and 1024 large entries (eight ways). Virtual page number modulo set count determines the set. Each bank uses LRU. Changed mappings invalidate cached entries in both levels. Sensitivity runs halve and double set counts. These are modeling assumptions, independent of any specific EC2 CPU.
* The capped run permits replacement of at most one quarter of the previous promoted set, rounded down. Budget changes can additionally grow or shrink the set. All arms preserve TLB state across window boundaries.

## Frozen decision rule

Let B, A, W and P denote total walks for the 4 KiB baseline, exact access ranking, historical walk ranking and a proxy seed. Lower is better. Gate 1 requires A minus W to reach 10% of B and, when B exceeds A, at least 30% of B minus A. Gate 2 requires the proxy to capture at least half of positive A minus W, beat both exact and sampled access ranking for at least four of five seeds, improve aggregate shift-window walks and retain an advantage when churn is capped. The advantage must stay positive at half and double nominal capacity. A nonpositive oracle advantage leaves the capture fraction undefined. The report counts seeds satisfying the joint checks. Positive proxy advantage is 100 times (A minus P) divided by A.

## Reproduce locally

Use Python 3.11 with dependencies from requirements.txt. The summarizer needs only the standard library. Run commands in the repository root.

~~~sh
python -m venv .venv
# Activate the environment using your shell's activation command.
python -m pip install -r requirements.txt
python screen.py 605.mcf_s-1644B gap-cc gap-bc
python summarize.py results/605.mcf_s-1644B.jsonl results/gap-cc.jsonl results/gap-bc.jsonl
~~~

The screen accepts DPC-3 basenames without the file extension. GAP names select the first XZ trace inside the corresponding ZIP. A suffix such as gap-bfs@1 selects the second trace member. Downloaded prefixes are decoded locally. Screen logs give the trace key, zero-based slice index, minimum slots, maximum slots and shift count. JSONL has one record per window. Each policy triple gives walks, promotions and demotions. Window zero initializes selection and is excluded from totals.

[DPC-3 SPEC traces](https://dpc3.compas.cs.stonybrook.edu/champsim-traces/speccpu/) · [GAP trace collection and attribution](https://zenodo.org/records/20043527) · [ChampSim trace format](https://github.com/ChampSim/ChampSim/blob/master/inc/trace_instruction.h)
## Cross-workload result

**Hold M1.** Each new graph workload supplied 12 million scored references from its first qualifying trace slice. Results below use nominal TLB capacity. The proxy column is the median percentage reduction in walks against exact access ranking across five seeds. The headroom column is the walk-ranked improvement over access ranking as a percentage of all-4-KiB walks. Gate 1 requires at least 10% on this column as well as the relative-savings threshold. Gate 2 needs four passing seeds.

| Workload and trace member | Slots | Shifts | Headroom | Proxy | Capped proxy | Gate 2 seeds |
|---|---:|---:|---:|---:|---:|---:|
| Connected components, cc.kron-10B | 13 | 12 | 18.770% | 2.792% | 2.461% | 0/5 |
| Betweenness centrality, bc.kron-2608B | 28–29 | 12 | 3.976% | 2.364% | 1.731% | 5/5 |
| PageRank, pr.kron-90B | 13 | 3 | 1.903% | 0.257% | 0.172% | 0/5 |
| Triangle counting, tc.kron-2469B | 7–23 | 12 | 0.986% | −0.032% | 0.000% (rounded) | 0/5 |
| Earlier SPEC mcf, 605.mcf_s-1644B | 22 | 12 | −0.490% | 0.315% | 0.342% | Undefined capture |

The four primary graph slices are from different algorithms running on the Kronecker graph family. Selected windows are deliberately enriched for access-ranked turnover. Five seeds test sampling sensitivity on the same references. They provide no independent workload replications. The small reductions in modeled walks do not establish application speedup. Additional qualifying members of an already represented algorithm are reported separately in the summary output.

## Data and audit trail

The results directory includes per-window decisions and counts for every completed qualifying replay, screen counts for rejected slices, and the earlier mcf and synthetic comparisons. The complete per-capacity report is in RESULTS.txt. Network interruptions during initial fixed-prefix reads led to retries using streamed ZIP-member byte ranges. Trace archives remain at their upstream sources. Raw virtual addresses are decoded during a rerun.

To replay the primary new slices and regenerate their gate reports:

~~~sh
python screen.py gap-cc gap-bc gap-pr gap-tc@1
python summarize.py results/gap-cc.jsonl results/gap-bc.jsonl results/gap-pr.jsonl results/gap-tc@1.jsonl
~~~

Run python replay.py for the two-population synthetic sanity check. The bundled replay reproduced every synthetic window record from the prior experiment.

## Connected-components diagnosis and four-window proxy

The original proxy observed an average of 990 sampled references per decision window. It chose 2.43 of the next window's 13 highest-walk regions on average. The preceding exact walk ranking chose 12.17 and exact access ranking chose 1.42. Access-ranked turnover therefore coexisted with a persistent set of walk-heavy regions. On the next window's all-4-KiB replay the original selection covered 34.3% of the walks attributable to the best 13 regions, versus 99.8% for the preceding exact walk ranking. These coverage figures describe baseline walks in selected regions. The gate measures walks actually avoided after changing mappings.

We tested one change. Each seed accumulates its sampled-LRU miss counts over the last four completed decision windows, ranks currently eligible regions by their totals and applies the result in the following window. The history starts with a single window and grows to four. Sampling probability, LRU size, candidate roster, promotion budget, tie-breaking and all controls are identical. Selecting four windows was an exploratory design choice. No sweep was performed.

Pooling samples raised overlap to 4.00 of 13, coverage to 49.9%, and median mixed-page headroom capture from 13.89% to 33.87%. The paired improvement implicates variation in one-window scores. The residual gap is consistent with the information lost when a sampled stream stands in for full-stream translation reuse. This experiment does not isolate how much of that residual comes from sample density or from the LRU approximation.

Reproduce the paired experiment with the following commands. The comparison checks every unchanged control count and mapping-change count against its saved original, at all three capacities. All policy decisions precede the windows used for scoring. The same benchmark slices were reused to assess a diagnosis-inspired change, so these results are exploratory.

~~~sh
python screen.py --four-window gap-cc gap-bc gap-pr gap-tc@1 gap-bc@1 gap-pr@1 605.mcf_s-1644B
python compare.py
python summarize.py results/four-window/gap-cc.jsonl
~~~
Across all seven paired slices, zero passed both gates. See [the four-window results](FOUR_WINDOW_RESULTS.txt) for all capacities, seeds passing the joint checks, and capped medians. M1 remains on hold.

## Density versus walk-label accuracy on connected components

Run `python density.py` to reproduce the four-window, two-by-two comparison on cc.kron-10B. Both signals at each density use identical sampled references for each seed. The diagnostic signal labels each sampled reference with the outcome of the full-stream nominal all-4-KiB translation model. The script checks its per-region totals against the baseline simulator before using the samples. All arms predict the next window, use the same 5% budget, and face the original gates. The 1/128 rate is an eightfold increase selected for this experiment.

| Sampling | Signal | Nominal median walks saved vs exact access | Gate 2 seeds |
|---|---|---:|---:|
| 1/1024 | Sampled LRU | 6.809% | 0/5 |
| 1/128 | Sampled LRU | 6.694% | 0/5 |
| 1/1024 | Modeled walk outcome | 16.538% | 5/5 |
| 1/128 | Modeled walk outcome | 19.209% | 5/5 |

Gate 1 passed at all three capacities. At each capacity only the diagnostic label arms cleared Gate 2. The sampled LRU observes reuse among sampled references, skipping intervening references that affect real translation state. The comparison identifies the quality of this particular label as the primary limitation over these densities. It does not distinguish cache geometry from sampling-induced loss of reuse order. Model-generated outcomes require full-stream information and supply an offline diagnostic. M1 in C remains on hold until a guest-observable signal clears the gate.

## Guest-visible proxy using one virtual-page index residue

This experiment filters instrumented guest virtual page numbers by their low four bits. Each seed chooses one of sixteen residues before warm-up. For accepted references only, a software shadow tracks nominal 4 KiB translations using the same four-way L1 and eight-way L2 set geometry as the replay. Pages competing for an accepted page's modeled L1 or L2 set have the same residue. Consequently, the filter preserves their reference order and eviction pressure. The shadow emits its own miss estimates from guest addresses, without performance-counter data, walk labels, physical addresses or host EPT information.

The policy sums region miss counts over four decision windows, then applies the original next-window selection, 5% budget, fixed gates and churn rule. The matched sampled-access control uses the same filtered addresses. As in the earlier experiments, the replay supplies the eligible region roster and its size. A live opt-in arena can supply this roster, but keeping a touched-region budget and testing the address predicate on every reference must be included in M1's overhead.

The five frozen seeds select residues 2, 3, 8, 3 and 1. There are four distinct placements. Tracking one sixteenth of the indices does not imply processing one sixteenth of references: address skew affects the admitted fraction. See the per-workload counts and gate outcomes in [SET_RESULTS.txt](SET_RESULTS.txt). The implementation reuses the simulator's nominal indexing and replacement rules; the nominal result is an intentionally favorable geometry match. The capacity sweep keeps the shadow nominal. It does not test undocumented hardware indexing, page-walk caches, interference from other threads or instrumentation cost. In sampled-set diagnostic output, the historical field named original denotes the unsmoothed sampled-set score.

~~~sh
python screen.py --sampled-set gap-cc
python screen.py --sampled-set gap-bc gap-bc@1 gap-pr gap-pr@1 gap-tc@1 605.mcf_s-1644B
python set_report.py
~~~
Decision: start the narrow M1 C benchmark on connected components. Only that slice cleared both gates. Measure address-filter overhead, shadow updates and actual mapping changes in timed throughput and latency comparisons before considering a controller.

## M1 in C: local connected-components benchmark

The single-threaded Linux benchmark in [m1/cc.c](m1/cc.c) computes connected components with union-find and path halving on 4,194,304 edges and 33,554,432 vertices. It instruments parent-array reads and writes. Two generated, deterministic inputs exercise different access patterns: a scale-25 Kronecker-style graph (quadrant probabilities 0.57/0.19/0.19/0.05, scrambled vertex IDs) and an edge stream with a moving group of frequently referenced regions. These inputs are independent of the published GAP trace. The latter trace contains data references and does not supply the graph and executable needed for an identical live run.

The 128 MiB aligned, prefaulted parent arena starts on base pages. Both policies use three of 64 regions after the initial observation epoch (floor of 5%, or 6 MiB). Exact access ranking uses the last epoch. The sampled-set proxy uses four epochs and the same page-number residues as the offline experiment. Both rerank every 131,072 edges for equal work per decision. Each synchronous transition first copies departing regions to base-page mappings, then collapses newly selected regions with MADV_COLLAPSE. The benchmark checks AnonHugePages in the arena after every epoch and aborts on advice failures or unexpected backing. Changes happen with the application thread quiescent. These experiments use unrestricted replacement within the budget.

Throughput covers the timed edge processing, per-reference filtering or counting, ranking, copying, remapping and promotion. Each run has 1,024 batches of 4,096 edges. Nearest-rank p99 batch wall time includes the entire policy transition in the batch that triggers it. Graph generation, initial prefault, smaps verification, and final parent-array checksum are outside timing. The separately recorded policy milliseconds measure ranking and mapping operations; monitoring is interleaved with processing and included in throughput and batch p99. Each measured run's complete parent-array checksum matched its unmonitored 4 KiB reference.

Local host: Ubuntu 24.04 on WSL2, Linux 6.6.87.2, AMD Ryzen 3 5300U, GCC 13.3 with -O3. CPU affinity was fixed to vCPU 0. Each series ran ten fresh process pairs per graph with alternating order, using residues 2,3,8,3,1 twice. The main figures use the standalone repeat in [local.csv](m1/local.csv); [first-run.csv](m1/first-run.csv) preserves the initial run during setup. Medians of paired percentage changes can differ from ratios of separate arm medians.

| Graph | Access / proxy throughput (M edges/s) | Access / proxy batch p99 (ms) | Median paired throughput change | Median paired p99 change |
|---|---:|---:|---:|---:|
| Kronecker | 7.250 / 8.569 | 7.299 / 3.844 | +9.46% | -47.06% |
| Moving hot set | 12.225 / 10.413 | 3.350 / 4.058 | -17.89% | +18.93% |

The initial series gave +2.68% throughput and -44.62% p99 for Kronecker, versus -17.26% and +16.07% on the moving hot set. On the standalone run the Kronecker proxy used a median 24 promotions versus 42 for access ranking; the moving-hot-set proxy used 31 versus 27. The policy comparison changes both the signal and its history length. The experiment cannot attribute the improvement specifically to TLB miss reduction. The single reference run per graph was faster than either active policy; this is a diagnostic comparison with limited replication. These findings support a workload-specific p99 benefit against exact access ranking, with substantial policy costs.

To reproduce on x86-64 Linux with 4 KiB base pages, 2 MiB anonymous THP, MADV_COLLAPSE, a C compiler, Python 3 and taskset:

~~~sh
python3 m1/run.py > m1/local.csv
python3 m1/summarize.py
~~~

## Repeated local M1 cost breakdown

On the same WSL2 host and two graphs, each of ten blocks per graph runs all five arms in fresh processes pinned to the same vCPU. Each arm occupies every run position twice. All 100 processes matched the graph-specific parent checksum and passed the epoch-by-epoch huge-page backing checks. The reference uses the existing bypassed observation hook. Both monitoring-only arms keep the arena on 4 KiB pages, collect the same per-reference counters as the corresponding policy and clear them each epoch. Full arms add selection and mapping changes with the original 3/64 region budget. All reported p99 values describe 4,096-edge batches.

| Arm | Kronecker M edges/s | Kronecker p99 ms | Moving M edges/s | Moving p99 ms |
|---|---:|---:|---:|---:|
| 4 KiB baseline | 17.320 | 0.696 | 16.786 | 0.774 |
| Monitor access | 11.882 | 0.889 | 14.580 | 0.796 |
| Full access | 8.773 | 6.841 | 9.910 | 3.494 |
| Monitor proxy | 10.870 | 0.999 | 11.021 | 0.954 |
| Full proxy | 9.622 | 3.662 | 8.099 | 4.607 |

Each table entry is a median of ten process-level measurements. Break-even percentages in the [paired report](m1/COST_RESULTS.txt) are medians of within-block comparisons, so dividing table medians yields different values. Neither full policy beat its paired reference on both metrics in any block. The full proxy would need 91.4% higher throughput and 80.9% lower p99 on Kronecker, and 89.8% higher throughput and 82.8% lower p99 on the moving hot set, just to tie the paired baseline.

The C benchmark separately times synchronous ranking and mapping changes. Subtracting that interval from each batch before recomputing p99 estimates the recorded processing time with transition time removed. For the full proxy this still leaves a median paired elapsed-time gap of 135.9 ms on Kronecker and 165.3 ms on the moving graph per 4,194,304 edges. Corresponding paired p99 gaps remain 0.268 and 0.458 ms. This arithmetic holds the measured processing trace fixed; actually changing when or how mappings are installed can also change cache state, contention and processing time. Monitoring-only versus reference and full versus monitoring-only are empirical contrasts and include run-to-run variability. The latter also includes the effect of the new backing on edge processing.

Reproduce with python3 m1/cost_run.py redirected to m1/cost-local.csv and then python3 m1/cost_summary.py. The [raw records](m1/cost-local.csv) retain run order, policy time, batch p99 after subtracting transitions and all validation hashes.

## M1 burst monitoring and infrequent transitions

One preset combines a 4,096-edge monitoring burst in each 131,072-edge epoch (1/32 of batches) with a mapping decision every eight epochs. The burst position rotates by seven batches per epoch. Between bursts the union-find loop uses the same observation-free path as the fresh reference. Shadow state persists across gaps, so it cannot observe intervening evictions. Each decision uses available history from up to four completed eight-epoch observation intervals. The first eight epochs use 4 KiB backing; after the first decision both active policies use three of the 64 regions (floor of the 5% budget). The run has three burst-policy decisions versus 31 for the full policy. This comparison changes observation duty cycle, history duration and time spent with huge-page backing together.

The same local WSL2 benchmark ran 12 position-balanced blocks per graph, each with fresh reference, full proxy and burst processes on one pinned vCPU. All 72 runs passed the checksum and backing checks. Measured throughput includes all monitoring and mapping time. Batch p99 is computed over 1,024 batches of 4,096 edges per run: three transition batches alone cannot determine the 99th percentile. Their costs remain in elapsed time.

| Graph | 4 KiB throughput / p99 | Burst throughput / p99 | Full proxy throughput / p99 |
|---|---:|---:|---:|
| Kronecker | 21.689 M edges/s / 0.518 ms | 19.505 / 0.572 | 9.171 / 3.680 |
| Moving hot set | 24.396 M edges/s / 0.452 ms | 23.340 / 0.555 | 10.505 / 3.777 |

Burst beat full proxy on both metrics in every block. Against 4 KiB the median paired throughput and p99 changes were -10.37% and +15.40% on Kronecker, and -8.42% and +15.79% on the moving hot set. The two interventions together reduced cost substantially but did not establish a repeatable net win. Table entries are separate per-arm medians. Reproduce with python3 m1/cost_run.py --burst redirected to m1/burst-local.csv, then python3 m1/burst_summary.py. See [raw measurements](m1/burst-local.csv).

## Monitoring duty cycle by page-transition cadence

This local five-arm experiment crosses continuous or 1-in-32-batch monitoring with frequent or infrequent page-selection decisions. Both cadences first promote at epoch 1. Frequent selection then runs every epoch (31 decisions total); infrequent selection runs at epochs 1, 9, 17 and 25. All four arms rank the same four-epoch history on a common epoch clock and keep exactly three of 64 regions promoted after the first fill. This differs from the earlier burst pilot, which waited until epoch 8 for the first fill. The matched 4 KiB arm uses the observation-free edge loop. All 100 fresh processes passed the per-epoch backing and final checksum checks. The single pinned WSL2 vCPU, graph seeds, batch length and timed work follow the M1 protocol above.

Burst monitoring improved median throughput at both cadences on both graphs. Fewer page decisions reduced p99 at both duty cycles. On Kronecker, burst monitoring with frequent decisions increased median promotions from 24 to 49, showing how selection noise or changing selections can offset cheaper observation. These are total treatment effects, including downstream changes in mappings. Transition timing is recorded independently. Four decision batches out of 1,024 can fall above p99, so a lower batch p99 does not bound the longest pause.

The 4 KiB arm retained the highest median throughput and lowest median p99 on both graphs. No active configuration beat its matched baseline on both metrics in any of its ten blocks. See [all four contrasts and interactions](m1/FACTORIAL_RESULTS.txt) and [raw measurements](m1/factorial-local.csv). Reproduce with python3 m1/cost_run.py --factorial redirected to m1/factorial-local.csv followed by python3 m1/factorial_summary.py.

## Upfront fixed placement versus repeated 4 KiB

For each deterministic graph, an untimed training phase covers every parent-array reference and all 16 page-index residue classes in the nominal two-level shadow TLB. Each pass resets the union-find parents and shadow before replaying the identical edge stream. Rank the 64 regions by modeled 4 KiB walks over the full graph, breaking ties by region index. Freeze the top three (6 MiB of the 128 MiB arena) before any comparative timing. This is an oracle-style, input-specific walk ranking; it does not search all triples for hardware throughput. On both graphs the selected indices were 0, 1 and 2. They accounted for 5.44% and 6.57% of modeled walks on Kronecker and moving-hot-set inputs respectively.

Twenty fresh paired processes per graph, balanced for arm order on the pinned local WSL2 CPU, ran the same observation-free loop. Setup, initial collapse and smaps checks were outside timing. The fixed arm verified 6 MiB anonymous THP before processing and at each epoch; the baseline verified zero. All final parent-array hashes agreed within each graph. No timed policy work occurred. The 99th percentile is within-run latency for 4,096-edge batches. The summary gives medians by arm, medians of within-pair percentage changes, and exploratory percentile-bootstrap intervals on those paired changes (10,000 resamples). These intervals reflect local run variability on a single graph seed.

The fixed arm won both throughput and p99 in 10 of 20 pairs on each graph. Every interval spanned zero. Even with input-specific profiling and prepaid collapse, this run supplies no repeatable joint advantage to motivate an EC2 performance campaign. See [summary](m1/FIXED_RESULTS.txt), [per-region profile](m1/fixed-profile.csv) and [timings](m1/fixed-local.csv). Reproduce on Linux with python3 m1/fixed_run.py followed by python3 m1/fixed_summary.py.

## Epoch-level walk concentration and EC2 decision

A local profile of the live benchmark's parent-array references counted modeled 4 KiB translation walks in 32 consecutive epochs of 131,072 edges. The shadow TLB and union-find state persist across epochs; only the regional counters reset. The per-region totals matched the earlier whole-run profile exactly on both graphs. Each selection has three of 64 regions. The fixed oracle uses the entire run; the changing oracle sees the current epoch in hindsight. The lagged selector uses the previous epoch's top three and starts empty. Percentages are weighted by walk count across all epochs.

| Graph | Total walks | Best fixed triple | Best triple per epoch | Previous epoch's triple |
|---|---:|---:|---:|---:|
| Kronecker | 8,304,453 | 451,944 (5.442%) | 454,560 (5.474%) | 428,978 (5.166%) |
| Moving hot set | 8,132,980 | 534,068 (6.567%) | 1,422,237 (17.487%) | 1,146,902 (14.102%) |

The fixed triple was regions 0, 1 and 2 on each graph. Hindsight adaptation added 2,616 covered walks on Kronecker and 888,169 on the deliberately shifting graph. These counts locate baseline modeled walks; they do not measure saved walks after promotion, hardware cycles, or end-to-end speedup. Recommendation: stop the general EC2 experiment here. The Kronecker workload has little extra concentration even with perfect epoch knowledge. The shifting workload does have temporal concentration, but the timed local adaptive experiments have already shown that the measured policies fail to turn it into a repeatable win over 4 KiB. A specific deployment workload or target-hardware decision would be a separate reason to run on EC2.

Reproduce on Linux with python3 m1/epoch_profile.py. The [epoch selections](m1/epoch-coverage.csv) and [raw regional counts](m1/epoch-counts.csv) are included.
