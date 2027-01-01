# Competitive analysis methodology · v0.7.0

## Objectives and ties

A scenario contains one shared result per NFL game. The model samples submissions separately from side choices, keeps revealed locked picks fixed and awards zero points for a push. Current points enter once. Later scoring periods retain the existing shared-signal season simulation and full future participation by the user. No future optimization or tiebreak prediction is implied.

For each number of editable hits, the simulator already knows the user's best and worst tied ranks, L and H, against the entire field. The rank weight for r is 1/(H−L+1) when L ≤ r ≤ H, otherwise zero. The weekly and season calculations use their own rank ranges.

| CLI objective | Per-draw quantity |
| --- | --- |
| `weekly-first`, `season-first` | Rank weight for first |
| `weekly-prize`, `season-prize` | One if the configured split payout is positive, otherwise zero |
| `catch` | One if user points minus target points is at least zero |
| `beat` | One if user points minus target points is strictly positive |

For example, a three-way tie for first with two paid places yields 1/3 first-place probability, 2/3 paid-rank probability and a positive split for all three. The prize objective follows the dashboard's positive-split convention. Paid-rank probability is the sum of weights on positive awards. Both are model quantities. Actual Yahoo tiebreaks and payments remain unknown. An editable slate with no applicable awards rejects the corresponding prize objective, including weekly prizes during playoffs. First place remains meaningful even with no prizes.

Existing objectives retain their definitions. Accuracy uses the largest marginal cover probability. Weekly and season EV weight every configured prize by rank probability. Total EV adds both plus future weekly EV under the fixed future policy. No-prize profiles retain their existing default of accuracy.

## Search and comparisons

The same hit-indexed scenario tables drive packed exhaustive and multi-start coordinate search. A target adds one vector of point gaps before editable hits. Adding the candidate's hits to that vector gives the final gap. All competitors remain in the payout simulation. Within a sample, every candidate faces the same game outcomes, rival choices and future games.

In v0.9.0 automatic and explicit exhaustive search share the 16-game and 1,310,720,000 candidate-draw ceilings. Archived v0.8.0 targeted analyses retain their original 786,432,000 automatic threshold. Coordinate search climbs single-bit neighborhoods from the existing baselines. Exhaustive maximizes a sample estimate. Coordinate may stop at a local optimum. An objective shared by many slates, including an impossible goal, can produce a tied choice. Inspect total EV before acting.

The target, total and scoped first-place recommendations use a common single-search stream even when the ordinary source was consolidated. A separate stream at seed + 1 evaluates each distinct displayed slate. The original recommendation is also evaluated under the requested opponent model. A change of model or seed can therefore change the total benchmark. Equal masks share a row. The saved benchmark fills blanks with Highest Cover, following the original optimizer.

Each paired interval uses the draw-level selected-minus-comparison difference, its sample standard deviation divided by the square root of the draw count, and a normal multiplier of 1.96. Probability differences and their intervals are in percentage points. These are unadjusted diagnostics of Monte Carlo error for fixed comparisons. A zero-width interval for a rare event can reflect inadequate sampling. Football outcome uncertainty is represented by the simulations. Parameter uncertainty, model misspecification and post-selection uncertainty are outside these intervals. Stress scenarios in ordinary decisions are sensitivity checks.

## Feasibility and game effects

Let g be the current user-minus-target points gap. For weekly analysis use current group scores. For season analysis add points from earlier scoring periods. Give at most one net gain to each editable game, one to each locked game where the user has a pick different from the target's, and one per future game in season scope. A locked blank for the user or two matching selections cannot gain ground. A revealed target blank can permit a gain. Pushes never add points. If g plus this upper bound is below zero, catching is impossible. Below one, strictly beating is impossible. Otherwise the result describes the net gain required. This bound makes no inference about forecast support.

Per-game gains count joint draws where only the user scores. Losses count the reverse. The favorite probability conditional on submitting is distinct from the unconditional favorite, dog and blank probabilities. Locked rows use actual choices, including genuine blanks. A mask conveys no proof of submission. The scoped switch diagnostic flips just one editable selection and keeps the other choices and scenarios fixed.

## Stored analysis

The journal retains compact field parameters, standings, side forecasts, market probabilities, future game counts and summaries alongside source references. A target replay uses only those archived inputs. A missing forecast, unavailable price or incompatible simulator prevents the affected analysis. Offline rendering of ordinary reports uses the stored summaries.

## Synthetic performance measurements

Measured locally on arm64 macOS with CPython 3.12.11 in the project environment. The search fixture uses 48 entries, week 13, five later regular periods plus playoffs, 6,000 search draws and 12,000 evaluation draws unless indicated. Peak resident memory is the process high-water mark including imports and scenario setup. Timed stages exclude interpreter startup. Each benchmark command used a fresh process.

| Stage | Games | Seconds | Peak MiB |
| --- | ---: | ---: | ---: |
| Catch search alone, 4 masks | 2 | 0.0020 | 88.1 |
| Catch search alone, 65,536 masks | 16 | 3.3334 | 93.8 |
| Total EV search alone, 65,536 masks | 16 | 3.2010 | 106.8 |
| Target investigation, automatic exhaustive | 2 | 1.1284 | 129.7 |
| Target investigation, automatic exhaustive | 16 | 10.8892 | 134.4 |
| Target investigation, coordinate, 332 target masks | 16 | 1.5660 | 133.0 |

Search-only timings exclude simulation. Investigation timings include simulation, three optimizations, evaluation and diagnostics, excluding report I/O. Search and investigation timings are single runs.

```sh
conda run -n nfl-pickem python -m benchmarks.competitive catch --width 2
conda run -n nfl-pickem python -m benchmarks.competitive catch
conda run -n nfl-pickem python -m benchmarks.competitive total
conda run -n nfl-pickem python -m benchmarks.competitive target --width 2
conda run -n nfl-pickem python -m benchmarks.competitive target
conda run -n nfl-pickem python -m benchmarks.competitive target --search coordinate
```

## Competitive comparisons

A7 motivates displaying the decisions the payout function already produces. No standings rule changes cover estimates, submissions, opponent preferences, future accuracy, the award schedule or fractional tie splits. The objective remains risk neutral. The weekly preference score is λ times current weekly EV plus final season EV. It has no cash interpretation. Later weekly EV is invariant for a fixed simulated world, and is always included in unweighted total. No variance penalty is applied.

On identical search paths, each alternative has its own optimum and, under consolidation, its own top K with independent validation. The report reconstructs the matching seeds in separate generators. Search uses the configured seed, validation uses seed + 3, and evaluation uses seed + 1. The random benchmark retains seed + 2. Automatic limits and coordinate fallback follow the release settings. The ordinary chosen mask is preserved, even if a benchmark scores higher. The Walsh transform computes the exhaustive weekly and season score arrays using hit-count kernels, splitting pushes into complementary zero-credit terms. Ranking rounds to nine decimals for numerical ties. Excessive push expansion falls back to packed enumeration.

The offline frontier enumerates the discovery surface when exhaustive search is enabled. A point is dominated if another improves one payout without worsening either. Validation pools discovery-efficient points, leading weighted alternatives, principal strategies and benchmarks. Very large discovery sets are subsampled to 256 ordered frontier points plus other candidates. Coordinate searches use a restricted pool including multiple weights. The validation upper convex envelope gives supported slates. Moving toward greater weekly EV, adjacent slates exchange preference at (S₁ − S₂)/(W₂ − W₁). The plot uses separate holdout coordinates, which can reverse validation order. Neither the envelope nor the sampled optima establish the exact population frontier.

Weekly capture is [W(T) − W(S)] / [W(W) − W(S)]. Interchange weekly and season for the second measure. Suppress ratios for spreads below one payout unit or whose paired interval includes zero. Estimates outside the nominal range can occur. Paired intervals use mean pathwise difference ± 1.96 sample standard errors. They condition on selected slates and assumptions and exclude search, forecast and model uncertainty.

A positive gap means ahead of the best other score. The second boundary uses the second highest other score, counting ties. Within counts exclude self. Rank equals one plus the number strictly ahead. Reachability considers common outcomes of fixed locks including possible integer-line pushes and blanks, then allows maximum relative movement in editable and future games. Best and worst occupied ranks include ties. Secured means even the last occupied rank pays. Zero observed successes cannot prove elimination. Rival removal frequencies use the highest-cover reference and the configured relevance threshold, with tied or higher season rivals also retained.

Expected agreement counts a blank as a mismatch. League popularity averages opponent probabilities weighted by submission likelihood. Public shares are unavailable without complete observations. Own variance sums p(1−p) over editable choices. Competitive variance uses the simulated score difference against the named rival. Gains exclude credited starting gaps. Finish comparisons include them. Weekly values extend through this scoring period and season values through all remaining games. Fractional first and second are shares of occupied ranks. Any payout counts every positive split, including a tie extending below the last paying rank.

### Synthetic timing

Run `conda run -n nfl-pickem python -m benchmarks.position ordinary` and repeat with `frontier`. On a synthetic 48-entry, 16-game final regular week with 6,000 draws per bank and ten finalists, baseline selection took 3.94 seconds. Comparison added 0.54 seconds with an existing evaluation bank and peak process memory of 131 MiB. The separate frontier run took 0.80 seconds for analysis plus 0.14 seconds to reconstruct evaluation, at 138 MiB peak including baseline selection. These are single numerical measurements excluding network, publication and tracking. Earlier weeks, larger budgets and wider candidate pools can cost more. Run the benchmark module without arguments to rebuild the synthetic examples.
