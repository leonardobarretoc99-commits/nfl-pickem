# Optimizer refinement in v0.9.0

## Decision contract

The ordinary search defaults to `single` with 20,000 optimization draws, `auto` search and 100,000 final evaluation draws. Existing profiles keep both saved budgets. The optional `consolidated` mode targets total expected payout with ten candidates and 50,000 validation draws by default. The [operator guide](../APPLICATION.md#optimizer-refinement-in-v090) covers persistent and one-run settings.

The A1 comparison found that exact enumeration guarantees a sampled optimum, while different search draws can still change the winning slate. A2 found lower average and upper-tail estimated regret at 20,000 draws and better precision at 100,000 evaluation draws. A3 found that fresh validation of a short list reduced expensive misses under both opponent models. Ten candidates captured most of the observed benefit of twenty. The mean improvement was small and the evidence came from simulated historical decisions. This motivates an optional mode and a conservative single-search default.

1. Resolve the objective, effective search, prices, standing, field forecasts, prize rules and future periods once. Accuracy takes the higher marginal cover probability in each game. Other objectives use the existing full-field simulator. Each scenario shares NFL outcomes across entries.
2. Generate search scenarios with the base seed. For exhaustive search, score each mask in batches of 64 using packed outcomes and the hit-indexed objective table. Store one mean per mask. The first game is the low bit and a set bit selects the underdog. A single search takes the best mask. Consolidation ranks the same scores and takes up to the configured number of distinct masks. Exact ties favor the lowest mask.
3. For consolidation, use seed + 3 to generate one fresh validation sample. All candidates share it. The highest mean total payout wins, with the same mask tie rule. The selected slate is now fixed.
4. Use seed + 1 for independent evaluation. Report final EVs for all retained slates, the paired difference between the selected and original winners, existing benchmark comparisons and single-switch diagnostics. Seed + 2 supplies random benchmark picks. The sensitivity checks reuse the final seed with the existing stress assumptions. A reversal in final evaluation appears in the report and leaves the validation decision in force.

The paired interval uses the mean of draw-level differences plus or minus 1.96 times their sample standard deviation divided by the square root of the evaluation count. It describes simulation noise for the fixed comparison conditional on the forecast models. NFL and opponent model uncertainty, selection effects and multiple comparisons lie outside these intervals.

## Limits and provenance

The exhaustive work guard allows 16 editable games and 1,310,720,000 slate-draw pairs. At the maximum width the scorer stores 65,536 means in 512 KiB, plus bounded working arrays. Auto uses the same ceiling as explicit exhaustive search. A single automatic search reports coordinate fallback and its reason. Explicit exhaustive requests and consolidation reject infeasible work. Search accepts 1,000–50,000 draws, validation 1,000–100,000 draws, shortlist size 1–100 and evaluation at least 1,000 draws. The shortlist and validation caps bound optional work. Single mode skips validation.

The model run saves requested settings in `search_configuration` and actual search, mode, counts, seeds, times, masks, slates, ranks, changes and paired estimates in `optimization`. The update identity and revision series include the six settings. The journal stores the diagnostics alongside frozen target inputs. Target analysis uses its own single searches and the source revision's simulation budgets unless overridden. Its cache includes source assumptions. A v0.8.0 target can use its verified archived simulator. Historical ordinary reports use their saved content and available fields.

Timing starts with scenario generation and ends after scoring that stage. Final timing includes candidate and benchmark comparisons, rank summaries and switch diagnostics. The two stress simulations are additional work. The application can replay the same final seed for outlook consistency and uses a separate 6,000-draw relevance pilot. Allow extra time for provider calls, tracking, report rendering and delivery. Changes to run inputs or optimizer settings create a new decision identity. On interruption, retry with the same options. A completed run can be reused and missing presentations regenerated from the journal.

The v0.8.0 policy archive preserves the release source and its original digest. Its loader verifies the ZIP hash and ordered pinned sources. Existing cohorts use their pinned implementations, including the old automatic threshold and implicit draw count. Ordinary profile changes apply independently. See the [prospective tracking instructions](../APPLICATION.md#prospective-tracking).

## Synthetic measurements

Run the benchmark and full suite from the checkout.

```sh
conda run -n nfl-pickem python -m benchmarks.refinement
conda run -n nfl-pickem python -m unittest discover -s tests -v
```

The fixture uses 48 fictional entries, week 13, five further regular periods and four playoff rounds. Each configuration runs in a fresh process on an Apple M1 with 8 GiB of memory, using the x86_64 Conda Python 3.12.11 interpreter and NumPy 2.5.5. Timings are single observations. The full decision includes both stress runs and excludes application replay, provider and report I/O. Memory figures are process high-water marks in MiB at each stage boundary. They include earlier allocations and imports.

Original uses single mode with 6,000 optimization and 12,000 evaluation draws. Single uses 20,000 and 100,000. Consolidated adds 50,000 validation draws to the new single budget. All runs use automatic search and seed 9345.

| Games | Configuration | Slates | Search s | Validation s | Final s | Decision s | Search MiB | Validation MiB | Final MiB | Process MiB |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | original | 4 | 0.38 | 0.00 | 0.75 | 2.61 | 64.14 | — | 86.94 | 124.48 |
| 2 | single | 4 | 1.26 | 0.00 | 6.26 | 19.79 | 175.00 | — | 347.03 | 395.72 |
| 2 | consolidated | 4 | 1.81 | 4.75 | 9.17 | 33.92 | 177.75 | 253.93 | 351.52 | 370.27 |
| 8 | original | 256 | 0.42 | 0.00 | 0.85 | 2.92 | 79.52 | — | 126.35 | 155.35 |
| 8 | single | 256 | 1.41 | 0.00 | 7.04 | 23.12 | 147.94 | — | 349.52 | 412.43 |
| 8 | consolidated | 256 | 2.02 | 4.70 | 9.35 | 34.47 | 193.43 | 266.73 | 317.57 | 387.91 |
| 12 | original | 4,096 | 0.63 | 0.00 | 0.96 | 3.51 | 84.20 | — | 138.20 | 147.00 |
| 12 | single | 4,096 | 2.31 | 0.00 | 7.67 | 25.66 | 209.40 | — | 348.84 | 425.65 |
| 12 | consolidated | 4,096 | 2.10 | 3.54 | 7.27 | 27.59 | 177.71 | 260.21 | 503.38 | 531.16 |
| 16 | original | 65,536 | 3.65 | 0.00 | 0.93 | 6.45 | 91.57 | — | 138.19 | 159.01 |
| 16 | single | 65,536 | 12.32 | 0.00 | 7.73 | 35.95 | 157.58 | — | 435.87 | 468.16 |
| 16 | consolidated | 65,536 | 12.24 | 4.20 | 7.74 | 40.18 | 175.43 | 215.64 | 473.80 | 500.86 |

The 16-game consolidated decision took 40.18 seconds with 501 MiB peak RSS. The highest process peak across the grid was 531 MiB. A single evaluation sample of 100,000 draws fit comfortably in memory in these fixtures. The implementation releases each stage's scenario arrays before the next stage and retains the original random draw order. The results establish feasibility for this fixture. Runtime and memory also depend on the number of remaining games, roster size, prize structure and system load.

## Release verification

The full checkout suite passed all 175 tests in 45.06 seconds, including the existing research regressions. Tests cover brute-force ranking, exact ties, small slates, stage separation, final reversals, fixed-seed parity, work limits, profile inheritance, CLI overrides, run reuse, interruption recovery, saved reports, target replay and archived prospective execution. All 16 archived files matched the v0.8.0 tag. The live acceptance sequence is in the [operator guide](../APPLICATION.md#live-acceptance-for-v090).
